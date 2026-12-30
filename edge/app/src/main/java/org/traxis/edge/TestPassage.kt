package org.traxis.edge

import java.time.Instant
import org.traxis.edge.VehicleDecoder.Box

/** Fixed fictional inputs for offline pairing. No camera or file picker input. */
internal object TestPassage {
    fun selections(conflict: Boolean): List<PassageTracker.Selection> {
        val start = Instant.parse("2026-12-01T10:00:00Z")
        fun frame(ms: Long) = PassageTracker.Frame(5+ms/500,ms,start.plusMillis(ms))
        return PassageTracker(1,"Synthetic",160,100).use { tracker ->
            for (i in 0..2) {
                val x = 10f + 5*i
                val car = Box(x,10f,x+120,90f,2,.96f)
                val plate = Box(x+30,50f,x+90,68f,2,.93f)
                val text = if (conflict && i == 2) "TEST43" else "TEST42"
                val read = EnglishOcr.Read(text,if (i == 1) .91 else .82)
                check(tracker.observe(frame(i*500L),listOf(car),plate,read).isEmpty())
            }
            tracker.observe(frame(3000),emptyList())
        }
    }

    // Fixed fictional scene and its crop, keyed to the best frame only.
    fun enqueue(worker: EdgeDelivery, revision: Long, choice: PassageTracker.Selection, asset: (String) -> ByteArray): Boolean {
        val e = choice.evidence
        check(e.frame.index == 6L && e.frame.elapsedMs == 500L && e.read.text == "TEST42")
        check(e.vehicle == Box(15f,10f,135f,90f,2,.96f))
        check(e.plate == Box(45f,50f,105f,68f,2,.93f))
        fun fixture(part: String) = asset("synthetic-${e.frame.index}-$part.jpg")
        return worker.enqueue(revision,choice.metadata,fixture("vehicle"),fixture("plate"))
    }
}
