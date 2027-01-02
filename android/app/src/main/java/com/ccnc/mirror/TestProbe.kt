package com.ccnc.mirror

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.location.LocationManager
import android.net.wifi.WifiManager
import android.net.wifi.p2p.WifiP2pManager
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.util.Log
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.nio.ByteBuffer

/**
 * TEST BUILDS ONLY, not for release. Finds out why video stops for 0.1 s on some Wi-Fi networks.
 *
 * Sends tiny numbered UDP packets to the PC in four Wi-Fi classes at once and every [PHASE_S] seconds moves
 * the video to another class. The PC writes down what arrives and when, see recorder.py. Everything the phone
 * itself knows goes to the PC over the cast's own connection as [Protocol.TYPE_TEST] text lines:
 * port,N | phase,dscp | state,… | scan,us | p2p,us,0/1 | f,pts,encoded after us,sent in us | r,seq,us
 * Nothing about the screen's contents, network names or addresses.
 */
class TestProbe(private val context: Context, private val session: ClientSession) {
    private val lines = ArrayList<String>()
    private val socket = DatagramSocket()
    @Volatile
    private var pc: Pair<InetAddress, Int>? = null
    private var p2p: WifiP2pManager.Channel? = null

    private val scans = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) = log("scan,${now()}")
    }

    private fun now() = System.nanoTime() / 1000

    private fun log(line: String) = synchronized(lines) { lines.add(line); Unit }

    /** A video frame made at [ptsUs] took [tookMs] to hand over to the network. */
    fun onFrame(ptsUs: Long, tookMs: Long) {
        val done = now()
        log("f,$ptsUs,${done - tookMs * 1000 - ptsUs},${tookMs * 1000}")
    }

    fun start() {
        log("port,${socket.localPort}")
        context.registerReceiver(scans, IntentFilter(WifiManager.SCAN_RESULTS_AVAILABLE_ACTION))
        Thread({ quietly("receive") { receive() } }, "test-receive").start()
        Thread({ quietly("send") { send() } }, "test-send").start()
        Thread({
            quietly("report") { report() }
            try { context.unregisterReceiver(scans) } catch (_: Exception) {}
            try { p2p?.close() } catch (_: Exception) {}
            socket.close()
        }, "test-report").start()
    }

    private fun quietly(name: String, block: () -> Unit) {
        try {
            block()
        } catch (e: Exception) {
            if (!session.isClosed) {
                Log.w("CCnC", "test: $name", e)
                log("error,$name,${e.javaClass.simpleName}")
            }
        }
    }

    private fun receive() {
        val packet = DatagramPacket(ByteArray(64), 64)
        while (!session.isClosed) {
            socket.receive(packet)
            if (packet.address.hostAddress != session.address || packet.length < 4) continue
            log("r,${ByteBuffer.wrap(packet.data).int},${now()}")
            pc = packet.address to packet.port
        }
    }

    private fun send() {
        val b = ByteArray(PROBE_BYTES)
        var n = 0
        var next = System.nanoTime()
        while (!session.isClosed) {
            val (address, port) = pc ?: run { Thread.sleep(50); next = System.nanoTime(); null } ?: continue
            val dscp = CLASSES[n % CLASSES.size]
            socket.trafficClass = dscp shl 2
            ByteBuffer.wrap(b).put(dscp.toByte()).putInt(n / CLASSES.size).putLong(now())
            n++
            try { socket.send(DatagramPacket(b, b.size, address, port)) } catch (_: java.io.IOException) {}
            next += PROBE_EVERY_NS
            val wait = next - System.nanoTime()
            if (wait > 0) Thread.sleep(wait / 1_000_000, (wait % 1_000_000).toInt()) else next -= wait
        }
    }

    private fun report() {
        val wifi = context.applicationContext.getSystemService(WifiManager::class.java)
        val power = context.applicationContext.getSystemService(PowerManager::class.java)
        val location = context.applicationContext.getSystemService(LocationManager::class.java)
        val direct = context.applicationContext.getSystemService(WifiP2pManager::class.java)
        quietly("p2p") { p2p = direct?.initialize(context, Looper.getMainLooper(), null) }
        var second = 0
        while (!session.isClosed) {
            if (second % PHASE_S == 0) {
                val dscp = PHASES[second / PHASE_S % PHASES.size]
                session.setTrafficClass(dscp)
                log("phase,$dscp,${now()}")
            }
            second++
            quietly("state") {
                @Suppress("DEPRECATION")
                val i = wifi.connectionInfo
                @Suppress("DEPRECATION")
                val scanAlways = wifi.isScanAlwaysAvailable
                val bluetooth = Settings.Global.getInt(context.contentResolver, Settings.Global.BLUETOOTH_ON, -1)
                log("state,${i.frequency},${i.rssi},${i.txLinkSpeedMbps},${i.rxLinkSpeedMbps}," +
                    "scan=$scanAlways,bt=$bluetooth,loc=${location.isLocationEnabled},save=${power.isPowerSaveMode}")
            }
            quietly("p2p") {
                p2p?.let { c ->
                    direct?.requestDiscoveryState(c) { state ->
                        val on = state == WifiP2pManager.WIFI_P2P_DISCOVERY_STARTED
                        log("p2p,${now()},${if (on) 1 else 0}")
                        // The first 15 s show whether the pauses come from it; then try without it.
                        if (on && second > 15) direct.stopPeerDiscovery(c, null)
                    }
                }
            }
            Thread.sleep(1000)
            val text = synchronized(lines) { lines.joinToString("\n").also { lines.clear() } }.toByteArray()
            session.send(Protocol.TYPE_TEST, 0, text, text.size)
        }
    }

    companion object {
        // Wi-Fi sorts packets by DSCP: 0 = ordinary, 34 and 40 = video (two separate queues), 48 = voice.
        private val CLASSES = intArrayOf(0, 34, 40, 48)
        private val PHASES = intArrayOf(34, 48, 0)
        private const val PHASE_S = 20
        private const val PROBE_BYTES = 160
        private const val PROBE_EVERY_NS = 5_000_000L  // 20 ms in each class
    }
}
