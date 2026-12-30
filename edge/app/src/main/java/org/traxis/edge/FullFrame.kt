package org.traxis.edge

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.roundToInt
import org.traxis.edge.VehicleDecoder.Box

/** Synchronous view of the borrowed CameraX crop. Coordinates start at its upright top left. */
internal class UprightFrame(
    private val y: Plane, private val u: Plane, private val v: Plane,
    private val left: Int, private val top: Int, private val w: Int, private val h: Int,
    private val rotation: Int
) {
    init {
        require(w in 1..16384 && h in 1..16384 && left >= 0 && top >= 0)
        require(rotation == 0 || rotation == 90 || rotation == 180 || rotation == 270)
    }
    val width = if (rotation % 180 == 0) w else h
    val height = if (rotation % 180 == 0) h else w

    fun pixel(x: Int, row: Int): Int {
        val i = left + when (rotation) {
            0 -> x
            90 -> row
            180 -> w-1-x
            else -> w-1-row
        }
        val j = top + when (rotation) {
            0 -> row
            90 -> h-1-x
            180 -> h-1-row
            else -> x
        }
        val luma = 298*(y[i,j]-16)
        val blue = u[i/2,j/2]-128
        val red = v[i/2,j/2]-128
        return (channel(luma+409*red) shl 16) or
            (channel(luma-100*blue-208*red) shl 8) or channel(luma+516*blue)
    }

    private fun channel(n: Int) = ((n+128) shr 8).coerceIn(0,255)
}

internal class Letterbox(val width: Int, val height: Int) {
    private val longest = maxOf(width,height)
    val scaledW = (416.0*width/longest).roundToInt().coerceAtLeast(1)
    val scaledH = (416.0*height/longest).roundToInt().coerceAtLeast(1)
    val left = (416-scaledW)/2
    val top = (416-scaledH)/2

    fun upright(box: Box): Box? {
        fun x(n: Float) = (n-left).coerceIn(0f,scaledW.toFloat())*width/scaledW
        fun y(n: Float) = (n-top).coerceIn(0f,scaledH.toFloat())*height/scaledH
        val mapped = box.copy(left=x(box.left),top=y(box.top),right=x(box.right),bottom=y(box.bottom))
        return mapped.takeIf { it.left < it.right && it.top < it.bottom }
    }
}

/** Half-pixel bilinear resize with 8-bit fractional weights, black padding before normalization. */
internal class FullFrameInput {
    private val area = 416*416
    val data = ByteBuffer.allocateDirect(area*12).order(ByteOrder.nativeOrder()).asFloatBuffer()
    private val mean = floatArrayOf(103.53f,116.28f,123.675f)
    private val std = floatArrayOf(57.375f,57.12f,58.395f)
    private val xs = IntArray(416)

    private fun position(i: Int, src: Int, dst: Int) =
        ((2*i+1)*src*128/dst-128).coerceIn(0,(src-1)*256)

    fun pack(src: UprightFrame): Letterbox {
        val fit = Letterbox(src.width,src.height)
        data.clear()
        for (x in 0 until fit.scaledW) xs[x] = position(x,src.width,fit.scaledW)
        for (row in 0 until 416) {
            val j = row-fit.top
            val py = position(j,src.height,fit.scaledH)
            val y = py shr 8
            val nextY = minOf(y+1,src.height-1)
            val dy = py and 255
            for (col in 0 until 416) {
                val i = col-fit.left
                val index = row*416+col
                if (j !in 0 until fit.scaledH || i !in 0 until fit.scaledW) {
                    for (c in 0..2) data.put(index+c*area,-mean[c]/std[c])
                    continue
                }
                val x = xs[i] shr 8
                val dx = xs[i] and 255
                val nextX = minOf(x+1,src.width-1)
                val a = src.pixel(x,y)
                val b = if (dx == 0) a else src.pixel(nextX,y)
                val d = if (dy == 0) a else src.pixel(x,nextY)
                val e = if (dy == 0) b else if (dx == 0) d else src.pixel(nextX,nextY)
                for (c in 0..2) {
                    val shift = 16-8*c
                    val upper = ((a shr shift) and 255)*(256-dx) + ((b shr shift) and 255)*dx
                    val lower = ((d shr shift) and 255)*(256-dx) + ((e shr shift) and 255)*dx
                    val value = (upper*(256-dy)+lower*dy+32768) shr 16
                    data.put(index+c*area,(value-mean[c])/std[c])
                }
            }
        }
        return fit
    }
}
