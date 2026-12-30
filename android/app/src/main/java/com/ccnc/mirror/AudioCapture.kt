package com.ccnc.mirror

import android.annotation.SuppressLint
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaFormat
import android.media.projection.MediaProjection
import android.util.Log

/**
 * Captures the sound that apps play on the phone (Android 10+).
 * Note: apps can forbid capturing their sound (some streaming services, calls).
 */
class AudioCapture(
    private val projection: MediaProjection,
    private val sink: (type: Int, ptsUs: Long, data: ByteArray, len: Int) -> Unit,
) {
    private var record: AudioRecord? = null
    private var thread: Thread? = null

    @Volatile
    private var running = false

    /** @return true if audio capture has started. */
    @SuppressLint("MissingPermission")
    fun start(): Boolean {
        return try {
            val config = AudioPlaybackCaptureConfiguration.Builder(projection)
                .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                .addMatchingUsage(AudioAttributes.USAGE_GAME)
                .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN)
                .build()
            val format = AudioFormat.Builder()
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setSampleRate(Protocol.AUDIO_SAMPLE_RATE)
                .setChannelMask(AudioFormat.CHANNEL_IN_STEREO)
                .build()
            val minBuf = AudioRecord.getMinBufferSize(
                Protocol.AUDIO_SAMPLE_RATE, AudioFormat.CHANNEL_IN_STEREO, AudioFormat.ENCODING_PCM_16BIT
            )
            val r = AudioRecord.Builder()
                .setAudioFormat(format)
                .setBufferSizeInBytes(maxOf(minBuf, CHUNK_BYTES * 8))
                .setAudioPlaybackCaptureConfig(config)
                .build()
            if (r.state != AudioRecord.STATE_INITIALIZED) {
                r.release()
                return false
            }
            r.startRecording()
            record = r
            running = true
            thread = Thread({ loop(r) }, "ccnc-audio").also { it.start() }
            true
        } catch (e: Exception) {
            Log.w(TAG, "audio capture unavailable", e)
            false
        }
    }

    private fun loop(r: AudioRecord) {
        val buf = ByteArray(CHUNK_BYTES)
        var opus = createOpus()
        try {
            while (running) {
                val n = r.read(buf, 0, buf.size)
                if (n < 0) break
                if (n == 0) continue
                val now = System.nanoTime() / 1000
                val encoder = opus
                if (encoder == null) {
                    sink(Protocol.TYPE_AUDIO_PCM, now, buf, n)
                    continue
                }
                try {
                    encode(encoder, now, buf, n)
                } catch (e: IllegalStateException) {
                    Log.w(TAG, "Opus failed, sending plain sound", e)
                    encoder.release()
                    opus = null
                }
            }
        } finally {
            opus?.release()
        }
    }

    /** Plain sound takes 1.5 Mbps, which a busy Wi-Fi may not have to spare; Opus takes a tenth of that. */
    private fun createOpus(): MediaCodec? {
        var c: MediaCodec? = null
        return try {
            c = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_OPUS)
            val f = MediaFormat.createAudioFormat(
                MediaFormat.MIMETYPE_AUDIO_OPUS, Protocol.AUDIO_SAMPLE_RATE, Protocol.AUDIO_CHANNELS
            )
            f.setInteger(MediaFormat.KEY_BIT_RATE, OPUS_BIT_RATE)
            c.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            c.start()
            c
        } catch (e: Exception) {
            Log.w(TAG, "no Opus encoder, sending plain sound", e)
            c?.release()
            null
        }
    }

    private val info = MediaCodec.BufferInfo()

    private fun encode(c: MediaCodec, ptsUs: Long, pcm: ByteArray, len: Int) {
        var index = c.dequeueInputBuffer(0)
        if (index < 0) {
            drain(c, ptsUs)
            index = c.dequeueInputBuffer(20_000)
        }
        if (index >= 0) {
            c.getInputBuffer(index)!!.apply { clear(); put(pcm, 0, len) }
            c.queueInputBuffer(index, 0, len, ptsUs, 0)
        }
        drain(c, ptsUs)
    }

    private fun drain(c: MediaCodec, ptsUs: Long) {
        while (true) {
            val index = c.dequeueOutputBuffer(info, 0)
            if (index == MediaCodec.INFO_TRY_AGAIN_LATER) return
            if (index < 0) continue
            if (info.size > 0 && info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0) {
                val packet = ByteArray(info.size)
                c.getOutputBuffer(index)!!.apply { position(info.offset); get(packet) }
                sink(Protocol.TYPE_AUDIO_OPUS, ptsUs, packet, packet.size)
            }
            c.releaseOutputBuffer(index, false)
        }
    }

    fun stop() {
        running = false
        record?.let {
            try { it.stop() } catch (_: Exception) {}
        }
        thread?.let {
            try { it.join(500) } catch (_: InterruptedException) {}
        }
        record?.release()
        record = null
        thread = null
    }

    companion object {
        private const val TAG = "CCnC"
        // 10 ms of 16-bit stereo at 48 kHz
        const val CHUNK_BYTES = 480 * 2 * 2
        private const val OPUS_BIT_RATE = 128_000
    }
}
