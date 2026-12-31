package com.ccnc.mirror

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.util.AttributeSet
import android.view.View
import android.view.animation.LinearInterpolator
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min

/** The three arcs of the icon and the square "screen": they show what is happening right now. */
class ArcStageView @JvmOverloads constructor(context: Context, attrs: AttributeSet? = null) : View(context, attrs) {

    enum class Mode { IDLE, SEARCH, FOUND, LIVE, ERROR }

    var mode = Mode.IDLE
        set(value) {
            if (field == value) return
            field = value
            syncAnimation()
            invalidate()
        }

    private val teal = context.getColor(R.color.teal)
    private val stage = context.getColor(R.color.stage)
    private val arcPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.BUTT
    }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private var phase = 0f

    // If animations are turned off in Android, the animator ends at once and the arcs simply stay lit.
    private val animator = ValueAnimator.ofFloat(0f, 1f).apply {
        duration = PERIOD_MS
        repeatCount = ValueAnimator.INFINITE
        interpolator = LinearInterpolator()
        addUpdateListener {
            phase = it.animatedValue as Float
            invalidate()
        }
    }

    private fun syncAnimation() {
        val run = mode == Mode.SEARCH && isAttachedToWindow && isShown && ValueAnimator.areAnimatorsEnabled()
        if (run && !animator.isStarted) animator.start()
        if (!run && animator.isStarted) animator.cancel()
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        syncAnimation()
    }

    override fun onDetachedFromWindow() {
        animator.cancel()
        super.onDetachedFromWindow()
    }

    override fun onVisibilityAggregated(isVisible: Boolean) {
        super.onVisibilityAggregated(isVisible)
        syncAnimation()
    }

    override fun onDraw(canvas: Canvas) {
        val live = mode == Mode.LIVE
        canvas.drawColor(if (live) teal else stage)

        // Same coordinates as in the icon: radii 10 / 19.5 / 29, stroke 5, square at a distance of 27.
        val s = min(height / 63.3f, width / 65f)
        canvas.save()
        canvas.translate(width * 0.385f, height * 0.526f)
        canvas.scale(s, s)

        val outer = when (mode) {
            Mode.IDLE, Mode.ERROR -> DIM
            Mode.LIVE -> DEEP
            else -> LIGHT
        }
        val inner = when (mode) {
            Mode.ERROR -> GREY
            Mode.LIVE -> DEEP
            else -> teal
        }
        arcPaint.strokeWidth = 5f
        for (i in RADII.indices) {
            val r = RADII[i]
            arcPaint.color = if (i == 0) inner else outer
            arcPaint.alpha = if (animator.isStarted) {
                (255 * (0.675 + 0.325 * cos(2 * PI * (phase - i * 0.125)))).toInt()
            } else {
                255
            }
            canvas.drawArc(-r, -r, r, r, 40f, 280f, false, arcPaint)
        }

        canvas.translate(27f, 0f)
        when (mode) {
            Mode.FOUND, Mode.LIVE -> { // the square has become a phone
                fill.color = if (live) DEEP else teal
                canvas.drawRoundRect(-3.45f, -6.9f, 3.45f, 6.9f, 1.2f, 1.2f, fill)
                fill.color = if (live) teal else DEEP
                canvas.drawRoundRect(-0.95f, 5.2f, 0.95f, 5.7f, 0.25f, 0.25f, fill)
            }
            Mode.ERROR -> { // the square has dropped out
                fill.color = GREY
                canvas.translate(0f, 12f)
                canvas.rotate(18f)
                canvas.drawRect(-3f, -3f, 3f, 3f, fill)
            }
            else -> {
                fill.color = teal
                canvas.drawRect(-3f, -3f, 3f, 3f, fill)
            }
        }
        canvas.restore()
    }

    companion object {
        private const val PERIOD_MS = 2400L
        private val RADII = floatArrayOf(10f, 19.5f, 29f)
        private const val LIGHT = 0xFFE9ECF1.toInt()
        private const val DIM = 0xFF343A46.toInt()
        private const val GREY = 0xFF596070.toInt()
        private const val DEEP = 0xFF13332F.toInt()

        /** Picture height: a bit under half the screen, but leaving room for the text and the button. */
        fun heightFor(screenHeight: Int, density: Float): Int =
            min(max((screenHeight * 0.45f).toInt(), (160 * density).toInt()), (400 * density).toInt())
    }
}
