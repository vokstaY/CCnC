package com.ccnc.mirror

/**
 * Fits the video bitrate to the network. The socket buffer is small (see [ClientSession]), so when the
 * network cannot keep up, sending a frame blocks. Often blocked: send less. No blocking for a while: try more.
 */
class BitrateControl(private val max: Int) {
    var bitRate = max
        private set

    private val min = minOf(max, MIN_BIT_RATE)
    private var windowStart = 0L
    private var blocked = 0L
    private var lastDrop = 0L
    private var lastRaise = 0L

    /** A frame took [tookMs] to send. Returns true if [bitRate] has changed. */
    fun onSent(nowMs: Long, tookMs: Long): Boolean {
        if (windowStart == 0L) windowStart = nowMs - tookMs
        blocked += tookMs
        val window = nowMs - windowStart
        if (window < WINDOW_MS) return false
        val busy = blocked.toDouble() / window
        windowStart = nowMs
        blocked = 0
        val old = bitRate
        if (busy > 0.3) {
            bitRate = maxOf(min, bitRate / 4 * 3)
            lastDrop = nowMs
        } else if (busy < 0.05 && nowMs - lastDrop > CALM_MS && nowMs - lastRaise > RAISE_EVERY_MS) {
            bitRate = minOf(max, bitRate / 20 * 23)
            lastRaise = nowMs
        }
        return bitRate != old
    }

    companion object {
        private const val MIN_BIT_RATE = 1_500_000
        private const val WINDOW_MS = 500L
        private const val CALM_MS = 5_000L
        private const val RAISE_EVERY_MS = 2_000L
    }
}
