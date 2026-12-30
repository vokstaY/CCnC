package com.ccnc.mirror

import android.Manifest
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.Point
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.net.wifi.WifiManager
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import android.view.Display
import java.net.InetSocketAddress
import java.net.ServerSocket
import javax.net.ssl.SSLContext

class StreamService : Service() {

    sealed class State {
        object Idle : State()
        data class Waiting(val ips: List<String>) : State()
        /** Компьютер peer просит показать экран; ответ передаётся в [onAnswer]. */
        data class Confirm(val peer: String) : State()
        data class Streaming(val peer: String) : State()
        /** Телефон заблокировали, и Android остановил показ. */
        object Locked : State()
        data class Error(val message: String) : State()
    }

    private lateinit var control: Handler
    private lateinit var controlThread: HandlerThread

    private var projection: MediaProjection? = null
    private var virtualDisplay: VirtualDisplay? = null
    private var encoder: ScreenEncoder? = null
    private var audio: AudioCapture? = null
    @Volatile
    private var session: ClientSession? = null
    @Volatile
    private var pending: ClientSession? = null  // ПК, о котором спрашиваем пользователя
    private var requestId = 0
    private val confirmTimeout = Runnable { pending?.let { answer(it, false) } }
    private val rejectedUntil = HashMap<String, Long>()  // адрес ПК -> когда можно спросить снова
    private var serverSocket: ServerSocket? = null
    private var discovery: DiscoveryResponder? = null
    private var multicastLock: WifiManager.MulticastLock? = null
    private var wifiLock: WifiManager.WifiLock? = null
    private var screenLock: PowerManager.WakeLock? = null

    private var audioEnabled = true
    private var maxSide = 1920
    private var bitRate = 8_000_000
    private var dpi = 320
    private var currentSize: Pair<Int, Int>? = null
    private lateinit var deviceName: String

    private val displayListener = object : DisplayManager.DisplayListener {
        override fun onDisplayAdded(displayId: Int) {}
        override fun onDisplayRemoved(displayId: Int) {}
        override fun onDisplayChanged(displayId: Int) {
            if (displayId != Display.DEFAULT_DISPLAY) return
            // Поворот экрана: перезапускаем кодировщик с новыми размерами.
            val size = captureSize()
            if (size != currentSize && session != null) {
                try {
                    encoder?.start(size.first, size.second)
                    currentSize = size
                } catch (e: Exception) {
                    Log.w(TAG, "encoder restart failed", e)
                    session?.close()
                }
            }
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        controlThread = HandlerThread("ccnc-control").also { it.start() }
        control = Handler(controlThread.looper)
        deviceName = NetUtil.deviceName(this)
        createChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (intent?.action == ACTION_ALLOW || intent?.action == ACTION_DENY) {
            val id = intent.getIntExtra(EXTRA_REQUEST_ID, 0)
            val allow = intent.action == ACTION_ALLOW
            control.post { pending?.let { if (id == requestId) answer(it, allow) } }
            if (projection == null) stopSelf()
            return START_NOT_STICKY
        }
        if (intent?.action != ACTION_START || projection != null) return START_NOT_STICKY

        // На Android 14+ startForeground обязан быть вызван ДО getMediaProjection.
        startForeground(
            NOTIFICATION_ID,
            buildNotification("Ждём компьютер. Откройте на нём CCnC."),
            ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
        )

        val resultCode = intent.getIntExtra(EXTRA_RESULT_CODE, 0)
        @Suppress("DEPRECATION")
        val data: Intent? = intent.getParcelableExtra(EXTRA_RESULT_DATA)
        audioEnabled = intent.getBooleanExtra(EXTRA_AUDIO, true) &&
            checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        maxSide = intent.getIntExtra(EXTRA_MAX_SIDE, 1920)
        bitRate = if (maxSide >= 1920) 8_000_000 else 4_000_000

        val mpm = getSystemService(MediaProjectionManager::class.java)
        val p = if (data != null) mpm.getMediaProjection(resultCode, data) else null
        if (p == null) {
            setState(State.Error("Android не дал разрешение на показ экрана. Попробуйте ещё раз."))
            stopSelf()
            return START_NOT_STICKY
        }
        projection = p
        getSystemService(NotificationManager::class.java).cancel(LOCKED_NOTIFICATION_ID)
        control.post { startCapture(p) }
        return START_NOT_STICKY
    }

    private fun startCapture(p: MediaProjection) {
        try {
            p.registerCallback(object : MediaProjection.Callback() {
                override fun onStop() {
                    onProjectionStopped()
                }
            }, control)

            dpi = resources.displayMetrics.densityDpi
            val size = captureSize()
            currentSize = size
            virtualDisplay = p.createVirtualDisplay(
                "CCnC", size.first, size.second, dpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, null, null, control
            )
            getSystemService(DisplayManager::class.java).registerDisplayListener(displayListener, control)

            val wifi = applicationContext.getSystemService(WifiManager::class.java)
            multicastLock = wifi.createMulticastLock("ccnc").apply { setReferenceCounted(false); acquire() }
            wifiLock = wifi.createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "ccnc")
                .apply { setReferenceCounted(false); acquire() }

            // FLAG_KEEP_SCREEN_ON действует только в окне CCnC, а показывают обычно другие приложения.
            @Suppress("DEPRECATION")
            screenLock = getSystemService(PowerManager::class.java).newWakeLock(
                PowerManager.SCREEN_DIM_WAKE_LOCK or PowerManager.ON_AFTER_RELEASE, "ccnc:screen"
            ).apply { setReferenceCounted(false) }

            discovery = DiscoveryResponder(deviceName) { session != null || pending != null }.also { it.start() }
            val tls = PhoneIdentity.sslContext()
            Thread({ acceptLoop(tls) }, "ccnc-server").start()
            setState(State.Waiting(NetUtil.localIpv4Addresses()))
        } catch (e: Exception) {
            Log.e(TAG, "start failed", e)
            setState(State.Error("Попробуйте ещё раз. Если не поможет, перезапустите CCnC."))
            stopSelf()
        }
    }

    /**
     * Показ остановила система (в потоке [control]). С Android 15 QPR1 она делает это при каждой
     * блокировке экрана, и продолжить можно только с новым разрешением пользователя.
     */
    private fun onProjectionStopped() {
        if (projection == null) return  // остановили сами в onDestroy
        val locked = getSystemService(KeyguardManager::class.java).isKeyguardLocked ||
            !getSystemService(PowerManager::class.java).isInteractive
        if (locked) {
            session?.sendEnd(Protocol.END_LOCKED)
            setState(State.Locked)
            getSystemService(NotificationManager::class.java).notify(LOCKED_NOTIFICATION_ID, buildLockedNotice())
        }
        stopSelf()
    }

    private fun acceptLoop(tls: SSLContext) {
        try {
            val server = ServerSocket()
            server.reuseAddress = true
            server.bind(InetSocketAddress(Protocol.STREAM_PORT))
            serverSocket = server
            while (!server.isClosed) {
                val socket = server.accept()
                val s = try {
                    ClientSession.open(socket, tls) { closed -> control.post { onSessionClosed(closed) } }
                } catch (e: Exception) {
                    Log.w(TAG, "no secure connection", e)
                    socket.close()
                    continue
                }
                if (!s.readHello()) {
                    s.close()
                    continue
                }
                control.post { requestSession(s) }
            }
        } catch (e: Exception) {
            if (serverSocket?.isClosed != true) {
                Log.e(TAG, "server failed", e)
                control.post {
                    setState(State.Error("Нет связи с сетью. Проверьте Wi-Fi или кабель и попробуйте ещё раз."))
                }
            }
        }
    }

    /** Знакомый ПК подключаем сразу, о новом спрашиваем пользователя. */
    private fun requestSession(s: ClientSession) {
        val blocked = (rejectedUntil[s.address] ?: 0) > SystemClock.elapsedRealtime()
        if (session != null || pending != null || virtualDisplay == null || s.isClosed || blocked) {
            // Уже идёт трансляция на другой ПК или этому только что отказали.
            s.close()
            return
        }
        s.watchDisconnect()
        val key = s.peerKey
        if (key in allowedPeers(this)) {
            startSession(s)
            return
        }
        pending = s
        requestId++
        control.postDelayed(confirmTimeout, CONFIRM_TIMEOUT_MS)
        setState(State.Confirm(s.peerName)) { allow -> control.post { answer(s, allow) } }
        getSystemService(NotificationManager::class.java).notify(CONFIRM_NOTIFICATION_ID, buildQuestion(s))
    }

    private fun answer(s: ClientSession, allow: Boolean) {
        if (pending !== s) return
        clearPending()
        if (allow && !s.isClosed) {
            rememberPeer(this, s.peerKey)
            startSession(s)
        } else {
            if (!allow) rejectedUntil[s.address] = SystemClock.elapsedRealtime() + REJECT_PAUSE_MS
            s.close()
            setState(State.Waiting(NetUtil.localIpv4Addresses()))
        }
    }

    private fun clearPending() {
        pending = null
        control.removeCallbacks(confirmTimeout)
        getSystemService(NotificationManager::class.java).cancel(CONFIRM_NOTIFICATION_ID)
    }

    private fun startSession(s: ClientSession) {
        val vd = virtualDisplay
        if (vd == null) {
            s.close()
            return
        }
        session = s
        s.sendHello(deviceName, if (audioEnabled) Protocol.FLAG_AUDIO else 0)

        val size = captureSize()
        currentSize = size
        val enc = ScreenEncoder(
            vd, dpi, bitRate,
            sink = { type, pts, data, len -> s.send(type, pts, data, len) },
            onSize = { w, h -> s.sendSize(w, h) },
        )
        try {
            enc.start(size.first, size.second)
        } catch (e: Exception) {
            Log.e(TAG, "encoder start failed", e)
            setState(State.Error("Телефон не смог подготовить картинку. Выберите «Плавнее» и попробуйте ещё раз."))
            s.close()
            return
        }
        encoder = enc

        if (audioEnabled) {
            val projection = projection ?: return
            val a = AudioCapture(projection) { pts, data, len -> s.send(Protocol.TYPE_AUDIO_PCM, pts, data, len) }
            if (a.start()) audio = a
        }
        screenLock?.acquire()  // отпускаем в onSessionClosed
        setState(State.Streaming(s.peerName))
    }

    private fun onSessionClosed(s: ClientSession) {
        if (pending === s) {  // ПК передумал, пока мы спрашивали
            clearPending()
            setState(State.Waiting(NetUtil.localIpv4Addresses()))
            return
        }
        if (session !== s) return
        screenLock?.release()
        audio?.stop()
        audio = null
        encoder?.stop()
        encoder = null
        session = null
        if (projection != null) setState(State.Waiting(NetUtil.localIpv4Addresses()))
    }

    /** Размер картинки: как у экрана, но длинная сторона не больше maxSide, кратно 8. */
    private fun captureSize(): Pair<Int, Int> {
        val display = getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
        val p = Point()
        @Suppress("DEPRECATION")
        display.getRealSize(p)
        val longSide = maxOf(p.x, p.y)
        val scale = if (longSide > maxSide) maxSide.toDouble() / longSide else 1.0
        val w = ((p.x * scale).toInt() / 8) * 8
        val h = ((p.y * scale).toInt() / 8) * 8
        return Pair(maxOf(w, 8), maxOf(h, 8))
    }

    override fun onDestroy() {
        val done = Object()
        control.post {
            try {
                getSystemService(DisplayManager::class.java).unregisterDisplayListener(displayListener)
            } catch (_: Exception) {
            }
            val p = projection
            projection = null  // дальше состояние «Ждём компьютер» уже не нужно
            pending?.let { clearPending(); it.close() }
            session?.let { onSessionClosed(it); it.close() }
            try { serverSocket?.close() } catch (_: Exception) {}
            discovery?.shutdown()
            virtualDisplay?.release()
            virtualDisplay = null
            p?.stop()
            multicastLock?.release()
            wifiLock?.release()
            synchronized(done) { done.notifyAll() }
        }
        synchronized(done) {
            try { done.wait(2000) } catch (_: InterruptedException) {}
        }
        controlThread.quitSafely()
        if (state !is State.Error && state !is State.Locked) setState(State.Idle)
        super.onDestroy()
    }

    /** [onAnswer] нужен только для [State.Confirm]: ответ относится именно к этому ПК. */
    private fun setState(s: State, onAnswer: ((Boolean) -> Unit)? = null) {
        state = s
        val text = when (s) {
            is State.Waiting -> "Ждём компьютер. Откройте на нём CCnC."
            is State.Confirm -> "Компьютер «${s.peer}» хочет видеть ваш экран"
            is State.Streaming -> "Ваш экран видно на компьютере «${s.peer}»"
            is State.Error -> s.message
            State.Idle, State.Locked -> null
        }
        if (text != null && projection != null) {
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, buildNotification(text))
        }
        mainHandler.post {
            StreamService.onAnswer = onAnswer
            listener?.invoke(s)
        }
    }

    private fun createChannel() {
        val channel = NotificationChannel(CHANNEL_ID, "Трансляция", NotificationManager.IMPORTANCE_LOW)
        // Отдельный канал: вопрос о новом ПК должен всплывать поверх других приложений.
        val questions = NotificationChannel(
            CONFIRM_CHANNEL_ID, "Запросы на подключение", NotificationManager.IMPORTANCE_HIGH
        )
        getSystemService(NotificationManager::class.java).createNotificationChannels(listOf(channel, questions))
    }

    private fun buildQuestion(s: ClientSession): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        fun action(title: String, code: Int, name: String): Notification.Action {
            val i = Intent(this, StreamService::class.java).setAction(name).putExtra(EXTRA_REQUEST_ID, requestId)
            val pi = PendingIntent.getService(
                this, code, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
            )
            return Notification.Action.Builder(null, title, pi).build()
        }
        return Notification.Builder(this, CONFIRM_CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle("Разрешить этому ПК?")
            .setContentText("«${s.peerName}» (${s.address}) увидит экран телефона")
            .setContentIntent(open)
            .setTimeoutAfter(CONFIRM_TIMEOUT_MS)
            .addAction(action("Не разрешать", 2, ACTION_DENY))
            .addAction(action("Разрешить", 3, ACTION_ALLOW))
            .build()
    }

    private fun buildLockedNotice(): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(getString(R.string.locked_title))
            .setContentText(getString(R.string.locked_notice))
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
    }

    private fun buildNotification(text: String): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        val stop = PendingIntent.getService(
            this, 1, Intent(this, StreamService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle("CCnC")
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, "Закончить", stop).build())
            .build()
    }

    companion object {
        private const val TAG = "CCnC"
        private const val CHANNEL_ID = "stream"
        private const val NOTIFICATION_ID = 1

        private const val LOCKED_NOTIFICATION_ID = 3
        private const val CONFIRM_CHANNEL_ID = "confirm"
        private const val CONFIRM_NOTIFICATION_ID = 2
        private const val CONFIRM_TIMEOUT_MS = 60_000L
        private const val REJECT_PAUSE_MS = 30_000L
        private const val PEERS_KEY = "allowedPeers"

        const val ACTION_ALLOW = "com.ccnc.mirror.ALLOW"
        const val ACTION_DENY = "com.ccnc.mirror.DENY"
        private const val EXTRA_REQUEST_ID = "request"

        const val ACTION_START = "com.ccnc.mirror.START"
        const val ACTION_STOP = "com.ccnc.mirror.STOP"
        const val EXTRA_RESULT_CODE = "code"
        const val EXTRA_RESULT_DATA = "data"
        const val EXTRA_AUDIO = "audio"
        const val EXTRA_MAX_SIDE = "maxSide"

        private val mainHandler = Handler(Looper.getMainLooper())

        @Volatile
        var state: State = State.Idle
            private set

        /** Слушатель для экрана приложения; вызывается в главном потоке. */
        var listener: ((State) -> Unit)? = null

        /** Ответ на [State.Confirm]; вызывать из главного потока. */
        @Volatile
        var onAnswer: ((Boolean) -> Unit)? = null

        private fun peers(context: Context) = context.getSharedPreferences("peers", Context.MODE_PRIVATE)

        /** Ключи ПК, которые подключаются без вопроса. */
        fun allowedPeers(context: Context): Set<String> =
            peers(context).getStringSet(PEERS_KEY, null).orEmpty()

        private fun rememberPeer(context: Context, key: String) =
            peers(context).edit().putStringSet(PEERS_KEY, allowedPeers(context) + key).apply()

        /** После этого CCnC снова спросит о каждом ПК. */
        fun forgetPeers(context: Context) = peers(context).edit().clear().apply()

        fun start(context: Context, resultCode: Int, data: Intent, audio: Boolean, maxSide: Int) {
            val i = Intent(context, StreamService::class.java)
                .setAction(ACTION_START)
                .putExtra(EXTRA_RESULT_CODE, resultCode)
                .putExtra(EXTRA_RESULT_DATA, data)
                .putExtra(EXTRA_AUDIO, audio)
                .putExtra(EXTRA_MAX_SIDE, maxSide)
            context.startForegroundService(i)
        }

        fun stop(context: Context) {
            context.startService(Intent(context, StreamService::class.java).setAction(ACTION_STOP))
        }
    }
}
