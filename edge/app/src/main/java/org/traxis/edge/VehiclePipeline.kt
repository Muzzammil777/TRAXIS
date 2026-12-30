package org.traxis.edge

import android.graphics.ImageFormat
import androidx.camera.core.ImageProxy
import java.io.Closeable
import java.io.InputStream
import java.nio.ByteBuffer

/** Synchronous on one worker. Boxes remain in the rotated input crop's coordinates. */
internal class VehiclePipeline private constructor(
    private val graph: LocalGraph,
    private val side: Int,
    private val anchors: Int
) : Closeable {
    private val input = RgbInput(side, side)

    fun analyze(frame: ImageProxy): List<VehicleDecoder.Box> {
        require(frame.format == ImageFormat.YUV_420_888)
        val crop = frame.cropRect
        val (y, u, v) = frame.planes.map { Plane(it.buffer, it.rowStride, it.pixelStride) }
        return analyze(y, u, v, crop.left, crop.top, crop.width(), crop.height(),
            frame.imageInfo.rotationDegrees)
    }

    fun analyze(y: Plane, u: Plane, v: Plane, left: Int, top: Int, width: Int, height: Int,
                rotation: Int): List<VehicleDecoder.Box> {
        require(width >= side && height >= side && left >= 0 && top >= 0)
        val x = left + (width - side) / 2
        val row = top + (height - side) / 2
        val tensor = input.pack(y, u, v, x, row, side, side, rotation)
        return VehicleDecoder.decode(graph.run(tensor), anchors)
    }

    override fun close() = graph.close()

    companion object {
        // Only this reviewed, weight-free fixture is provisioned. Never load a model from an intent.
        const val ASSET = "brightness-probe.bin"
        private const val SHA = "e5d20ad8c2738a683848364905da8bde1d53d3b777f706a8e9c1e2f7f075079c"

        fun openDiagnostic(source: InputStream): VehiclePipeline {
            val graph = LocalGraph.open(source, SHA,
                LocalGraph.Port("rgb", 1, 3, 32, 32), LocalGraph.Port("probe", 1, 84, 1))
            return VehiclePipeline(graph, 32, 1)
        }
    }
}

/** A diagnostic emits only status text. Synthetic boxes cannot become sightings. */
internal class CameraProbe(private val source: () -> InputStream) : Closeable {
    private var pipeline: VehiclePipeline? = null

    fun start() {
        check(pipeline == null)
        val candidate = VehiclePipeline.openDiagnostic(source())
        try {
            val uv = Plane(ByteBuffer.wrap(ByteArray(16 * 16) { -128 }), 16, 1)
            fun fixture(level: Int): List<VehicleDecoder.Box> {
                val y = Plane(ByteBuffer.wrap(ByteArray(32 * 32) { level.toByte() }), 32, 1)
                return candidate.analyze(y, uv, uv, 0, 0, 32, 32, 0)
            }
            check(fixture(16).isEmpty())
            check(fixture(235).single() == VehicleDecoder.Box(8f, 8f, 24f, 24f, 2, 1f))
            pipeline = candidate
        } finally {
            if (pipeline == null) candidate.close()
        }
    }

    fun sample(frame: ImageProxy): String {
        val start = System.nanoTime()
        val boxes = checkNotNull(pipeline).analyze(frame)
        val elapsed = (System.nanoTime() - start) / 1_000_000
        val signal = boxes.firstOrNull()?.let { "${(it.confidence * 100).toInt()}%" } ?: "≤10%"
        return "ONNX diagnostic • Centre brightness $signal • $elapsed ms"
    }

    override fun close() {
        val current = pipeline
        pipeline = null
        current?.close()
    }
}
