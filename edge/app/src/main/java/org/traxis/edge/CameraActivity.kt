package org.traxis.edge

import android.Manifest.permission.CAMERA
import android.content.Intent
import android.content.pm.PackageManager.PERMISSION_GRANTED
import android.net.Uri
import androidx.activity.result.contract.ActivityResultContracts.StartActivityForResult
import android.os.Bundle
import android.widget.Button
import android.widget.CheckBox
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
    private lateinit var controls: android.widget.ScrollView
    private lateinit var viewfinder: PreviewView
    private lateinit var status: TextView
    private lateinit var action: Button
    private lateinit var selfTest: Button
    private lateinit var verifyFile: Button
    private val approval by lazy { runCatching { ModelApproval.bundled() }.getOrNull() }
    private val picker = registerForActivityResult(StartActivityForResult()) { result ->
        val uri = result.data?.data
        if (result.resultCode == RESULT_OK && uri?.scheme == "content") {
            verifyDocument(uri)
        } else {
            status.text = "No file checked • Offline self-test available"
        }
    }
    private lateinit var diagnostic: CheckBox
    private lateinit var ocr: CheckBox
    private lateinit var plates: CheckBox
    private lateinit var vehicles: CheckBox
    private var detector: NanoDet? = null
    private var activeProbe: CameraProbe? = null
    private val worker = Executors.newSingleThreadExecutor()
    private var provider: ProcessCameraProvider? = null
    private var analysis: ImageAnalysis? = null
    @Volatile private var generation = 0
    private var running = false
    private val permission = registerForActivityResult(RequestPermission()) {
        if (it) startCamera() else stopCamera("Camera denied. Allow camera access in Settings to retry.")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        viewfinder = PreviewView(this).apply { scaleType = PreviewView.ScaleType.FIT_CENTER }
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
        diagnostic = CheckBox(this).apply {
            text = "Test ONNX on camera brightness (no vehicle detection)"
        }
        vehicles = CheckBox(this).apply {
            text = "Detect vehicles locally • NanoDet • full frame"
            setOnCheckedChangeListener { _, checked ->
                if (checked) diagnostic.isChecked = false else plates.isChecked = false
                selfTest.text = if (checked) "Test NanoDet offline" else "Run offline ONNX self-test"
            }
        }
        plates = CheckBox(this).apply {
            text = "Find plate • Intel frontal Chinese plate model"
            setOnCheckedChangeListener { _, checked ->
                if (checked) vehicles.isChecked = true else ocr.isChecked = false
                if (vehicles.isChecked) selfTest.text = if (checked) "Test vehicle + plate" else "Test NanoDet offline"
            }
        }
        ocr = CheckBox(this).apply {
            text = "Best-effort OCR • Indian accuracy unverified"
            setOnCheckedChangeListener { _, checked ->
                if (checked) plates.isChecked = true
                if (plates.isChecked) selfTest.text = if (checked) "Test models + OCR" else "Test vehicle + plate"
            }
        }
        diagnostic.setOnCheckedChangeListener { _, checked -> if (checked) vehicles.isChecked = false }
        selfTest = Button(this).apply {
            text = "Run offline ONNX self-test"
            setOnClickListener { if (vehicles.isChecked) startDetector(false) else checkRuntime(live = false) }
        }
        verifyFile = Button(this).apply {
            text = when (approval?.name) {
                "synthetic-check" -> "Check synthetic file"
                "yolo11n" -> "Check local YOLO11n export"
                else -> "File verification unavailable"
            }
            isEnabled = approval != null
            setOnClickListener {
                try {
                    picker.launch(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        putExtra(Intent.EXTRA_LOCAL_ONLY, true)
                        type = "*/*"
                    })
                } catch (_: android.content.ActivityNotFoundException) {
                    status.text = "No document picker • Offline self-test available"
                }
            }
        }
        val options = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(vehicles)
            addView(plates)
            addView(ocr)
            addView(diagnostic)
            addView(LinearLayout(this@CameraActivity).apply {
                orientation = LinearLayout.HORIZONTAL
                addView(selfTest, LinearLayout.LayoutParams(0, -2, 1f))
                addView(verifyFile, LinearLayout.LayoutParams(0, -2, 1f))
            })
            addView(Button(this@CameraActivity).apply {
                text = "Offline pairing settings • test only"
                setOnClickListener { startActivity(Intent(this@CameraActivity, PairingActivity::class.java)) }
            })
        }
        controls = android.widget.ScrollView(this).apply { addView(options) }
        viewfinder.visibility = android.view.View.GONE
        setContentView(LinearLayout(this).apply {
            fitsSystemWindows = true
            orientation = LinearLayout.VERTICAL
            addView(status)
            addView(viewfinder, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(controls, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(action)
        })
    }

    private fun verifyDocument(uri: Uri) {
        val contract = approval ?: return
        val session = ++generation
        action.isEnabled = false
        ocr.isEnabled = false
        plates.isEnabled = false
        vehicles.isEnabled = false
        diagnostic.isEnabled = false
        selfTest.isEnabled = false
        verifyFile.isEnabled = false
        status.text = "Checking ${contract.label} ${contract.version} • Camera off"
        worker.execute {
            val message = try {
                contract.verify(checkNotNull(contentResolver.openInputStream(uri)))
                "${contract.label} ${contract.version} • ${contract.license}\nFile and tensors verified • No detector activated"
            } catch (_: Exception) {
                "File check failed • Use the approved file or run the synthetic self-test"
            } catch (_: LinkageError) {
                "ONNX runtime unavailable • Local preview still available"
            }
            runOnUiThread { if (session == generation) stopCamera(message) }
        }
    }

    private fun checkRuntime(live: Boolean) {
        val session = ++generation
        val test = CameraProbe { assets.open(VehiclePipeline.ASSET) }
        activeProbe = test
        action.isEnabled = false
        ocr.isEnabled = false
        plates.isEnabled = false
        vehicles.isEnabled = false
        diagnostic.isEnabled = false
        selfTest.isEnabled = false
        verifyFile.isEnabled = false
        status.text = "Checking synthetic black and white frames locally…"
        worker.execute {
            val passed = try {
                test.start()
                true
            } catch (_: Exception) {
                false
            } catch (_: LinkageError) {
                false
            }
            runOnUiThread {
                if (session != generation) return@runOnUiThread
                when {
                    !passed -> stopCamera("ONNX self-test failed. Camera preview is available without the diagnostic.")
                    live -> bindCamera(session, test)
                    else -> stopCamera("ONNX self-test passed • 2 synthetic frames • Camera off")
                }
            }
        }
    }

    private fun startCamera() {
        if (vehicles.isChecked) startDetector(true)
        else if (diagnostic.isChecked) checkRuntime(live = true)
        else bindCamera(++generation, null)
    }

    private fun startDetector(live: Boolean) {
        val session = ++generation
        val plate = if (plates.isChecked) PlateDetector { assets.open("plate-0106.bin") } else null
        val reader = if (ocr.isChecked) EnglishOcr { assets.open("crnn-en.bin") } else null
        val model = NanoDet(plate, reader) { assets.open("nanodet.bin") }
        detector = model
        running = true
        action.text = if (live) "Stop camera" else "Cancel test"
        ocr.isEnabled = false
        plates.isEnabled = false
        vehicles.isEnabled = false
        diagnostic.isEnabled = false
        selfTest.isEnabled = false
        verifyFile.isEnabled = false
        status.text = "Checking selected offline models…"
        worker.execute {
            var result = ""
            val ready = try {
                model.start()
                if (!live) result = if (plate == null) model.checkFixture(assets.open("vehicle-y.bin"))
                    else model.checkPlateFixture(assets.open("front-yuv.bin"))
                if (!live && plate == null) result += "\n" + model.checkPortrait(assets.open("portrait-yuv.bin"))
                if (!live && reader != null) result += "\n" + reader.checkFixture(assets.open("test42-gray.bin"))
                true
            } catch (_: Exception) {
                false
            } catch (_: LinkageError) {
                false
            }
            runOnUiThread {
                if (session == generation) {
                    when {
                        !ready -> stopCamera("Detector check failed • Preview available separately")
                        live -> bindCamera(session, null, model)
                        else -> stopCamera(result)
                    }
                }
            }
        }
    }

    private fun bindCamera(session: Int, test: CameraProbe?, model: NanoDet? = null) {
        running = true
        action.isEnabled = true
        ocr.isEnabled = false
        plates.isEnabled = false
        vehicles.isEnabled = false
        diagnostic.isEnabled = false
        selfTest.isEnabled = false
        verifyFile.isEnabled = false
        action.text = "Stop camera"
        controls.visibility = android.view.View.GONE
        viewfinder.visibility = android.view.View.VISIBLE
        status.text = "Opening rear camera…"
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            if (session != generation) return@addListener
            try {
                val camera = future.get()
                provider = camera
                val rotation = viewfinder.display?.rotation ?: android.view.Surface.ROTATION_0
                val preview = Preview.Builder().setTargetRotation(rotation).build()
                preview.setSurfaceProvider(viewfinder.surfaceProvider)
                val frames = ImageAnalysis.Builder()
                    .setTargetRotation(rotation)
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
                        val result = model?.sample(frame) ?: test?.sample(frame)
                        val display = if (result == null) info else "$info\n$result"
                        status.post { if (session == generation) status.text = display }
                    }
                }
                frames.setAnalyzer(worker) { frame ->
                    try {
                        if (session == generation) probe.process(frame)
                    } catch (_: Exception) {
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
        viewfinder.visibility = android.view.View.GONE
        controls.visibility = android.view.View.VISIBLE
        analysis?.clearAnalyzer()
        analysis = null
        provider?.unbindAll()
        provider = null
        // Serialize native session teardown behind any frame still being analyzed.
        activeProbe?.let { test -> worker.execute { test.close() } }
        activeProbe = null
        selfTest.isEnabled = true
        verifyFile.isEnabled = approval != null
        detector?.let { model -> worker.execute { model.close() } }
        detector = null
        ocr.isEnabled = true
        plates.isEnabled = true
        vehicles.isEnabled = true
        diagnostic.isEnabled = true
        action.isEnabled = true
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
