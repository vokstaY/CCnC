package com.ccnc.mirror

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextUtils
import android.text.style.AbsoluteSizeSpan
import android.text.style.ForegroundColorSpan
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.widget.Button
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.Switch
import android.widget.TextView
import com.ccnc.mirror.ArcStageView.Mode

class MainActivity : Activity() {

    private lateinit var stage: ArcStageView
    private lateinit var title: TextView
    private lateinit var details: TextView
    private lateinit var help: TextView
    private lateinit var settings: View
    private lateinit var toggle: Button
    private lateinit var deny: Button
    private lateinit var audio: Switch
    private lateinit var quality: RadioGroup

    private var helpOpen = false

    private val prefs by lazy { getSharedPreferences("settings", MODE_PRIVATE) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        stage = findViewById(R.id.stage)
        title = findViewById(R.id.title)
        details = findViewById(R.id.details)
        help = findViewById(R.id.help)
        settings = findViewById(R.id.settings)
        toggle = findViewById(R.id.toggle)
        deny = findViewById(R.id.deny)
        audio = findViewById(R.id.audio)
        quality = findViewById(R.id.quality)
        setUpEdgeToEdge()

        audio.isChecked = prefs.getBoolean("audio", true)
        quality.check(if (prefs.getInt("maxSide", 1920) >= 1920) R.id.q1080 else R.id.q720)
        showResolutions()
        // Large font or a narrow screen: the label goes above the switch instead of being squeezed
        if (resources.configuration.run { fontScale > 1.15f || screenWidthDp < 360 }) {
            val row = findViewById<LinearLayout>(R.id.quality_row)
            row.orientation = LinearLayout.VERTICAL
            row.gravity = Gravity.START
            findViewById<View>(R.id.quality_label).layoutParams =
                LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
        }
        audio.setOnCheckedChangeListener { _, checked -> prefs.edit().putBoolean("audio", checked).apply() }
        quality.setOnCheckedChangeListener { _, id ->
            prefs.edit().putInt("maxSide", if (id == R.id.q1080) 1920 else 1280).apply()
            showResolutions()
        }

        help.setOnClickListener {
            if (helpOpen) StreamService.forgetPeers(this) else helpOpen = true
            render(StreamService.state)
        }
        toggle.setOnClickListener {
            when {
                StreamService.state is StreamService.State.Confirm -> StreamService.onAnswer?.invoke(true)
                isRunning() -> StreamService.stop(this)
                else -> requestPermissionsThenStart()
            }
        }
        deny.setOnClickListener { StreamService.onAnswer?.invoke(false) }
    }

    /** The picture extends under the status bar; text and buttons stay clear of the system bars. */
    @Suppress("DEPRECATION")
    private fun setUpEdgeToEdge() {
        val metrics = resources.displayMetrics
        stage.layoutParams = stage.layoutParams.apply {
            height = ArcStageView.heightFor(metrics.heightPixels, metrics.density)
        }
        if (Build.VERSION.SDK_INT >= 30) {
            window.setDecorFitsSystemWindows(false)
        } else {
            window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LAYOUT_STABLE or
                View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
        }
        val content = findViewById<View>(R.id.content)
        val pad = content.paddingLeft
        findViewById<View>(R.id.root).setOnApplyWindowInsetsListener { _, insets ->
            if (Build.VERSION.SDK_INT >= 30) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                content.setPadding(pad + bars.left, pad, pad + bars.right, pad + bars.bottom)
            } else {
                content.setPadding(
                    pad + insets.systemWindowInsetLeft, pad,
                    pad + insets.systemWindowInsetRight, pad + insets.systemWindowInsetBottom
                )
            }
            insets
        }
    }

    /** Status bar icons: light on the dark picture, dark on the teal one. */
    @Suppress("DEPRECATION")
    private fun setBarIcons(darkStatusIcons: Boolean) {
        val night = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK ==
            Configuration.UI_MODE_NIGHT_YES
        if (Build.VERSION.SDK_INT >= 30) {
            val status = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
            val nav = WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            window.insetsController?.setSystemBarsAppearance(
                (if (darkStatusIcons) status else 0) or (if (night) 0 else nav), status or nav
            )
        } else {
            val status = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
            val nav = View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
            val decor = window.decorView
            decor.systemUiVisibility = (decor.systemUiVisibility and (status or nav).inv()) or
                (if (darkStatusIcons) status else 0) or (if (night) 0 else nav)
        }
    }

    private fun showResolutions() {
        showResolution(R.id.q1080, R.string.quality_sharp, "1080p")
        showResolution(R.id.q720, R.string.quality_smooth, "720p")
    }

    /** "Sharper 1080p": the resolution goes next to the label, smaller and grey. */
    private fun showResolution(id: Int, name: Int, resolution: String) {
        val b = findViewById<RadioButton>(id)
        val grey = getColor(if (b.isChecked) R.color.muted_on_ink else R.color.muted_small)
        val small = (12 * resources.displayMetrics.density * resources.configuration.fontScale).toInt()
        val text = SpannableStringBuilder(getString(name)).append("\u00A0")
        val from = text.length
        text.append(resolution)
        text.setSpan(AbsoluteSizeSpan(small), from, text.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        text.setSpan(ForegroundColorSpan(grey), from, text.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        b.text = text
    }

    /** A styled string from resources; ^1 is replaced with arg as plain text. */
    private fun rich(id: Int, arg: String): CharSequence = TextUtils.expandTemplate(getText(id), arg)

    override fun onResume() {
        super.onResume()
        StreamService.listener = { render(it) }
        render(StreamService.state)
    }

    override fun onPause() {
        super.onPause()
        StreamService.listener = null
    }

    private fun isRunning(): Boolean = when (StreamService.state) {
        is StreamService.State.Waiting,
        is StreamService.State.Confirm,
        is StreamService.State.Streaming -> true
        else -> false
    }

    private fun render(state: StreamService.State) {
        if (state !is StreamService.State.Waiting) helpOpen = false
        settings.visibility = if (isRunning()) View.GONE else View.VISIBLE
        // The link opens help, and while help is open it offers to forget the allowed computers.
        val linkUseful = !helpOpen || StreamService.allowedPeers(this).isNotEmpty()
        help.visibility = if (state is StreamService.State.Waiting && linkUseful) View.VISIBLE else View.GONE
        help.setText(if (helpOpen) R.string.forget_link else R.string.help_link)
        deny.visibility = if (state is StreamService.State.Confirm) View.VISIBLE else View.GONE
        setBarIcons(darkStatusIcons = state is StreamService.State.Streaming)

        when (state) {
            StreamService.State.Idle -> {
                stage.mode = Mode.IDLE
                title.setText(R.string.idle_title)
                details.setText(R.string.idle_text)
                setMainButton(R.string.start, R.drawable.btn_primary, R.color.on_teal)
            }
            is StreamService.State.Waiting -> {
                stage.mode = Mode.SEARCH
                title.setText(R.string.waiting_title)
                details.text = if (helpOpen) {
                    rich(R.string.help_text, state.ips.joinToString(", ").ifEmpty { getString(R.string.no_network) })
                } else {
                    rich(R.string.waiting_text, NetUtil.deviceName(this))
                }
                setMainButton(R.string.cancel, R.drawable.btn_secondary, R.color.ink)
            }
            is StreamService.State.Confirm -> {
                stage.mode = Mode.FOUND
                title.setText(R.string.confirm_title)
                details.text = rich(R.string.confirm_text, state.peer)
                setMainButton(R.string.allow, R.drawable.btn_primary, R.color.on_teal)
            }
            is StreamService.State.Streaming -> {
                stage.mode = Mode.LIVE
                title.setText(R.string.live_title)
                details.text = listOfNotNull(
                    getString(R.string.live_text),
                    // Since Android 15 the system itself stops the cast when the phone is locked.
                    if (Build.VERSION.SDK_INT >= 35) getString(R.string.live_lock) else null,
                    if (audio.isChecked) getString(R.string.live_audio) else null,
                ).joinToString("\n\n")
                setMainButton(R.string.finish, R.drawable.btn_strong, R.color.bg)
            }
            StreamService.State.Locked -> {
                stage.mode = Mode.IDLE
                title.setText(R.string.locked_title)
                details.setText(R.string.locked_text)
                setMainButton(R.string.start, R.drawable.btn_primary, R.color.on_teal)
            }
            is StreamService.State.Error -> {
                stage.mode = Mode.ERROR
                title.setText(R.string.error_title)
                details.setText(state.messageId)
                setMainButton(R.string.retry, R.drawable.btn_primary, R.color.on_teal)
            }
        }
    }

    private fun setMainButton(text: Int, background: Int, color: Int) {
        toggle.setText(text)
        toggle.setBackgroundResource(background)
        toggle.setTextColor(getColor(color))
    }

    private fun requestPermissionsThenStart() {
        val needed = mutableListOf<String>()
        if (audio.isChecked && checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            needed += Manifest.permission.RECORD_AUDIO
        }
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            needed += Manifest.permission.POST_NOTIFICATIONS
        }
        if (needed.isEmpty()) askScreenCapture() else requestPermissions(needed.toTypedArray(), REQ_PERMISSIONS)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        // Even if audio was not allowed, we still cast the screen.
        if (requestCode == REQ_PERMISSIONS) askScreenCapture()
    }

    private fun askScreenCapture() {
        val mpm = getSystemService(MediaProjectionManager::class.java)
        startActivityForResult(mpm.createScreenCaptureIntent(), REQ_CAPTURE)
    }

    @Deprecated("Activity API")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQ_CAPTURE) return
        if (resultCode != RESULT_OK || data == null) {
            details.setText(R.string.no_permission)
            return
        }
        val maxSide = if (quality.checkedRadioButtonId == R.id.q1080) 1920 else 1280
        StreamService.start(this, resultCode, data, audio.isChecked, maxSide)
    }

    companion object {
        private const val REQ_PERMISSIONS = 1
        private const val REQ_CAPTURE = 2
    }
}
