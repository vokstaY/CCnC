package com.ccnc.mirror

import android.hardware.display.VirtualDisplay
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import android.view.Surface

/**
 * Encodes the contents of a VirtualDisplay to H.264 and passes the packets to [sink].
 * There is one VirtualDisplay per MediaProjection session (Android 14+ does not allow creating it again),
 * so the encoder only swaps its Surface.
 */
class ScreenEncoder(
    private val display: VirtualDisplay,
    private val dpi: Int,
    private val refreshRate: Int,
    maxBitRate: Int,
    private val sink: (type: Int, ptsUs: Long, data: ByteArray, len: Int) -> Unit,
    private val onSize: (width: Int, height: Int) -> Unit,
    /** What the network can carry according to the PC, bit/s; 0 = no limit. */
    private val bitRateLimit: () -> Int,
    /** Refresh rate of the PC's screen, Hz; 0 = unknown. */
    private val pcRate: () -> Int,
) {
    private val rate = BitrateControl(maxBitRate)
    private var codec: MediaCodec? = null
    private var surface: Surface? = null
    private var thread: Thread? = null

    /** Encoded frames since the start. */
    @Volatile
    var frames = 0
        private set
    val bitRate: Int get() = rate.bitRate
    val busyPercent: Int get() = rate.busyPercent

    private var frameLimit = 0

    /** The PC's screen has changed and needs another frame rate: start again. */
    val outdated: Boolean get() = frameLimit != findFrameLimit()

    @Volatile
    private var running = false

    @Synchronized
    fun start(width: Int, height: Int) {
        stopInternal()
        frameLimit = findFrameLimit()
        val c = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
        try {
            c.configure(buildFormat(c, width, height), null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        } catch (e: Exception) {
            // Some encoders cannot handle large sizes with our settings.
            Log.w(TAG, "configure failed for ${width}x$height, retrying with defaults", e)
            c.reset()
            val f = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height)
            f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
            f.setInteger(MediaFormat.KEY_BIT_RATE, rate.bitRate)
            f.setInteger(MediaFormat.KEY_FRAME_RATE, 30)
            f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2)
            c.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        }
        val s = c.createInputSurface()
        c.start()
        codec = c
        surface = s
        display.resize(width, height, dpi)
        display.surface = s
        onSize(width, height)

        running = true
        thread = Thread({ drain(c) }, "ccnc-video").also { it.start() }
    }

    @Synchronized
    fun stop() = stopInternal()

    private fun stopInternal() {
        running = false
        thread?.let {
            try {
                it.join(1000)
            } catch (_: InterruptedException) {
            }
        }
        thread = null
        try {
            display.surface = null
        } catch (_: Exception) {
        }
        codec?.let {
            try { it.stop() } catch (_: Exception) {}
            try { it.release() } catch (_: Exception) {}
        }
        codec = null
        surface?.release()
        surface = null
    }

    /**
     * Frames per second that the PC can show, if that is every second, third… frame of this phone; otherwise 0.
     * The other frames would only take bits away from the ones people see.
     */
    private fun findFrameLimit(): Int {
        val pc = pcRate()
        return if (pc in 30 until refreshRate && refreshRate % pc == 0) pc else 0
    }

    private fun buildFormat(c: MediaCodec, width: Int, height: Int): MediaFormat {
        val f = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height)
        f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
        f.setInteger(MediaFormat.KEY_BIT_RATE, rate.bitRate)
        // Encode every frame of a 90 or 120 Hz screen if the encoder can and the PC has a use for them.
        // Android's own limiter keeps frames on a fixed grid. A 60 fps grid is fine at 120 Hz, but at 90 Hz
        // the spacing alternates (11 and 22 ms) and motion stutters, so there the PC picks the frames itself.
        val abilities = c.codecInfo.getCapabilitiesForType(MediaFormat.MIMETYPE_VIDEO_AVC)
        val fast = refreshRate > 60 &&
            abilities.videoCapabilities?.areSizeAndRateSupported(width, height, refreshRate.toDouble()) == true
        val limit = if (frameLimit > 0) frameLimit else if (fast) 0 else 60
        f.setInteger(MediaFormat.KEY_FRAME_RATE, if (limit > 0) limit else refreshRate)
        if (limit > 0) f.setFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER, limit.toFloat())
        // Otherwise the encoder sends up to twice the bitrate we ask for when the whole screen moves.
        val constant = MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR
        if (abilities.encoderCapabilities?.isBitrateModeSupported(constant) == true) {
            f.setInteger(MediaFormat.KEY_BITRATE_MODE, constant)
        }
        f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 3)
        // The screen has stopped changing: encode the last frame a few more times so that it surely arrives
        // and becomes sharp. There are only a few repeats, then no frames until the screen changes.
        f.setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 100_000L)
        f.setInteger(MediaFormat.KEY_PRIORITY, 0) // realtime
        f.setInteger(MediaFormat.KEY_LATENCY, 0)
        return f
    }

    private fun drain(c: MediaCodec) {
        val info = MediaCodec.BufferInfo()
        var bytes = ByteArray(256 * 1024)
        try {
            while (running) {
                val index = c.dequeueOutputBuffer(info, 50_000)
                if (index < 0) continue
                val buffer = c.getOutputBuffer(index)
                if (buffer != null && info.size > 0) {
                    if (bytes.size < info.size) bytes = ByteArray(info.size * 2)
                    buffer.position(info.offset)
                    buffer.limit(info.offset + info.size)
                    buffer.get(bytes, 0, info.size)
                    val type = when {
                        info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0 -> Protocol.TYPE_VIDEO_CONFIG
                        info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0 -> Protocol.TYPE_VIDEO_KEYFRAME
                        else -> Protocol.TYPE_VIDEO_FRAME
                    }
                    val start = SystemClock.elapsedRealtime()
                    sink(type, info.presentationTimeUs, bytes, info.size)
                    frames++
                    val now = SystemClock.elapsedRealtime()
                    if (rate.onSent(now, now - start, info.size, bitRateLimit())) {
                        Log.i(TAG, "bitrate ${rate.bitRate}")
                        c.setParameters(Bundle().apply {
                            putInt(MediaCodec.PARAMETER_KEY_VIDEO_BITRATE, rate.bitRate)
                        })
                    }
                }
                c.releaseOutputBuffer(index, false)
            }
        } catch (e: Exception) {
            if (running) Log.w(TAG, "video encoder loop failed", e)
        }
    }

    companion object {
        private const val TAG = "CCnC"
    }
}
