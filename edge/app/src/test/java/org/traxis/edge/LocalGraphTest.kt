package org.traxis.edge

import java.nio.FloatBuffer
import java.util.Base64
import org.junit.Assert.*
import org.junit.Test

class LocalGraphTest {
    // Test-only ONNX IR 8, opset 13. ReduceMean(pixels, axes=[1], keepdims=1).
    private val graph = Base64.getDecoder().decode(
        "CAg6cwo4CgZwaXhlbHMSBG1lYW4iClJlZHVjZU1lYW4qCwoEYXhlc0ABoAEHKg8KCGtlZXBkaW1zGAGgAQIS" +
        "BXByb2JlWhgKBnBpeGVscxIOCgwIARIICgIIAQoCCARiFgoEbWVhbhIOCgwIARIICgIIAQoCCAFCBAoAEA0="
    )
    private val digest = "0b35c1ff811064e5cc304c0107ee230e357bcd301f9ae5f7ae9937ac0198fbaa"
    private val input = LocalGraph.Port("pixels", 1, 4)
    private val output = LocalGraph.Port("mean", 1, 1)

    @Test fun runsSyntheticGraphAndRejectsWrongBufferSize() {
        LocalGraph.open(graph.inputStream(), digest, input, output).use { model ->
            val values = FloatBuffer.wrap(floatArrayOf(0f, 1f, 2f, 3f))
            assertEquals(1.5f, model.run(values).single(), 0f)
            assertThrows(IllegalArgumentException::class.java) { model.run(FloatBuffer.allocate(3)) }
        }
    }

    @Test fun rejectsCorruptOrIncompatibleAssets() {
        val changed = graph.copyOf().also { it[0] = 0 }
        assertThrows(IllegalArgumentException::class.java) {
            LocalGraph.open(changed.inputStream(), digest, input, output)
        }
        assertThrows(IllegalArgumentException::class.java) {
            LocalGraph.open(graph.inputStream(), digest, input, LocalGraph.Port("mean", 1, 2))
        }
    }
}
