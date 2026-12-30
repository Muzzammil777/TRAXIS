package org.traxis.edge

import java.io.File
import java.nio.ByteBuffer
import java.util.zip.GZIPInputStream
import org.junit.Assert.*
import org.junit.Test

class NanoDetTest {
    private val model = File("src/main/assets/nanodet.bin")
    private val image = File("src/main/assets/vehicle-y.bin")

    @Test fun launcherCheckMatchesPythonCpu() {
        NanoDet { model.inputStream() }.use {
            it.start()
            val message = it.checkFixture(image.inputStream())
            println(message)
            assertTrue(message.contains("truck"))
        }
    }

    @Test fun cameraCropAndRotationMatchReferenceAndBlankIsEmpty() {
        val upright = GZIPInputStream(image.inputStream()).use { it.readBytes() }
        val raw = ByteArray(640*480) { 16 }
        val y = Plane(ByteBuffer.wrap(raw), 640, 1)
        val uv = Plane(ByteBuffer.wrap(ByteArray(320*240) { -128 }), 320, 1)
        NanoDet { model.inputStream() }.use { detector ->
            detector.start()
            fun sample() = detector.analyze(y, uv, uv, 112, 32, 416, 416, 90)
            assertTrue(sample().isEmpty())
            for (i in upright.indices) raw[(32+415-i%416)*640+112+i/416] = upright[i]
            val box = sample().single()
            println(box)
            assertEquals(7, box.category)
            assertEquals(.4992333f, box.confidence, .0001f)
            assertArrayEquals(floatArrayOf(151.493f,182.977f,264.772f,237.343f),
                floatArrayOf(box.left,box.top,box.right,box.bottom), .01f)
        }
    }

    @Test fun wrongHashRejected() {
        val bytes = model.readBytes().also { it[0] = (it[0].toInt() xor 1).toByte() }
        assertThrows(IllegalArgumentException::class.java) {
            NanoDet { bytes.inputStream() }.use { it.start() }
        }
    }
}
