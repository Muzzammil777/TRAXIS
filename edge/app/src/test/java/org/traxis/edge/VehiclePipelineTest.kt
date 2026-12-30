package org.traxis.edge

import java.io.File
import java.nio.ByteBuffer
import org.junit.Assert.*
import org.junit.Test

class VehiclePipelineTest {
    private val asset = File("src/main/assets", VehiclePipeline.ASSET)

    @Test fun launcherProbePassesAndReopensAfterClose() {
        val probe = CameraProbe { asset.inputStream() }
        repeat(2) { probe.use { it.start() } }
    }

    @Test fun digestMismatchFailsBeforeInference() {
        val changed = asset.readBytes().also { it[0] = 0 }
        val probe = CameraProbe { changed.inputStream() }
        assertThrows(IllegalArgumentException::class.java) { probe.use { it.start() } }
    }

    @Test fun croppedYuvThroughGraphAndDecoder() {
        // Cropped 36x34 region begins at (2,2), so the centre patch starts at (4,3).
        val bytes = ByteArray(48 * 40) { 16 }
        for (row in 3 until 35) for (x in 4 until 36) bytes[row * 48 + x] = 235.toByte()
        val y = Plane(ByteBuffer.wrap(bytes), 48, 1)
        val uv = Plane(ByteBuffer.wrap(ByteArray(48 * 20) { -128 }), 48, 2)
        VehiclePipeline.openDiagnostic(asset.inputStream()).use { pipeline ->
            for (angle in listOf(0, 90, 180, 270)) {
                val box = pipeline.analyze(y, uv, uv, 2, 2, 36, 34, angle).single()
                assertEquals(VehicleDecoder.Box(8f, 8f, 24f, 24f, 2, 1f), box)
            }
            bytes.fill(126)
            val grey = pipeline.analyze(y, uv, uv, 2, 2, 36, 34, 90).single()
            assertEquals(128f / 255f, grey.confidence, .0001f)
            bytes.fill(16)
            assertTrue(pipeline.analyze(y, uv, uv, 2, 2, 36, 34, 0).isEmpty())
            assertThrows(IllegalArgumentException::class.java) {
                pipeline.analyze(y, uv, uv, 0, 0, 31, 32, 0)
            }
        }
    }
}
