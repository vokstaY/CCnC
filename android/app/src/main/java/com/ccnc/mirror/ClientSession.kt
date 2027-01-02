package com.ccnc.mirror

import java.io.BufferedOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.IOException
import java.net.Socket
import java.nio.ByteBuffer
import java.util.concurrent.atomic.AtomicBoolean
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket

/** One connection from the PC program. The video and audio threads both write packets, so send() is synchronized. */
class ClientSession private constructor(
    private val raw: Socket,
    private val socket: SSLSocket,
    private val unknownName: String,
    private val onClosed: (ClientSession) -> Unit,
) {
    private val input = DataInputStream(socket.getInputStream())
    private val out = DataOutputStream(BufferedOutputStream(socket.getOutputStream(), 128 * 1024))
    private val closed = AtomicBoolean(false)

    var peerName: String = unknownName
        private set

    /** Permanent key of the PC for this phone, so we don't ask about it every time. */
    var peerKey: String = ""
        private set

    val localAddress: String = socket.localAddress?.hostAddress.orEmpty()

    val address: String = socket.inetAddress?.hostAddress.orEmpty()

    val isClosed: Boolean get() = closed.get()

    /** Reads the PC's greeting. Returns false if it is not our program. */
    fun readHello(): Boolean {
        return try {
            val magic = ByteArray(4)
            input.readFully(magic)
            if (String(magic, Charsets.US_ASCII) != Protocol.MAGIC) return false
            val version = input.readUnsignedByte()
            if (version < Protocol.VERSION) return false
            val nameLen = input.readUnsignedShort()
            val name = ByteArray(nameLen)
            input.readFully(name)
            // The name appears in the "Allow this PC?" question, so strip line breaks and cut it short.
            peerName = String(name, Charsets.UTF_8).filterNot { it.isISOControl() }.trim().take(60).ifBlank { unknownName }
            val key = ByteArray(Protocol.PEER_KEY_BYTES)
            input.readFully(key)
            peerKey = key.joinToString("") { "%02x".format(it) }
            socket.soTimeout = 0
            true
        } catch (_: Exception) {
            false
        }
    }

    fun sendHello(deviceName: String, flags: Int) {
        synchronized(out) {
            try {
                val name = deviceName.toByteArray(Charsets.UTF_8)
                out.write(Protocol.MAGIC.toByteArray(Charsets.US_ASCII))
                out.writeByte(Protocol.VERSION)
                out.writeShort(name.size)
                out.write(name)
                out.writeByte(flags)
                out.flush()
            } catch (_: IOException) {
                close()
            }
        }
    }

    fun send(type: Int, ptsUs: Long, data: ByteArray, len: Int) {
        if (closed.get()) return
        synchronized(out) {
            try {
                out.writeByte(type)
                out.writeLong(ptsUs)
                out.writeInt(len)
                out.write(data, 0, len)
                out.flush()
            } catch (_: IOException) {
                close()
            }
        }
    }

    fun sendSize(width: Int, height: Int) {
        val b = ByteArray(8)
        for (i in 0 until 4) b[i] = (width ushr (24 - 8 * i)).toByte()
        for (i in 0 until 4) b[4 + i] = (height ushr (24 - 8 * i)).toByte()
        send(Protocol.TYPE_VIDEO_SIZE, 0, b, 8)
    }

    /**
     * Once a second, for the numbers the PC shows with the I key: 6 x i32: Wi-Fi frequency in MHz (0 if this
     * connection does not use Wi-Fi), signal in dBm, link speed in Mbps, encoded frames per second,
     * video bitrate in kbps, percentage of time spent waiting for the network.
     */
    fun sendStats(vararg values: Int) {
        val b = ByteBuffer.allocate(4 * values.size)
        values.forEach { b.putInt(it) }
        send(Protocol.TYPE_PHONE_STATS, 0, b.array(), b.capacity())
    }

    /** Tells the PC why the cast ended. Waits no longer than [timeoutMs] if the network is stuck. */
    fun sendEnd(reason: Int, timeoutMs: Long = 500) {
        val t = Thread({ send(Protocol.TYPE_END, 0, byteArrayOf(reason.toByte()), 1) }, "ccnc-end")
        t.start()
        try { t.join(timeoutMs) } catch (_: InterruptedException) {}
    }

    /** Bits per second that the network can carry according to the PC, 0 if it sees no limit. */
    @Volatile
    var bitRateLimit = 0
        private set

    /** Refresh rate of the PC's screen in Hz, 0 until the PC has told it. */
    @Volatile
    var screenRate = 0
        private set

    /** Reads the PC's messages until it closes the connection. [onScreenRate]: [screenRate] has changed. */
    fun watch(onScreenRate: () -> Unit) {
        Thread({
            try {
                while (true) {
                    val type = input.read()
                    if (type < 0) break
                    val value = input.readInt()
                    when (type) {
                        Protocol.PC_BITRATE_LIMIT -> bitRateLimit = value.coerceIn(0, MAX_LIMIT_KBPS) * 1000
                        Protocol.PC_SCREEN_RATE -> {
                            screenRate = value
                            onScreenRate()
                        }
                    }
                }
            } catch (_: Exception) {
            }
            close()
        }, "ccnc-reader").start()
    }

    fun close() {
        if (!closed.compareAndSet(false, true)) return
        // Close the TCP socket first: closing TLS wants to say goodbye and would wait for a stuck network.
        for (s in listOf(raw, socket)) {
            try {
                s.close()
            } catch (_: Exception) {
            }
        }
        onClosed(this)
    }

    companion object {
        private const val MAX_LIMIT_KBPS = 1_000_000
        private const val HELLO_TIMEOUT_MS = 5000
        private const val SEND_BUFFER_BYTES = 64 * 1024
        private const val DSCP_CS6 = 48  // Wi-Fi puts it into the voice queue (WMM access category AC_VO)

        /** Encrypts a new connection. Throws if the other side does not speak TLS. */
        fun open(raw: Socket, tls: SSLContext, unknownName: String, onClosed: (ClientSession) -> Unit): ClientSession {
            raw.tcpNoDelay = true
            // When a Wi-Fi packet is missing, the receiver holds back everything that follows it in the same
            // queue, hoping that it still comes: about 0.1 s in the ordinary and video queues, much less in the
            // voice one. Measured on a 2.4 GHz router: 1.3 to 1.5 such pauses a second in the first two, 0.2 here.
            try { raw.trafficClass = DSCP_CS6 shl 2 } catch (_: IOException) {}
            // About 0.1 s of video. A bigger queue only adds delay and hides a slow network from BitrateControl.
            raw.sendBufferSize = SEND_BUFFER_BYTES
            raw.soTimeout = HELLO_TIMEOUT_MS
            val socket = tls.socketFactory.createSocket(raw, raw.inetAddress.hostAddress, raw.port, true) as SSLSocket
            socket.useClientMode = false
            socket.enabledProtocols = arrayOf("TLSv1.3")
            socket.soTimeout = HELLO_TIMEOUT_MS
            socket.startHandshake()
            return ClientSession(raw, socket, unknownName, onClosed)
        }
    }
}
