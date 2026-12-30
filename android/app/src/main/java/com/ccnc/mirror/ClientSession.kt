package com.ccnc.mirror

import java.io.BufferedOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.IOException
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket

/** Одно подключение программы на ПК. Пакеты пишут потоки видео и звука, поэтому send() синхронизирован. */
class ClientSession private constructor(
    private val raw: Socket,
    private val socket: SSLSocket,
    private val onClosed: (ClientSession) -> Unit,
) {
    private val input = DataInputStream(socket.getInputStream())
    private val out = DataOutputStream(BufferedOutputStream(socket.getOutputStream(), 128 * 1024))
    private val closed = AtomicBoolean(false)

    var peerName: String = "ПК"
        private set

    /** Permanent key of the PC for this phone, so we don't ask about it every time. */
    var peerKey: String = ""
        private set

    val address: String = socket.inetAddress?.hostAddress.orEmpty()

    val isClosed: Boolean get() = closed.get()

    /** Читает приветствие ПК. Возвращает false, если это не наша программа. */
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
            // Имя показываем в вопросе «Разрешить этому ПК?», поэтому убираем переносы и обрезаем.
            peerName = String(name, Charsets.UTF_8).filterNot { it.isISOControl() }.trim().take(60).ifBlank { "ПК" }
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

    /** Сообщает ПК причину конца трансляции. Не ждёт дольше [timeoutMs], если сеть стоит. */
    fun sendEnd(reason: Int, timeoutMs: Long = 500) {
        val t = Thread({ send(Protocol.TYPE_END, 0, byteArrayOf(reason.toByte()), 1) }, "ccnc-end")
        t.start()
        try { t.join(timeoutMs) } catch (_: InterruptedException) {}
    }

    /** Ждёт, пока ПК закроет соединение (ПК ничего не шлёт после приветствия). */
    fun watchDisconnect() {
        Thread({
            try {
                while (input.read() >= 0) { /* игнорируем */ }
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
        private const val HELLO_TIMEOUT_MS = 5000

        /** Encrypts a new connection. Throws if the other side does not speak TLS. */
        fun open(raw: Socket, tls: SSLContext, onClosed: (ClientSession) -> Unit): ClientSession {
            raw.tcpNoDelay = true
            raw.soTimeout = HELLO_TIMEOUT_MS
            val socket = tls.socketFactory.createSocket(raw, raw.inetAddress.hostAddress, raw.port, true) as SSLSocket
            socket.useClientMode = false
            socket.enabledProtocols = arrayOf("TLSv1.3")
            socket.soTimeout = HELLO_TIMEOUT_MS
            socket.startHandshake()
            return ClientSession(raw, socket, onClosed)
        }
    }
}
