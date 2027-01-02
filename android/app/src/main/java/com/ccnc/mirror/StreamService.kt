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
import kotlin.math.roundToInt

class StreamService : Service() {

    sealed class State {
        object Idle : State()
        data class Waiting(val ips: List<String>) : State()
        /** The computer peer asks to see the screen; the answer goes to [onAnswer]. */
        data class Confirm(val peer: String) : State()
        data class Streaming(val peer: String) : State()
        /** The phone was locked and Android stopped the cast. */
        object Locked : State()
        data class Error(val messageId: Int) : State()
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
    private var pending: ClientSession? = null  // the PC we are asking the user about
    private var requestId = 0
    private val confirmTimeout = Runnable { pending?.let { answer(it, false) } }
    private val rejectedUntil = HashMap<String, Long>()  // PC address -> when it may ask again
    private var serverSocket: ServerSocket? = null
    private var discovery: DiscoveryResponder? = null
    private var multicastLock: WifiManager.MulticastLock? = null
    private var wifiLocks = emptyList<WifiManager.WifiLock>()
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
            // Screen rotation: restart the encoder with the new size.
            if (captureSize() != currentSize) restartEncoder()
        }
    }

    private fun restartEncoder() {
        if (session == null) return
        val size = captureSize()
        try {
            encoder?.start(size.first, size.second)
            currentSize = size
        } catch (e: Exception) {
            Log.w(TAG, "encoder restart failed", e)
            session?.close()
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

        // On Android 14+ startForeground must be called BEFORE getMediaProjection.
        startForeground(
            NOTIFICATION_ID,
            buildNotification(getString(R.string.waiting_notice)),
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
            setState(State.Error(R.string.error_permission))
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
            // Low latency works only while CCnC itself is on the screen. The older mode has no such condition,
            // though many phones with Android 14+ treat it as low latency too.
            @Suppress("DEPRECATION")
            wifiLocks = listOf(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, WifiManager.WIFI_MODE_FULL_HIGH_PERF).map {
                wifi.createWifiLock(it, "ccnc").apply { setReferenceCounted(false); acquire() }
            }

            // FLAG_KEEP_SCREEN_ON works only in the CCnC window, while people usually cast other apps.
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
            setState(State.Error(R.string.error_start))
            stopSelf()
        }
    }

    /**
     * The system stopped the cast (on the [control] thread). Since Android 15 QPR1 it does so every time
     * the screen is locked, and casting can only continue with a new permission from the user.
     */
    private fun onProjectionStopped() {
        if (projection == null) return  // we stopped it ourselves in onDestroy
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
                    ClientSession.open(socket, tls, getString(R.string.unknown_pc)) { closed ->
                        control.post { onSessionClosed(closed) }
                    }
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
                    setState(State.Error(R.string.error_network))
                }
            }
        }
    }

    /** A known PC connects right away; for a new one we ask the user. */
    private fun requestSession(s: ClientSession) {
        val blocked = (rejectedUntil[s.address] ?: 0) > SystemClock.elapsedRealtime()
        if (session != null || pending != null || virtualDisplay == null || s.isClosed || blocked) {
            // Already casting to another PC, or this one has just been refused.
            s.close()
            return
        }
        s.watch(onScreenRate = { control.post { if (session === s && encoder?.outdated == true) restartEncoder() } })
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
        val probe = TestProbe(applicationContext, s)
        val enc = ScreenEncoder(
            vd, dpi, refreshRate(), bitRate,
            sink = { type, pts, data, len ->
                val start = SystemClock.elapsedRealtime()
                s.send(type, pts, data, len)
                if (type != Protocol.TYPE_VIDEO_CONFIG) probe.onFrame(pts, SystemClock.elapsedRealtime() - start)
            },
            onSize = { w, h -> s.sendSize(w, h) },
            bitRateLimit = { s.bitRateLimit },
            pcRate = { s.screenRate },
        )
        try {
            enc.start(size.first, size.second)
        } catch (e: Exception) {
            Log.e(TAG, "encoder start failed", e)
            setState(State.Error(R.string.error_encoder))
            s.close()
            return
        }
        encoder = enc
        Thread({ statsLoop(s, enc) }, "ccnc-stats").start()
        probe.start()

        if (audioEnabled) {
            val projection = projection ?: return
            val a = AudioCapture(projection) { type, pts, data, len -> s.send(type, pts, data, len) }
            if (a.start()) audio = a
        }
        screenLock?.acquire()  // released in onSessionClosed
        setState(State.Streaming(s.peerName))
    }

    private fun statsLoop(s: ClientSession, enc: ScreenEncoder) {
        val wifi = applicationContext.getSystemService(WifiManager::class.java)
        var frames = enc.frames
        while (!s.isClosed) {
            Thread.sleep(1000)
            @Suppress("DEPRECATION")
            val info = wifi.connectionInfo
            @Suppress("DEPRECATION")
            val ip = info?.ipAddress ?: 0
            val address = (0..3).joinToString(".") { (ip ushr (8 * it) and 0xFF).toString() }
            val onWifi = info != null && address == s.localAddress
            val now = enc.frames
            s.sendStats(
                if (onWifi) info!!.frequency else 0, if (onWifi) info!!.rssi else 0,
                if (onWifi) info!!.linkSpeed else 0, now - frames, enc.bitRate / 1000, enc.busyPercent,
            )
            frames = now
        }
    }

    private fun onSessionClosed(s: ClientSession) {
        if (pending === s) {  // the PC gave up while we were asking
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

    /** The highest refresh rate of the screen: the system changes the current one all the time. */
    private fun refreshRate(): Int {
        val display = getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
        return display.supportedModes.maxOf { it.refreshRate }.roundToInt().coerceIn(60, 120)
    }

    /** Picture size: same as the screen, but the long side is at most maxSide; a multiple of 8. */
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
            projection = null  // the "waiting for the computer" state is no longer needed
            pending?.let { clearPending(); it.close() }
            session?.let { onSessionClosed(it); it.close() }
            try { serverSocket?.close() } catch (_: Exception) {}
            discovery?.shutdown()
            virtualDisplay?.release()
            virtualDisplay = null
            p?.stop()
            multicastLock?.release()
            wifiLocks.forEach { it.release() }
            synchronized(done) { done.notifyAll() }
        }
        synchronized(done) {
            try { done.wait(2000) } catch (_: InterruptedException) {}
        }
        controlThread.quitSafely()
        if (state !is State.Error && state !is State.Locked) setState(State.Idle)
        super.onDestroy()
    }

    /** [onAnswer] is needed only for [State.Confirm]: the answer is about this very PC. */
    private fun setState(s: State, onAnswer: ((Boolean) -> Unit)? = null) {
        state = s
        val text = when (s) {
            is State.Waiting -> getString(R.string.waiting_notice)
            is State.Confirm -> getString(R.string.confirm_notice, s.peer)
            is State.Streaming -> getString(R.string.live_notice, s.peer)
            is State.Error -> getString(s.messageId)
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
        val channel = NotificationChannel(
            CHANNEL_ID, getString(R.string.channel_stream), NotificationManager.IMPORTANCE_LOW
        )
        // A separate channel: the question about a new PC must pop up over other apps.
        val questions = NotificationChannel(
            CONFIRM_CHANNEL_ID, getString(R.string.channel_requests), NotificationManager.IMPORTANCE_HIGH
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
            .setContentTitle(getString(R.string.question_title))
            .setContentText(getString(R.string.question_text, s.peerName, s.address))
            .setContentIntent(open)
            .setTimeoutAfter(CONFIRM_TIMEOUT_MS)
            .addAction(action(getString(R.string.deny), 2, ACTION_DENY))
            .addAction(action(getString(R.string.allow), 3, ACTION_ALLOW))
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
            .addAction(Notification.Action.Builder(null, getString(R.string.finish), stop).build())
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

        /** Listener for the app's screen; called on the main thread. */
        var listener: ((State) -> Unit)? = null

        /** Answer to [State.Confirm]; call it from the main thread. */
        @Volatile
        var onAnswer: ((Boolean) -> Unit)? = null

        private fun peers(context: Context) = context.getSharedPreferences("peers", Context.MODE_PRIVATE)

        /** Keys of the PCs that connect without a question. */
        fun allowedPeers(context: Context): Set<String> =
            peers(context).getStringSet(PEERS_KEY, null).orEmpty()

        private fun rememberPeer(context: Context, key: String) =
            peers(context).edit().putStringSet(PEERS_KEY, allowedPeers(context) + key).apply()

        /** After this CCnC asks about every PC again. */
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
