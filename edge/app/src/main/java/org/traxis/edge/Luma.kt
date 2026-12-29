package org.traxis.edge

import java.nio.ByteBuffer

/** Sample at most 32 by 32 points without copying or retaining the Y plane. */
internal fun sampledLuma(
    plane: ByteBuffer, rowStride: Int, pixelStride: Int,
    left: Int, top: Int, width: Int, height: Int
): Int {
    require(width > 0 && height > 0 && left >= 0 && top >= 0)
    require(rowStride > 0 && pixelStride > 0)
    val dx = (width + 31) / 32
    val dy = (height + 31) / 32
    var sum = 0
    var samples = 0
    for (y in top until top + height step dy) {
        val offset = plane.position() + y * rowStride
        for (x in left until left + width step dx) {
            sum += plane.get(offset + x * pixelStride).toInt() and 255
            samples++
        }
    }
    return sum / samples
}
