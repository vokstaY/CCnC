package com.ccnc.mirror

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.CheckBox
import android.widget.RadioGroup
import android.widget.TextView

class MainActivity : Activity() {

    private lateinit var status: TextView
    private lateinit var details: TextView
    private lateinit var toggle: Button
    private lateinit var audio: CheckBox
    private lateinit var quality: RadioGroup

    private var question: AlertDialog? = null

    private val prefs by lazy { getSharedPreferences("settings", MODE_PRIVATE) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        status = findViewById(R.id.status)
        details = findViewById(R.id.details)
        toggle = findViewById(R.id.toggle)
        audio = findViewById(R.id.audio)
        quality = findViewById(R.id.quality)

        audio.isChecked = prefs.getBoolean("audio", true)
        quality.check(if (prefs.getInt("maxSide", 1920) >= 1920) R.id.q1080 else R.id.q720)
        audio.setOnCheckedChangeListener { _, checked -> prefs.edit().putBoolean("audio", checked).apply() }
        quality.setOnCheckedChangeListener { _, id ->
            prefs.edit().putInt("maxSide", if (id == R.id.q1080) 1920 else 1280).apply()
        }

        toggle.setOnClickListener {
            if (isRunning()) StreamService.stop(this) else requestPermissionsThenStart()
        }
    }

    override fun onResume() {
        super.onResume()
        StreamService.listener = { render(it) }
        render(StreamService.state)
    }

    override fun onPause() {
        super.onPause()
        StreamService.listener = null
        question?.dismiss()
        question = null
    }

    private fun isRunning(): Boolean = when (StreamService.state) {
        is StreamService.State.Waiting, is StreamService.State.Confirm, is StreamService.State.Streaming -> true
        else -> false
    }

    private fun render(state: StreamService.State) {
        question?.dismiss()
        question = null
        val running = isRunning()
        toggle.text = if (running) "Остановить" else "Начать трансляцию"
        toggle.setBackgroundResource(if (running) R.drawable.btn_stop else R.drawable.btn_start)
        audio.isEnabled = !running
        for (i in 0 until quality.childCount) quality.getChildAt(i).isEnabled = !running

        when (state) {
            StreamService.State.Idle -> {
                status.text = "Трансляция выключена"
                details.text = "Нажмите «Начать», затем выберите телефон в программе на ПК."
            }
            is StreamService.State.Waiting -> {
                status.text = "Ждём подключения ПК"
                val ips = state.ips.joinToString(", ").ifEmpty { "нет сети" }
                details.text = "Откройте CCnC на ПК — телефон появится в списке.\nIP телефона: $ips"
            }
            is StreamService.State.Confirm -> {
                status.text = "Разрешить этому ПК?"
                details.text = "«${state.peer}» хочет показать экран телефона."
                question = AlertDialog.Builder(this)
                    .setTitle("Разрешить этому ПК?")
                    .setMessage("«${state.peer}» увидит экран телефона. В следующий раз CCnC не спросит об этом ПК.")
                    .setPositiveButton("Разрешить") { _, _ -> StreamService.onAnswer?.invoke(true) }
                    .setNegativeButton("Не разрешать") { _, _ -> StreamService.onAnswer?.invoke(false) }
                    .setCancelable(false)
                    .show()
            }
            is StreamService.State.Streaming -> {
                status.text = "Идёт трансляция"
                details.text = "Подключён: ${state.peer}"
            }
            is StreamService.State.Error -> {
                status.text = "Ошибка"
                details.text = state.message
            }
        }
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
        // Даже если звук не разрешили — экран всё равно транслируем.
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
            details.text = "Без разрешения на запись экрана трансляция невозможна."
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
