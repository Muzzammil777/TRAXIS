package org.traxis.edge

import org.junit.Assert.*
import org.junit.Test

class VehicleDecoderTest {
    @Test fun filtersAfterArgmaxThenSuppressesAcrossClasses() {
        val n = 6
        val raw = FloatArray(84 * n)
        for (i in 0 until n) {
            raw[i] = if (i == 1) 0f else 40f * i
            raw[n + i] = 30f
            raw[2 * n + i] = 20f
            raw[3 * n + i] = 10f
        }
        raw[6 * n] = .8f
        raw[11 * n + 1] = .9f
        raw[6 * n + 2] = .7f
        raw[4 * n + 2] = .85f
        raw[7 * n + 3] = .10f
        raw[9 * n + 4] = .6f
        raw[7 * n + 5] = .11f
        val boxes = VehicleDecoder.decode(raw, n)
        assertEquals(listOf(7, 5, 3), boxes.map { it.category })
        assertEquals(VehicleDecoder.Box(-10f, 25f, 10f, 35f, 7, .9f), boxes.first())
    }

    @Test fun rejectsWrongLengthAndNonProbabilityOutputs() {
        assertThrows(IllegalArgumentException::class.java) { VehicleDecoder.decode(FloatArray(6), 1) }
        val raw = FloatArray(84)
        raw[6] = Float.NaN
        assertThrows(IllegalArgumentException::class.java) { VehicleDecoder.decode(raw, 1) }
    }
}
