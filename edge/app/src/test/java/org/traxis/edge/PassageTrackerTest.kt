package org.traxis.edge

import java.time.Instant
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.traxis.edge.VehicleDecoder.Box
import org.traxis.edge.PassageTracker.Frame

class PassageTrackerTest {
    private val car = Box(0f,0f,100f,90f,2,.96f)
    private val plate = Box(10f,50f,70f,68f,2,.93f)
    private val read = EnglishOcr.Read("TEST42",.91)
    private val tracker = PassageTracker(7,"Synthetic",2400,480)
    private fun frame(ms: Long) = Frame(ms+5,ms,Instant.parse("2026-12-01T10:00:00Z").plusMillis(ms))
    private fun hit(ms: Long, score: Double = .91, text: String = "TEST42") =
        tracker.observe(frame(ms),listOf(car),plate,EnglishOcr.Read(text,score))
    private fun tick(ms: Long) = tracker.observe(frame(ms),emptyList())

    @Test fun choosesOneBestFrameAtExactExpiry() {
        assertTrue(hit(0,.82).isEmpty())
        val moved = car.copy(left=5f,right=105f)
        tracker.observe(frame(500),listOf(moved),plate,read)
        hit(1000,.85)
        assertTrue(tick(2999).isEmpty())
        val choice = tick(3000).single()
        assertEquals(frame(500),choice.evidence.frame)
        assertEquals(moved,choice.evidence.vehicle)
        // The in-process HTTP contract check reads this generated fixture from JUnit XML.
        println("SYNTHETIC_PASSAGE=" + choice.metadata)
        val json = JSONObject(choice.metadata)
        assertEquals(5L,json.getLong("first_frame"))
        assertEquals(0L,json.getLong("passage_start_ms"))
        assertEquals(3,json.getInt("frame_count"))
        assertEquals(500L,json.getLong("timestamp_ms"))
        assertEquals(frame(500).capturedAt.toString(),json.getString("captured_at"))
        assertEquals(0,tracker.activeCount)
        assertTrue(tick(3001).isEmpty())
    }

    @Test fun rejectsDuplicateAndReversedClocksBeforeMutation() {
        hit(100)
        val old = frame(100)
        for (bad in listOf(old,frame(200).copy(index=old.index-1),
            frame(200).copy(elapsedMs=99),frame(200).copy(capturedAt=old.capturedAt))) {
            assertThrows(IllegalArgumentException::class.java) {
                tracker.observe(bad,listOf(car),plate,read)
            }
        }
        assertTrue(tick(2100).isEmpty())
    }

    @Test fun lowScoresSmallCropsAndAmbiguousOwnershipNeverConfirm() {
        hit(0)
        tracker.observe(frame(100),listOf(car),plate.copy(confidence=.5f),read)
        tracker.observe(frame(200),listOf(car),plate.copy(bottom=60f),read)
        tracker.observe(frame(300),listOf(car),plate.copy(right=105f),read)
        tracker.observe(frame(400),listOf(car,car.copy(left=60f,right=160f)),plate,read)
        hit(500,.799)
        hit(600,Double.NaN)
        hit(700,text="TEST-42")
        tracker.observe(frame(800),listOf(car.copy(confidence=.35f)),plate,read)
        assertTrue(tick(3000).isEmpty())
    }

    @Test fun conflictingVotesAndAmbiguousMotionDiscardTheTrack() {
        hit(0); hit(500); hit(1000,text="TEST43")
        assertTrue(tick(3000).isEmpty())
        hit(3500); hit(4000)
        tracker.observe(frame(4500),listOf(car,car.copy(left=10f)),plate,read)
        assertTrue(tick(7000).isEmpty())
        tracker.observe(frame(7500),listOf(car,car),plate,read)
        assertEquals(0,tracker.activeCount)
    }

    @Test fun suppressesReacquisitionThenAllowsNewPassageWithNewIdentity() {
        hit(0); hit(500)
        val first = JSONObject(tick(2500).single().metadata)
        hit(3000); hit(3500)
        assertTrue(tick(5500).isEmpty())
        hit(32500); hit(33000)
        val later = JSONObject(tick(35000).single().metadata)
        assertEquals(first.getString("clip_sha256"),later.getString("clip_sha256"))
        assertNotEquals(first.getInt("track_id"),later.getInt("track_id"))
    }

    @Test fun longDwellEmitsOnceAndCloseDiscardsState() {
        var outputs = 0
        for (i in 0L..90L) outputs += hit(500*i).size
        assertEquals(1,outputs)
        assertEquals(1,tracker.activeCount)
        tracker.close()
        assertEquals(0,tracker.activeCount)
        assertEquals(0,tracker.recentCount)
        assertThrows(IllegalStateException::class.java) { tick(50000) }
    }

    @Test fun recentLimitFailsClosedWithoutEvictingEarlierKeys() {
        // Bursts of distinct synthetic vehicles in disjoint regions.
        repeat(5) { batch ->
            val start = batch*3000L
            repeat(16) { n ->
                val offset = 110f*n
                val vehicle = car.copy(left=offset,right=offset+100)
                val crop = plate.copy(left=offset+10,right=offset+70)
                val text = read.copy(text="TEST${batch}X$n")
                repeat(2) { i ->
                    tracker.observe(frame(start+2*n+i),listOf(vehicle),crop,text)
                }
            }
            val choices = tick(start+2100)
            assertEquals(if (batch < 4) 16 else 0,choices.size)
            assertTrue(tracker.recentCount <= 64)
        }
        tick(50000)
        assertEquals(0,tracker.recentCount)
    }

    @Test fun boundsTracksAndRejectsMalformedFrames() {
        val boxes = List(20) { car.copy(left=it*110f,right=it*110f+100f) }
        assertThrows(IllegalArgumentException::class.java) { tracker.observe(frame(0),List(101){car}) }
        assertThrows(IllegalArgumentException::class.java) { tracker.observe(frame(0),listOf(car.copy(left=Float.NaN))) }
        tracker.observe(frame(0),boxes)
        assertEquals(16,tracker.activeCount)
        tick(2000)
        assertEquals(0,tracker.activeCount)
    }
}
