package org.traxis.edge

import java.io.File
import java.nio.ByteBuffer
import org.junit.Assert.*
import org.junit.Test

class EnglishOcrTest {
    private fun asset(name: String) = File("src/main/assets/$name.bin")
    private fun reader() = EnglishOcr { asset("crnn-en").inputStream() }

    @Test fun launcherChecksBothFixtures() {
        val ocr = reader()
        NanoDet(PlateDetector { asset("plate-0106").inputStream() },ocr) {
            asset("nanodet").inputStream()
        }.use {
            it.start()
            println(it.checkPlateFixture(asset("front-yuv").inputStream()))
            val message = ocr.checkFixture(asset("test42-gray").inputStream())
            println(message)
            assertTrue(message.contains("TEST42"))
        }
    }

    @Test fun offsetYuvCropMatchesReferenceAndSmallBoxesSkip() {
        val bytes = ByteArray(640*480)
        asset("test42-gray").readBytes().forEachIndexed { i,b ->
            bytes[(137+i/200)*640+431+i%200] = (16+((b.toInt() and 255)*219+127)/255).toByte()
        }
        val y = Plane(ByteBuffer.wrap(bytes),640,1)
        val uv = Plane(ByteBuffer.wrap(ByteArray(320*240) { -128 }),320,1)
        val frame = UprightFrame(y,uv,uv,0,0,640,480,0)
        reader().use {
            it.start()
            val box = VehicleDecoder.Box(431f,137f,631f,201f,2,.9f)
            val result = checkNotNull(it.read(box,frame))
            println(result)
            assertEquals("TEST42",result.text)
            assertEquals(.9698148,result.score,.0001)
            assertNull(it.read(box.copy(bottom=144f),frame))
        }
    }

    @Test fun ctcRepeatsBlanksAndInvalidScores() {
        val logits = FloatArray(24*37)
        assertNull(EnglishOcr.decode(logits))
        for (t in listOf(0,1,3)) logits[37*t+11] = 1000f
        assertEquals("AA",EnglishOcr.decode(logits)?.text)
        logits[2] = Float.NaN
        assertThrows(IllegalArgumentException::class.java) { EnglishOcr.decode(logits) }
    }
}
