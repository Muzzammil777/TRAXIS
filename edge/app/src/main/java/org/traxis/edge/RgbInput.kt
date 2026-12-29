package org.traxis.edge

import android.graphics.ImageFormat
import androidx.camera.core.ImageProxy
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer

/** A borrowed YUV_420_888 plane. Coordinates are relative to the full image. */
internal class Plane(private val bytes: ByteBuffer, private val row: Int, private val pixel: Int) {
    init { require(row > 0 && pixel > 0) }

    operator fun get(x: Int, y: Int): Int =
        bytes.get(bytes.position() + y * row + x * pixel).toInt() and 255
}

/**
 * Single worker, reusable NCHW float input. Exact-size crops only.
 * The caller must confirm the graph expects limited-range BT.601 to RGB / 255.
 */
internal class RgbInput(private val width: Int, private val height: Int) {
    init { require(width > 0 && height > 0 && width.toLong() * height <= 1_398_101) }
    private val area = width * height
    private val buffer = ByteBuffer.allocateDirect(area * 12).order(ByteOrder.nativeOrder()).asFloatBuffer()

    fun run(frame: ImageProxy, graph: LocalGraph): FloatArray {
        graph.requireInputShape(1, 3, height.toLong(), width.toLong())
        require(frame.format == ImageFormat.YUV_420_888)
        val crop = frame.cropRect
        val (y, u, v) = frame.planes.map { Plane(it.buffer, it.rowStride, it.pixelStride) }
        return graph.run(pack(y, u, v, crop.left, crop.top, crop.width(), crop.height(),
            frame.imageInfo.rotationDegrees))
    }

    // Borrowed output, overwritten on the next call. No proxy or source plane escapes.
    fun pack(y: Plane, u: Plane, v: Plane, left: Int, top: Int, w: Int, h: Int, rotation: Int): FloatBuffer {
        require(left >= 0 && top >= 0)
        when (rotation) {
            0, 180 -> require(w == width && h == height)
            90, 270 -> require(h == width && w == height)
            else -> throw IllegalArgumentException("Invalid rotation")
        }
        buffer.clear()
        for (j in 0 until h) for (i in 0 until w) {
            val x = left + i
            val row = top + j
            val luma = 298 * (y[x, row] - 16)
            val blue = u[x / 2, row / 2] - 128
            val red = v[x / 2, row / 2] - 128
            val index = when (rotation) {
                0 -> j * width + i
                90 -> i * width + h - 1 - j
                180 -> area - 1 - (j * width + i)
                else -> (w - 1 - i) * width + j
            }
            buffer.put(index, channel(luma + 409 * red))
            buffer.put(area + index, channel(luma - 100 * blue - 208 * red))
            buffer.put(2 * area + index, channel(luma + 516 * blue))
        }
        return buffer
    }

    private fun channel(value: Int) = ((value + 128) shr 8).coerceIn(0, 255) / 255f
}
