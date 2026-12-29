package org.traxis.edge

import org.junit.Assert.*
import org.junit.Test

// Synthetic vectors mirrored from scripts/check_ocr_scoring.py.
class PlateReadTest {
    @Test fun paddingSeparatorsAndConflicts() {
        val padded = PlateRead.decode("TEST", DoubleArray(10) { if (it < 4) .75 else 1.0 }, 20)
        assertEquals(.75, padded.confidence!!, 0.0)
        assertFalse(padded.reliable)
        val read = PlateRead.decode("Te-st 01", doubleArrayOf(.9,.9,.0,.9,.9,.0,.9,.9,.0,.0), 20)
        assertEquals("Te-st 01", read.raw)
        assertEquals("TEST01", read.normalized)
        assertEquals("readable", read.status(setOf("TEST01")))
        assertEquals("uncertain", read.status(setOf("TEST01", "TESTOI")))
    }

    @Test fun weakOrMissingCharacterRequiresReview() {
        val weak = PlateRead.decode("TEST01", DoubleArray(6) { if (it < 5) 1.0 else .31 }, 20)
        assertTrue(weak.confidentText)
        assertFalse(weak.reliable)
        for (p in listOf(Double.NaN, -1.0, 1.1)) {
            assertNull(PlateRead.decode("TEST", doubleArrayOf(.9, p, .9, .9), 20).confidence)
        }
        assertNull(PlateRead.decode("TEST", DoubleArray(3) { .9 }, 20).confidence)
        assertEquals("unreadable", PlateRead.decode("T_EST", DoubleArray(5) { .99 }, 20).status(emptySet()))
    }

    @Test fun undersampledPlateCanStillContradictAnotherRead() {
        val tiny = PlateRead.decode("TEST01", DoubleArray(6) { .99 }, 11)
        assertTrue(tiny.confidentText)
        assertFalse(tiny.reliable)
        assertTrue(PlateRead.decode("TEST01", DoubleArray(6) { .8 }, 12).reliable)
        assertFalse(PlateRead.decode("TEST01", DoubleArray(6) { Math.nextDown(.8) }, 12).reliable)
    }
}
