package org.traxis.edge

import android.app.Activity
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.util.concurrent.Executors
import org.traxis.edge.PairingSettings.Action

class PairingActivity : Activity() {
    private companion object {
        // Serialize even across rotation or a quick close and reopen.
        val serial = Executors.newSingleThreadExecutor()
    }

    private lateinit var status: TextView
    private val actions = mutableMapOf<Button, (PairingSettings.State) -> Boolean>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val pad = (20 * resources.displayMetrics.density).toInt()
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
        }
        setContentView(ScrollView(this).apply { fitsSystemWindows = true; addView(panel) })
        panel.addView(TextView(this).apply {
            textSize = 22f
            text = "Offline pairing • test camera 1"
        })
        panel.addView(TextView(this).apply {
            text = "Simulated service on this phone. Only fictional TEST42 images are used. No camera access or network delivery."
        })
        status = TextView(this).apply {
            setPadding(0, pad, 0, pad)
            textSize = 18f
            accessibilityLiveRegion = android.view.View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        panel.addView(status)
        fun button(label: String, enable: (PairingSettings.State) -> Boolean, task: OfflineLab.() -> PairingSettings.State) {
            val button = Button(this).apply {
                text = label
                isAllCaps = false
                setOnClickListener { submit(task) }
            }
            actions[button] = enable
            panel.addView(button)
        }
        button("Pair test camera", { !it.paired }) { pair() }
        button("Check connection", { it.paired }) { settings.run(Action.CHECK) }
        button("Queue TEST42", { it.paired && it.pending == 0 }) { settings.run(Action.QUEUE) }
        button("Simulate failed delivery", { it.paired && it.pending > 0 }) { simulateOutage() }
        button("Deliver locally", { it.paired && it.pending > 0 }) { settings.run(Action.SEND) }
        button("Simulate revocation", { it.paired }) { revoke() }
        button("Unpair • keep queue", { it.paired }) { settings.forget() }
        panel.addView(Button(this).apply { text = "Back"; setOnClickListener { finish() } })
        submit { settings.state() }
    }

    private fun submit(task: OfflineLab.() -> PairingSettings.State) {
        actions.keys.forEach { it.isEnabled = false }
        status.text = "Checking local storage…"
        val app = applicationContext
        serial.execute {
            val state = try {
                val prefs = app.getSharedPreferences("offline-test-issuer", MODE_PRIVATE)
                val vault = DeviceVault.forCamera(app, OfflineLab.endpoint.scope)
                OfflineLab(vault, { prefs.getString("digest", null) },
                    { check(prefs.edit().putString("digest", it).commit()) },
                    { app.assets.open(it).use { stream -> stream.readBytes() } }).task()
            } catch (_: Exception) { null }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                if (state == null) {
                    status.text = "Local test unavailable. Reopen settings to check storage."
                } else {
                    status.text = "Simulation • ${state.message}\nEncrypted items waiting: ${state.pending}"
                    actions.forEach { (button, enable) -> button.isEnabled = enable(state) }
                }
            }
        }
    }
}
