package com.ccnc.mirror

import android.annotation.SuppressLint
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.projection.MediaProjection
import android.util.Log

/**
 * Захватывает звук, который проигрывают приложения на телефоне (Android 10+).
 * Важно: приложения могут запретить захват своего звука (часть стримингов, звонки).
 */
class AudioCapture(
    private val projection: MediaProjection,
    private val sink: (ptsUs: Long, data: ByteArray, len: Int) -> Unit,
) {
    private var record: AudioRecord? = null
    private var thread: Thread? = null

    @Volatile
    private var running = false

    /** @return true, если захват звука удалось запустить. */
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
        while (running) {
            val n = r.read(buf, 0, buf.size)
            if (n > 0) sink(System.nanoTime() / 1000, buf, n)
            else if (n < 0) break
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
        // 10 мс стерео 16 бит при 48 кГц
        const val CHUNK_BYTES = 480 * 2 * 2
    }
}
