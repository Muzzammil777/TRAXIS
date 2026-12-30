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
    private val rgb = FullFrameInput()
    var peakVehicle = 0f
        private set
    private var peakClass = 0
    var wider = false
        private set
    private val input = LocalGraph.Port("input.1", 1, 3, 416, 416)
    private val labels = mapOf(2 to "car", 3 to "motorcycle", 5 to "bus", 7 to "truck")
    private val heads = listOf(Triple(8, "792", "795"), Triple(16, "814", "817"), Triple(32, "836", "839"))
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

    fun checkPortrait(source: InputStream): String {
        val area = 640*480
        val bytes = ByteArray(area*3/2)
        source.use { stream ->
            DataInputStream(java.util.zip.GZIPInputStream(stream)).use {
                it.readFully(bytes)
                require(it.read() == -1)
            }
        }
        fun plane(offset: Int, stride: Int) = Plane(java.nio.ByteBuffer.wrap(bytes,offset,bytes.size-offset),stride,1)
        val box = analyze(plane(0,640),plane(area,320),plane(area+area/4,320),0,0,640,480,90).first()
        check(box.category == 7 && kotlin.math.abs(box.confidence-.523366f)<.01f)
        check(kotlin.math.abs(box.left-94.66f)<1 && kotlin.math.abs(box.top-26.83f)<1 &&
            kotlin.math.abs(box.right-382.01f)<1 && kotlin.math.abs(box.bottom-266.14f)<1)
        return "Full frame passed • synthetic 90° • truck ${(100*box.confidence).toInt()}%"
    }

    fun sample(frame: ImageProxy): String {
        val start = System.nanoTime()
        require(frame.format == ImageFormat.YUV_420_888)
        val crop = frame.cropRect
        val (y, u, v) = frame.planes.map { Plane(it.buffer, it.rowStride, it.pixelStride) }
        val boxes = analyze(y, u, v, crop.left, crop.top, crop.width(), crop.height(), frame.imageInfo.rotationDegrees)
        val ms = (System.nanoTime() - start) / 1_000_000
        val upright = if (frame.imageInfo.rotationDegrees % 180 == 0) "${crop.width()}×${crop.height()}"
            else "${crop.height()}×${crop.width()}"
        val peak = java.lang.String.format(java.util.Locale.ROOT,"%.1f",peakVehicle*100)
        val best = boxes.firstOrNull()?.let {
            "${labels.getValue(it.category)} ${(it.confidence*100).toInt()}% • xyxy " +
                "${it.left.toInt()},${it.top.toInt()},${it.right.toInt()},${it.bottom.toInt()}"
        } ?: "No detection • peak ${labels[peakClass] ?: ""} $peak% • gate >35%"
        val detail = when {
            plates == null -> ""
            boxes.isEmpty() -> "\nPlate check skipped"
            else -> lastPlate?.let {
                "\nPlate ${if (wider) "wide" else "tight"} ${(100*it.confidence).toInt()}% • xyxy " +
                    "${it.left.toInt()},${it.top.toInt()},${it.right.toInt()},${it.bottom.toInt()}"
            } ?: "\nNo plate candidate • top vehicle only"
        }
        val text = when {
            ocr == null || lastPlate == null -> ""
            else -> reading?.let { "\nBest-effort OCR • ${it.text} • score ${(it.score*100).toInt()}%" }
                ?: "\nOCR skipped or blank • need 32×8 px or larger"
        }
        return "NanoDet • upright $upright • $ms ms • ${boxes.size} vehicles\n$best$detail$text"
    }

    fun analyze(y: Plane, u: Plane, v: Plane, left: Int, top: Int, w: Int, h: Int, rotation: Int): List<Box> {
        reading = null
        lastPlate = null
        peakVehicle = 0f
        peakClass = 0
        wider = false
        val frame = UprightFrame(y,u,v,left,top,w,h,rotation)
        val fit = rgb.pack(frame)
        val data = rgb.data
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
                            // Diagnostic includes vehicle scores even if a non-vehicle wins.
                            if (p > peakVehicle && (c == 2 || c == 3 || c == 5 || c == 7)) {
                                peakVehicle = p
                                peakClass = c
                            }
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
                        fit.upright(Box(maxOf(0f,x-distance(0)), maxOf(0f,row-distance(1)),
                            minOf(416f,x+distance(2)), minOf(416f,row+distance(3)), category, score))?.let { candidates.add(it) }
                    }
                }
            }
        }
        val kept = mutableListOf<Box>()
        for (box in candidates.sortedByDescending { it.confidence }) {
            if (kept.none { it.overlaps(box, .6f) }) kept.add(box)
            if (kept.size == 100) break
        }
        if (plates != null && kept.isNotEmpty()) {
            val topVehicle = kept.first()
            val tight = plates.detect(topVehicle,frame)
            if (tight != null) {
                lastPlate = tight.takeIf { belongsToFirst(it,kept) }
            } else if (kept.size == 1 && topVehicle.right-topVehicle.left >= 32 &&
                topVehicle.bottom-topVehicle.top >= 32) {
                // One bounded retry with context, never search outside the top vehicle for OCR.
                val full = Box(0f,0f,frame.width.toFloat(),frame.height.toFloat(),0,0f)
                lastPlate = plates.detect(full,frame)?.takeIf { belongsToFirst(it,kept) }
                wider = lastPlate != null
            }
        }
        reading = lastPlate?.let { ocr?.read(it, frame) }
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

/** Reject partial containment and any competing vehicle touching the candidate interior. */
internal fun belongsToFirst(plate: Box, vehicles: List<Box>): Boolean {
    val first = vehicles.firstOrNull() ?: return false
    if (plate.left < first.left || plate.top < first.top ||
        plate.right > first.right || plate.bottom > first.bottom) return false
    return vehicles.drop(1).none {
        it.left < plate.right && plate.left < it.right && it.top < plate.bottom && plate.top < it.bottom
    }
}
