package com.ccnc.mirror

import android.util.Log
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress

/** Answers UDP discovery requests from the PC program. */
class DiscoveryResponder(
    private val name: String,
    private val isBusy: () -> Boolean,
) : Thread("ccnc-discovery") {

    @Volatile
    private var socket: DatagramSocket? = null

    override fun run() {
        try {
            val s = DatagramSocket(null)
            s.reuseAddress = true
            s.broadcast = true
            s.bind(InetSocketAddress(Protocol.DISCOVERY_PORT))
            socket = s
            val buf = ByteArray(256)
            while (!isInterrupted) {
                val packet = DatagramPacket(buf, buf.size)
                s.receive(packet)
                val msg = String(packet.data, 0, packet.length, Charsets.UTF_8)
                if (!msg.startsWith("CCNC?")) continue
                val busy = if (isBusy()) 1 else 0
                val reply = "CCNC!|${name.replace('|', ' ')}|${Protocol.STREAM_PORT}|$busy"
                    .toByteArray(Charsets.UTF_8)
                s.send(DatagramPacket(reply, reply.size, packet.socketAddress))
            }
        } catch (e: Exception) {
            if (socket?.isClosed != true) Log.w(TAG, "discovery stopped", e)
        } finally {
            socket?.close()
        }
    }

    fun shutdown() {
        interrupt()
        socket?.close()
    }

    companion object {
        private const val TAG = "CCnC"
    }
}
