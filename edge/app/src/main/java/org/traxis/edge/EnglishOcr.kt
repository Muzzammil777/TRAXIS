package org.traxis.edge

import java.io.Closeable
import java.io.DataInputStream
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import kotlin.math.ceil
import kotlin.math.exp
import kotlin.math.round
import org.traxis.edge.VehicleDecoder.Box

/** OpenCV Zoo English CRNN, isolated from the CCT plate review rules. */
internal class EnglishOcr(private val source: () -> InputStream) : Closeable {
    data class Read(val text: String, val score: Double)
    private var graph: LocalGraph? = null
    private val pixels = ByteBuffer.allocateDirect(3200*4).order(ByteOrder.nativeOrder()).asFloatBuffer()

    fun start() {
        check(graph == null)
        graph = LocalGraph.open(source(),
            "94117b4c2652337b3f1aef81b2ec15a74e97973b1c58f743e86380b95b95ffa2",
            LocalGraph.Port("input",1,1,32,100), LocalGraph.Port("output",24,1,37), 16378030)
    }

    fun read(box: Box, data: FloatBuffer, mean: FloatArray, std: FloatArray): Read? {
        val left = box.left.toInt().coerceIn(0,416)
        val top = box.top.toInt().coerceIn(0,416)
        val width = ceil(box.right).toInt().coerceIn(0,416) - left
        val height = ceil(box.bottom).toInt().coerceIn(0,416) - top
        if (width < 32 || height < 8 || width < height) return null
        return recognize(width,height) { x,y ->
            val i = (top+y)*416 + left+x
            fun channel(c: Int) = round(data.get(i+c*416*416)*std[c]+mean[c]).coerceIn(0f,255f)
            round(.299f*channel(0) + .587f*channel(1) + .114f*channel(2))
        }
    }

    private inline fun recognize(w: Int, h: Int, gray: (Int,Int) -> Float): Read? {
        pixels.clear()
        for (row in 0 until 32) {
            val y = ((row+.5f)*h/32-.5f).coerceIn(0f,h-1f)
            val y0 = y.toInt()
            val y1 = minOf(y0+1,h-1)
            val dy = y-y0
            for (col in 0 until 100) {
                val x = ((col+.5f)*w/100-.5f).coerceIn(0f,w-1f)
                val x0 = x.toInt()
                val x1 = minOf(x0+1,w-1)
                val dx = x-x0
                val a = gray(x0,y0)*(1-dx) + gray(x1,y0)*dx
                val b = gray(x0,y1)*(1-dx) + gray(x1,y1)*dx
                pixels.put((a*(1-dy)+b*dy)/127.5f-1f)
            }
        }
        pixels.flip()
        return decode(checkNotNull(graph).run(pixels))
    }

    fun checkFixture(stream: InputStream): String {
        val raw = ByteArray(200*64)
        DataInputStream(stream).use {
            it.readFully(raw)
            require(it.read() == -1)
        }
        val start = System.nanoTime()
        val result = checkNotNull(recognize(200,64) { x,y -> (raw[y*200+x].toInt() and 255).toFloat() })
        val ms = (System.nanoTime()-start)/1_000_000
        check(result.text == "TEST42")
        return "OCR passed • separate synthetic crop • ${result.text} • ${(result.score*100).toInt()}% • $ms ms"
    }

    override fun close() {
        graph?.close()
        graph = null
    }

    companion object {
        private const val ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"

        fun decode(logits: FloatArray): Read? {
            require(logits.size == 24*37 && logits.all { it.isFinite() })
            val text = StringBuilder()
            var total = 0.0
            var previous = 0
            for (t in 0 until 24) {
                val offset = t*37
                val winner = (0..36).maxBy { logits[offset+it] }
                if (winner != 0 && winner != previous) {
                    val peak = logits[offset+winner].toDouble()
                    total += 1.0 / (0..36).sumOf { exp(logits[offset+it]-peak) }
                    text.append(ALPHABET[winner-1].uppercaseChar())
                }
                previous = winner
            }
            return if (text.isEmpty()) null else Read(text.toString(),total/text.length)
        }
    }
}
