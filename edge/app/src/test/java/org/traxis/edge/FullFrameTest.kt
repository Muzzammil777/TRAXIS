package org.traxis.edge

import java.io.File
import java.nio.ByteBuffer
import org.junit.Assert.*
import org.junit.Test
import org.traxis.edge.VehicleDecoder.Box

class FullFrameTest {
    private fun asset(name: String) = File("src/main/assets/$name.bin").inputStream()

    @Test fun rotatedPortraitFromLauncherMatchesBothReferences() {
        NanoDet(PlateDetector { asset("plate-0106") }) { asset("nanodet") }.use {
            it.start()
            println(it.checkPortrait(asset("portrait-yuv")))
            val p = checkNotNull(it.lastPlate)
            assertFalse(it.wider)
            assertEquals(.6681475f,p.confidence,.0001f)
            assertArrayEquals(floatArrayOf(223.856f,207.826f,259.510f,217.812f),
                floatArrayOf(p.left,p.top,p.right,p.bottom),.02f)
        }
    }

    @Test fun widerRetryAndSubthresholdNegativeClearPriorState() {
        NanoDet(PlateDetector { asset("plate-0106") }) { asset("nanodet") }.use { model ->
            model.start()
            fun sample(name: String): List<Box> {
                val bytes = java.util.zip.GZIPInputStream(
                    File("src/test/resources/$name-yuv.bin").inputStream()
                ).use { it.readBytes() }
                fun plane(offset: Int, stride: Int) =
                    Plane(ByteBuffer.wrap(bytes,offset,bytes.size-offset),stride,1)
                return model.analyze(plane(0,480),plane(307200,240),plane(384000,240),0,0,480,640,0)
            }
            assertEquals(.651147f,sample("wide").first().confidence,.0001f)
            assertTrue(model.wider)
            val plate = checkNotNull(model.lastPlate)
            assertEquals(.675189f,plate.confidence,.0001f)
            assertArrayEquals(floatArrayOf(230.056f,357.727f,255.828f,367.969f),
                floatArrayOf(plate.left,plate.top,plate.right,plate.bottom),.02f)
            assertTrue(sample("low").isEmpty())
            assertTrue(model.peakVehicle in .327f.. .35f)
            assertNull(model.lastPlate)
            assertFalse(model.wider)
            val y = Plane(ByteBuffer.wrap(ByteArray(640*480) { 16 }),640,1)
            val uv = Plane(ByteBuffer.wrap(ByteArray(320*240) { -128 }),320,1)
            assertTrue(model.analyze(y,uv,uv,0,0,640,480,270).isEmpty())
            assertNull(model.lastPlate)
        }
    }

    @Test fun axisSwapsAndClipsPadding() {
        for ((w,h) in listOf(480 to 640,640 to 480,319 to 241)) {
            val fit = Letterbox(w,h)
            val all = Box(0f,0f,416f,416f,2,.9f)
            assertEquals(all.copy(right=w.toFloat(),bottom=h.toFloat()),fit.upright(all))
            if (fit.left > 0) assertNull(fit.upright(all.copy(right=fit.left.toFloat())))
            if (fit.top > 0) assertNull(fit.upright(all.copy(bottom=fit.top.toFloat())))
        }
    }

    @Test fun preservesAllCornersForEveryRotationWithOffsetAndRowPadding() {
        val pixels = ByteArray(12*8)
        val uv = Plane(ByteBuffer.wrap(ByteArray(6*4) { -128 }),6,1)
        listOf(26,56,106,206).forEachIndexed { i,value ->
            pixels[listOf(14,19,55,50)[i]]=value.toByte()
        }
        val y = Plane(ByteBuffer.wrap(pixels),12,1)
        for (turn in 0..3) {
            val f = UprightFrame(y,uv,uv,2,1,6,4,90*turn)
            val corners = listOf(f.pixel(0,0),f.pixel(f.width-1,0),
                f.pixel(f.width-1,f.height-1),f.pixel(0,f.height-1))
            assertEquals(List(4) { listOf(12,47,105,221)[(it+4-turn)%4] },corners.map { it and 255 })
        }
    }

    @Test fun ambiguousOrOutsidePlateRejected() {
        val p = Box(20f,20f,70f,40f,2,.8f)
        val car = Box(0f,0f,100f,90f,2,.7f)
        assertTrue(belongsToFirst(p,listOf(car)))
        assertFalse(belongsToFirst(p,listOf(car,car.copy(left=65f))))
        assertFalse(belongsToFirst(p,listOf(car.copy(right=60f))))
    }
}
