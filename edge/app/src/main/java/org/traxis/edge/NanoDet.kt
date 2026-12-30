package org.traxis.edge

import ai.onnxruntime.*
import android.graphics.ImageFormat
import androidx.camera.core.ImageProxy
import java.io.Closeable
import java.io.DataInputStream
import java.io.InputStream
import java.security.MessageDigest
import kotlin.math.exp
import org.traxis.edge.VehicleDecoder.Box

/** OpenCV Zoo November 2022 export. One session per opt-in camera run, analyzer thread only. */
internal class NanoDet(private val plates: PlateDetector? = null, private val ocr: EnglishOcr? = null, private val source: () -> InputStream) : Closeable {
    private var reading: EnglishOcr.Read? = null
    var lastPlate: Box? = null
        private set
    private var active: OrtSession? = null
    private val rgb = RgbInput(416, 416)
    private val input = LocalGraph.Port("input.1", 1, 3, 416, 416)
    private val labels = mapOf(2 to "car", 3 to "motorcycle", 5 to "bus", 7 to "truck")
    private val heads = listOf(Triple(8, "792", "795"), Triple(16, "814", "817"), Triple(32, "836", "839"))
    private val mean = floatArrayOf(103.53f, 116.28f, 123.675f)
    private val std = floatArrayOf(57.375f, 57.12f, 58.395f)

    fun start() {
        check(active == null)
        val bytes = ByteArray(3800954)
        DataInputStream(source()).use {
            it.readFully(bytes)
            require(it.read() == -1)
        }
        val sha = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        require(sha == "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186")
        val session = OrtSession.SessionOptions().use {
            it.setIntraOpNumThreads(2)
            it.setInterOpNumThreads(1)
            it.setSessionLogLevel(OrtLoggingLevel.ORT_LOGGING_LEVEL_ERROR)
            OrtEnvironment.getEnvironment().createSession(bytes, it)
        }
        try {
            input.checkPort(session.inputInfo)
            val outputs = session.outputInfo
            require(outputs.size == 6)
            for ((stride, scores, boxes) in heads) {
                val n = 416L / stride
                for ((name, channels) in listOf(scores to 80L, boxes to 32L)) {
                    LocalGraph.Port(name, 1, n*n, channels).checkPort(mapOf(name to outputs.getValue(name)))
                }
            }
            require(ocr == null || plates != null)
            plates?.start()
            ocr?.start()
            active = session
        } finally {
            if (active == null) session.close()
        }
    }

    /** Synthetic YUV silhouette through the same packer, trained model and decoder as live frames. */
    fun checkFixture(source: InputStream): String {
        val bytes = ByteArray(416*416)
        source.use { stream ->
            DataInputStream(java.util.zip.GZIPInputStream(stream)).use {
                it.readFully(bytes)
                require(it.read() == -1)
            }
        }
        val y = Plane(java.nio.ByteBuffer.wrap(bytes), 416, 1)
        val uv = Plane(java.nio.ByteBuffer.wrap(ByteArray(208*208) { -128 }), 208, 1)
        val start = System.nanoTime()
        val box = analyze(y, uv, uv, 0, 0, 416, 416, 0).single()
        val ms = (System.nanoTime() - start) / 1_000_000
        check(box.category == 7 && kotlin.math.abs(box.confidence - .4992333f) < .005f)
        check(kotlin.math.abs(box.left - 151.493f) < 1 && kotlin.math.abs(box.top - 182.977f) < 1 &&
            kotlin.math.abs(box.right - 264.772f) < 1 && kotlin.math.abs(box.bottom - 237.343f) < 1)
        return "NanoDet passed • synthetic image • camera off\ntruck ${box.confidence} • $ms ms"
    }

    fun checkPlateFixture(source: InputStream): String {
        val area = 416*416
        val data = ByteArray(area*3/2)
        source.use { stream ->
            DataInputStream(java.util.zip.GZIPInputStream(stream)).use {
                it.readFully(data)
                require(it.read() == -1)
            }
        }
        fun plane(offset: Int, stride: Int) = Plane(java.nio.ByteBuffer.wrap(data, offset, data.size-offset), stride, 1)
        val start = System.nanoTime()
        val vehicle = analyze(plane(0,416), plane(area,208), plane(area+area/4,208), 0,0,416,416,0).first()
        val plate = checkNotNull(lastPlate)
        val ms = (System.nanoTime()-start)/1_000_000
        check(vehicle.category == 7 && kotlin.math.abs(vehicle.confidence-.463902f)<.005f)
        check(kotlin.math.abs(plate.confidence-.736070f)<.01f)
        check(kotlin.math.abs(plate.left-198.87f)<1 && kotlin.math.abs(plate.right-221.65f)<1 &&
            kotlin.math.abs(plate.top-247.76f)<1 && kotlin.math.abs(plate.bottom-254.82f)<1)
        return "Vehicle + plate passed • synthetic • camera off\ntruck ${vehicle.confidence} • plate ${plate.confidence} • $ms ms"
    }

    fun sample(frame: ImageProxy): String {
        val start = System.nanoTime()
        require(frame.format == ImageFormat.YUV_420_888)
        val crop = frame.cropRect
        val (y, u, v) = frame.planes.map { Plane(it.buffer, it.rowStride, it.pixelStride) }
        val boxes = analyze(y, u, v, crop.left, crop.top, crop.width(), crop.height(), frame.imageInfo.rotationDegrees)
        val ms = (System.nanoTime() - start) / 1_000_000
        val best = boxes.firstOrNull()?.let {
            "${labels.getValue(it.category)} ${(it.confidence*100).toInt()}% • xyxy " +
                "${it.left.toInt()},${it.top.toInt()},${it.right.toInt()},${it.bottom.toInt()}"
        } ?: "No vehicle above 35%"
        val detail = when {
            plates == null -> ""
            boxes.isEmpty() -> "\nPlate check skipped"
            else -> lastPlate?.let {
                "\nPlate candidate ${(100*it.confidence).toInt()}% • xyxy " +
                    "${it.left.toInt()},${it.top.toInt()},${it.right.toInt()},${it.bottom.toInt()}"
            } ?: "\nNo plate candidate • top vehicle only"
        }
        val text = when {
            ocr == null || lastPlate == null -> ""
            else -> reading?.let { "\nBest-effort OCR • ${it.text} • score ${(it.score*100).toInt()}%" }
                ?: "\nOCR skipped or blank • need 32×8 px or larger"
        }
        return "NanoDet • centre 416×416 • $ms ms • ${boxes.size} vehicles\n$best$detail$text"
    }

    fun analyze(y: Plane, u: Plane, v: Plane, left: Int, top: Int, w: Int, h: Int, rotation: Int): List<Box> {
        reading = null
        lastPlate = null
        require(w >= 416 && h >= 416)
        val data = rgb.pack(y, u, v, left + (w-416)/2, top + (h-416)/2, 416, 416, rotation)
        val area = 416*416
        for (c in 0..2) for (i in c*area until (c+1)*area) {
            data.put(i, (data.get(i)*255f - mean[c]) / std[c])
        }
        val candidates = mutableListOf<Box>()
        input.tensor(data).use { tensor ->
            checkNotNull(active).run(mapOf("input.1" to tensor)).use { result ->
                fun read(name: String) = (result.get(name).get() as OnnxTensor).floatBuffer
                for ((stride, scores, boxes) in heads) {
                    val probs = read(scores)
                    val logits = read(boxes)
                    val n = 416 / stride
                    for (i in 0 until n*n) {
                        var category = 0
                        var score = 0f
                        for (c in 0..79) {
                            val p = probs.get()
                            require(p in 0f..1f)
                            if (p > score) {
                                score = p
                                category = c
                            }
                        }
                        if (score <= .35f || category !in labels) continue
                        fun distance(side: Int): Float {
                            val offset = 32*i + 8*side
                            val max = (0..7).maxOf { logits.get(offset+it) }
                            var sum = 0.0
                            var weighted = 0.0
                            for (bin in 0..7) {
                                val weight = exp((logits.get(offset+bin)-max).toDouble())
                                sum += weight
                                weighted += bin * weight
                            }
                            require(sum.isFinite())
                            return (stride * weighted / sum).toFloat()
                        }
                        val x = (i%n)*stride + (stride-1)*.5f
                        val row = (i/n)*stride + (stride-1)*.5f
                        candidates.add(Box(maxOf(0f,x-distance(0)), maxOf(0f,row-distance(1)),
                            minOf(416f,x+distance(2)), minOf(416f,row+distance(3)), category, score))
                    }
                }
            }
        }
        val kept = mutableListOf<Box>()
        for (box in candidates.sortedByDescending { it.confidence }) {
            if (kept.none { it.overlaps(box, .6f) }) kept.add(box)
            if (kept.size == 100) break
        }
        if (kept.isNotEmpty()) lastPlate = plates?.detect(kept.first(), data, mean, std)
        reading = lastPlate?.let { ocr?.read(it, data, mean, std) }
        return kept
    }

    override fun close() {
        reading = null
        ocr?.close()
        plates?.close()
        active?.close()
        active = null
    }
}
