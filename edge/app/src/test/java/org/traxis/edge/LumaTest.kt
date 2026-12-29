package org.traxis.edge

import java.nio.ByteBuffer
import org.junit.Assert.assertEquals
import org.junit.Test

class LumaTest {
    @Test fun respectsCropStridesUnsignedBytesAndBufferPosition() {
        val plane = ByteBuffer.wrap(byteArrayOf(9, 0, 0, -1, 0, 9, 0, 0, 1))
        plane.position(1)
        assertEquals(128, sampledLuma(plane, 5, 2, 1, 0, 1, 2))
        assertEquals(1, plane.position())
    }

    @Test fun samplesOddDimensions() {
        val plane = ByteBuffer.wrap(ByteArray(33 * 35) { 87 })
        assertEquals(87, sampledLuma(plane, 33, 1, 0, 0, 33, 35))
    }
}
