package com.ccnc.mirror

/**
 * Fits the video bitrate to the network. The socket buffer is small (see [ClientSession]), so when the
 * network cannot keep up, sending a frame blocks. Often blocked: send less. No blocking for a while: try more.
 * The PC also sees short pauses that the buffer hides, and tells us the most the network can carry.
 */
class BitrateControl(private val max: Int) {
    var bitRate = max
        private set

    private val min = minOf(max, MIN_BIT_RATE)
    private var windowStart = 0L
    private var blocked = 0L
    private var bytes = 0L
    private var lastDrop = 0L
    private var lastRaise = 0L

    /** Share of the time spent waiting for the network, percent. */
    @Volatile
    var busyPercent = 0
        private set

    /**
     * A frame of [size] bytes took [tookMs] to send, and the PC allows [limit] bit/s (0 = no limit).
     * Returns true if [bitRate] has changed.
     */
    fun onSent(nowMs: Long, tookMs: Long, size: Int, limit: Int): Boolean {
        if (windowStart == 0L) windowStart = nowMs - tookMs
        blocked += tookMs
        bytes += size
        val window = nowMs - windowStart
        if (window < WINDOW_MS) return false
        val busy = blocked.toDouble() / window
        val delivered = bytes * 8000 / window  // bit/s
        busyPercent = (busy * 100).toInt()
        windowStart = nowMs
        blocked = 0
        bytes = 0
        val old = bitRate
        if (busy > 0.3) {
            // Go a little below what got through, but at most halve the rate: it may be a short hiccup.
            bitRate = minOf(delivered * 85 / 100, bitRate * 3L / 4).toInt().coerceAtLeast(maxOf(min, bitRate / 2))
            lastDrop = nowMs
        } else if (busy < 0.05 && nowMs - lastDrop > CALM_MS && nowMs - lastRaise > RAISE_EVERY_MS) {
            bitRate = minOf(max, bitRate / 4 * 5)
            lastRaise = nowMs
        }
        if (limit > 0) bitRate = minOf(bitRate, maxOf(limit, min))
        return bitRate != old
    }

    companion object {
        private const val MIN_BIT_RATE = 800_000
        private const val WINDOW_MS = 500L
        private const val CALM_MS = 3_000L
        private const val RAISE_EVERY_MS = 1_000L
    }
}
