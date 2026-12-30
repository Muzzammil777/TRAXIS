package org.traxis.edge

import ai.onnxruntime.*
import java.io.Closeable
import java.io.DataInputStream
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.security.MessageDigest
import kotlin.math.ceil
import kotlin.math.exp
import org.traxis.edge.VehicleDecoder.Box

/** Intel barrier-0106 SSD. Top plate only, in upright 416 crop coordinates. */
internal class PlateDetector(private val source: () -> InputStream) : Closeable {
    private val input = LocalGraph.Port("Placeholder", 1, 300, 300, 3)
    private val bgr = ByteBuffer.allocateDirect(300*300*3*4).order(ByteOrder.nativeOrder()).asFloatBuffer()
    private var active: OrtSession? = null

    fun start() {
        check(active == null)
        val bytes = ByteArray(2667865)
        DataInputStream(source()).use {
            it.readFully(bytes)
            require(it.read() == -1)
        }
        val sha = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        require(sha == "5eb4f86d7eb2bb6c5c351987f7b5ecc5f399aefcf21706b064812fbe3099a8b3")
        val session = OrtSession.SessionOptions().use {
            it.setIntraOpNumThreads(2)
            it.setInterOpNumThreads(1)
            OrtEnvironment.getEnvironment().createSession(bytes, it)
        }
        try {
            input.checkPort(session.inputInfo)
            val outputs = session.outputInfo
            require(outputs.size == 3)
            fun verify(name: String, vararg shape: Long) =
                LocalGraph.Port(name, *shape).checkPort(mapOf(name to outputs.getValue(name)))
            verify("Result_843", 1, 4504)
            verify("Result_844", 1, 3378)
            verify("Result_845", 1, 2, 4504)
            active = session
        } finally {
            if (active == null) session.close()
        }
    }

    fun detect(box: Box, rgb: FloatBuffer, mean: FloatArray, std: FloatArray): Box? {
        val left = box.left.toInt().coerceIn(0,416)
        val top = box.top.toInt().coerceIn(0,416)
        val width = ceil(box.right).toInt().coerceIn(0,416) - left
        val height = ceil(box.bottom).toInt().coerceIn(0,416) - top
        if (width < 32 || height < 32) return null
        bgr.clear()
        // Undo NanoDet normalization after vehicle inference, without retaining camera planes.
        for (row in 0 until 300) {
            val y = top + (2*row+1)*height/600
            for (col in 0 until 300) {
                val x = left + (2*col+1)*width/600
                for (c in 2 downTo 0) {
                    val value = rgb.get(c*416*416 + y*416 + x)*std[c] + mean[c]
                    bgr.put(kotlin.math.round(value).coerceIn(0f,255f))
                }
            }
        }
        bgr.flip()
        return input.tensor(bgr).use { tensor ->
            checkNotNull(active).run(mapOf(input.name to tensor)).use { result ->
                fun read(name: String) = (result.get(name).get() as OnnxTensor).floatBuffer
                val scores = read("Result_844")
                var index = -1
                var confidence = .5f
                for (i in 0 until 1126) {
                    val score = scores.get(3*i+2)
                    require(score in 0f..1f)
                    if (score > confidence) {
                        index = i
                        confidence = score
                    }
                }
                if (index < 0) return null
                val priors = read("Result_845")
                val offsets = read("Result_843")
                val start = index*4
                fun edge(axis: Int, sign: Int): Float {
                    val i = start + axis
                    val size = priors.get(i+2) - priors.get(i)
                    val center = priors.get(i) + size*(.5f + offsets.get(i)*priors.get(i+4504))
                    val half = size*exp(offsets.get(i+2)*priors.get(i+4506))*.5f
                    require(center.isFinite() && half.isFinite())
                    return (center + sign*half).coerceIn(0f,1f)
                }
                val plate = Box(left + width*edge(0,-1), top + height*edge(1,-1),
                    left + width*edge(0,1), top + height*edge(1,1), 2, confidence)
                plate.takeIf { it.left < it.right && it.top < it.bottom }
            }
        }
    }

    override fun close() {
        active?.close()
        active = null
    }
}
