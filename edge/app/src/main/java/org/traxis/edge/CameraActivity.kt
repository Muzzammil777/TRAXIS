package org.traxis.edge

import android.Manifest.permission.CAMERA
import android.content.pm.PackageManager.PERMISSION_GRANTED
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import java.util.concurrent.Executors

// Consume synchronously. The analyzer owns the proxy and closes it on return.
internal fun interface FrameProcessor {
    fun process(frame: ImageProxy)
}

class CameraActivity : ComponentActivity() {
    private lateinit var viewfinder: PreviewView
    private lateinit var status: TextView
    private lateinit var action: Button
    private val worker = Executors.newSingleThreadExecutor()
    private var provider: ProcessCameraProvider? = null
    private var analysis: ImageAnalysis? = null
    private var generation = 0
    private var running = false
    private val permission = registerForActivityResult(RequestPermission()) {
        if (it) startCamera() else stopCamera("Camera denied. Allow camera access in Settings to retry.")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        viewfinder = PreviewView(this)
        status = TextView(this).apply {
            text = "Local preview only • Use an authorized scene"
            setPadding(32, 24, 32, 24)
        }
        action = Button(this).apply {
            text = "Start camera"
            setOnClickListener {
                when {
                    running -> stopCamera()
                    checkSelfPermission(CAMERA) == PERMISSION_GRANTED -> startCamera()
                    else -> permission.launch(CAMERA)
                }
            }
        }
        setContentView(LinearLayout(this).apply {
            fitsSystemWindows = true
            orientation = LinearLayout.VERTICAL
            addView(status)
            addView(viewfinder, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(action)
        })
    }

    private fun startCamera() {
        val session = ++generation
        running = true
        action.text = "Stop camera"
        status.text = "Opening rear camera…"
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            if (session != generation) return@addListener
            try {
                val camera = future.get()
                provider = camera
                val preview = Preview.Builder().build()
                preview.setSurfaceProvider(viewfinder.surfaceProvider)
                val frames = ImageAnalysis.Builder()
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                analysis = frames
                var count = 0L
                var nextUpdate = 0L
                val probe = FrameProcessor { frame ->
                    val y = frame.planes[0]
                    val crop = frame.cropRect
                    val luma = sampledLuma(
                        y.buffer, y.rowStride, y.pixelStride,
                        crop.left, crop.top, crop.width(), crop.height()
                    )
                    count++
                    val time = frame.imageInfo.timestamp
                    if (time >= nextUpdate) {
                        nextUpdate = time + 500_000_000L
                        val info = "Local • ${frame.width}×${frame.height} • ${frame.imageInfo.rotationDegrees}° • $count frames • Y $luma"
                        status.post { if (session == generation) status.text = info }
                    }
                }
                frames.setAnalyzer(worker) { frame ->
                    try {
                        probe.process(frame)
                    } catch (_: RuntimeException) {
                        status.post {
                            if (session == generation) stopCamera("Frame analysis failed. Retry.")
                        }
                    } finally {
                        frame.close()
                    }
                }
                camera.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, preview, frames)
            } catch (_: Exception) {
                stopCamera("Rear camera unavailable. Check access and retry.")
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun stopCamera(message: String = "Stopped • Local only") {
        generation++
        running = false
        analysis?.clearAnalyzer()
        analysis = null
        provider?.unbindAll()
        provider = null
        status.text = message
        action.text = "Start camera"
    }

    override fun onStop() {
        stopCamera()
        super.onStop()
    }

    override fun onDestroy() {
        worker.shutdown()
        super.onDestroy()
    }
}
