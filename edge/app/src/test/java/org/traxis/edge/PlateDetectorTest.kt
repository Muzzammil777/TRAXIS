package org.traxis.edge

import java.io.File
import java.nio.ByteBuffer
import org.junit.Assert.*
import org.junit.Test

class PlateDetectorTest {
    private fun asset(name: String) = File("src/main/assets/$name.bin")
    private fun detector() = NanoDet(PlateDetector { asset("plate-0106").inputStream() }) {
        asset("nanodet").inputStream()
    }

    @Test fun launcherRunsBothGraphsAndClearsStalePlate() {
        detector().use {
            it.start()
            println(it.checkPlateFixture(asset("front-yuv").inputStream()))
            val p = checkNotNull(it.lastPlate)
            assertEquals(.7360701f, p.confidence, .0001f)
            assertArrayEquals(floatArrayOf(198.8698f,247.755f,221.6521f,254.8192f),
                floatArrayOf(p.left,p.top,p.right,p.bottom),.01f)
            val y = Plane(ByteBuffer.wrap(ByteArray(416*416) { 16 }),416,1)
            val uv = Plane(ByteBuffer.wrap(ByteArray(208*208) { -128 }),208,1)
            assertTrue(it.analyze(y,uv,uv,0,0,416,416,0).isEmpty())
            assertNull(it.lastPlate)
        }
    }

    @Test fun rotatedCameraFrameKeepsPlateInUprightCoordinates() {
        val raw = java.util.zip.GZIPInputStream(asset("front-yuv").inputStream()).use { it.readBytes() }
        fun rotated(offset: Int, scale: Int): Plane {
            val stride = 640/scale
            val side = 416/scale
            val bytes = ByteArray(stride*(480/scale))
            for (i in 0 until side*side) {
                bytes[(32/scale+side-1-i%side)*stride+112/scale+i/side] = raw[offset+i]
            }
            return Plane(ByteBuffer.wrap(bytes),stride,1)
        }
        detector().use {
            it.start()
            val area = 416*416
            it.analyze(rotated(0,1),rotated(area,2),rotated(area+area/4,2),112,32,416,416,90)
            val p = checkNotNull(it.lastPlate)
            assertEquals(.7360701f,p.confidence,.0001f)
            assertArrayEquals(floatArrayOf(198.8698f,247.755f,221.6521f,254.8192f),
                floatArrayOf(p.left,p.top,p.right,p.bottom),.01f)
        }
    }

    @Test fun vehicleWithoutPlateIsRejected() {
        detector().use {
            it.start()
            it.checkFixture(asset("vehicle-y").inputStream())
            assertNull(it.lastPlate)
        }
    }

    @Test fun modifiedModelFailsClosed() {
        val changed = asset("plate-0106").readBytes().also { it[0] = 0 }
        assertThrows(IllegalArgumentException::class.java) {
            PlateDetector { changed.inputStream() }.use { it.start() }
        }
    }
}
