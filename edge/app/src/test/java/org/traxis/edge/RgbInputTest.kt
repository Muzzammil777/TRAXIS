package org.traxis.edge

import java.nio.ByteBuffer
import java.util.Base64
import org.junit.Assert.*
import org.junit.Test

class RgbInputTest {
    private val neutral = Plane(ByteBuffer.wrap(byteArrayOf(-128, 0, -128)), 4, 2)

    @Test fun rotatedCropsRespectPaddingAndPosition() {
        val bytes = ByteBuffer.wrap(byteArrayOf(9, 0, 16, -21, 0, 0, 16, 16))
        bytes.position(1)
        val y = Plane(bytes, 4, 1)
        val input = RgbInput(2, 2)
        for ((angle, white) in listOf(0 to 1, 90 to 3, 180 to 2, 270 to 0)) {
            val rgb = input.pack(y, neutral, neutral, 1, 0, 2, 2, angle)
            for (i in 0 until 12) assertEquals(if (i % 4 == white) 1f else 0f, rgb[i], 0f)
        }
        assertEquals(1, bytes.position())
        assertThrows(IllegalArgumentException::class.java) {
            input.pack(y, neutral, neutral, 0, 0, 1, 2, 90)
        }
    }

    @Test fun syntheticRedThroughOnnx() {
        // IR 8 opset 13 ReduceMean over the spatial dimensions of a [1,3,2,2] tensor.
        val bytes = Base64.getDecoder().decode(
            "CAg6eAo4CgNyZ2ISBW1lYW5zIgpSZWR1Y2VNZWFuKg0KBGF4ZXNAAkADoAEHKg8KCGtlZXBkaW1zGACgAQIS" +
            "BHRlc3RaHQoDcmdiEhYKFAgBEhAKAggBCgIIAwoCCAIKAggCYhcKBW1lYW5zEg4KDAgBEggKAggBCgIIA0IECgAQDQ=="
        )
        val digest = "a6c3b7904717da2bf83bfbd56b8c8628e63fbbd79fb410a7e4d85e564ba43d61"
        val y = Plane(ByteBuffer.wrap(ByteArray(4) { 82 }), 2, 1)
        val u = Plane(ByteBuffer.wrap(byteArrayOf(90)), 2, 2)
        val v = Plane(ByteBuffer.wrap(byteArrayOf(-16)), 2, 2)
        val rgb = RgbInput(2, 2).pack(y, u, v, 0, 0, 2, 2, 0)
        LocalGraph.open(bytes.inputStream(), digest, LocalGraph.Port("rgb", 1, 3, 2, 2),
            LocalGraph.Port("means", 1, 3)).use {
            it.requireInputShape(1, 3, 2, 2)
            assertThrows(IllegalArgumentException::class.java) { it.requireInputShape(1, 2, 2, 3) }
            assertArrayEquals(floatArrayOf(1f, 0f, 0f), it.run(rgb), 1f / 255f)
        }
    }
}
