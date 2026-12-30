package org.traxis.edge

import java.io.File
import java.nio.FloatBuffer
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

    @Test fun offsetRgbCropMatchesReferenceAndSmallBoxesSkip() {
        val data = FloatBuffer.allocate(416*416*3)
        val mean = floatArrayOf(103.53f,116.28f,123.675f)
        val std = floatArrayOf(57.375f,57.12f,58.395f)
        asset("test42-gray").readBytes().forEachIndexed { i,b ->
            for (c in 0..2) data.put(c*416*416+(137+i/200)*416+51+i%200,
                ((b.toInt() and 255)-mean[c])/std[c])
        }
        reader().use {
            it.start()
            val box = VehicleDecoder.Box(51f,137f,251f,201f,2,.9f)
            val result = checkNotNull(it.read(box,data,mean,std))
            println(result)
            assertEquals("TEST42",result.text)
            assertEquals(.96164674,result.score,.0001)
            assertNull(it.read(box.copy(bottom=144f),data,mean,std))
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
