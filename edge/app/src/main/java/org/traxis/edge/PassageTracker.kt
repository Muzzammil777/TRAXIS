package org.traxis.edge

import java.io.Closeable
import java.security.MessageDigest
import java.time.Instant
import java.util.UUID
import org.json.JSONObject
import org.traxis.edge.VehicleDecoder.Box

/**
 * One fixed camera, orientation and serial caller per run. No image, vault or transport access.
 * Feed empty frames when nothing is detected. Close discards unfinished tracks without publishing.
 */
internal class PassageTracker(
    private val cameraId: Long, private val camera: String,
    private val width: Int, private val height: Int
) : Closeable {
    data class Frame(val index: Long, val elapsedMs: Long, val capturedAt: Instant)
    data class Evidence(val frame: Frame, val vehicle: Box, val plate: Box, val read: EnglishOcr.Read)
    class Selection(val evidence: Evidence, val metadata: String)

    private class Track(val id: Int, val first: Frame, var box: Box) {
        var last = first
        var count = 1
        var best: Evidence? = null
        var confirmed = false
        var retired = false

        fun retire() {
            best = null
            retired = true
        }

        fun consider(candidate: Evidence) {
            val prior = best
            if (prior != null && prior.read.text != candidate.read.text) {
                retire()
                return
            }
            confirmed = prior != null
            // Rank by weakest stage, then crop area. A tie keeps the earlier capture.
            fun quality(e: Evidence) = minOf(e.vehicle.confidence.toDouble(),
                e.plate.confidence.toDouble(), e.read.score)
            fun area(e: Evidence) = (e.plate.right-e.plate.left)*(e.plate.bottom-e.plate.top)
            if (prior == null || quality(candidate) > quality(prior) ||
                (quality(candidate) == quality(prior) && area(candidate) > area(prior))) best = candidate
        }
    }

    private val categories = mapOf(2 to "car", 3 to "motorcycle", 5 to "bus", 7 to "truck")
    private val textPattern = Regex("[A-Z0-9]{4,24}")
    private val digest = MessageDigest.getInstance("SHA-256")
        .digest(UUID.randomUUID().toString().toByteArray()).joinToString("") { "%02x".format(it) }
    private val tracks = mutableListOf<Track>()
    private val recent = mutableMapOf<String,Long>()
    private var previous: Frame? = null
    private var nextId = 1L
    private var closed = false
    val activeCount get() = tracks.size
    val recentCount get() = recent.size

    init {
        require(cameraId > 0 && camera.length in 1..120 && camera.isNotBlank() && camera.none { it < ' ' })
        require(width in 1..16384 && height in 1..16384)
    }

    private fun valid(box: Box) = box.confidence in 0f..1f &&
        box.left >= 0 && box.left < box.right && box.right <= width &&
        box.top >= 0 && box.top < box.bottom && box.bottom <= height

    /** Same ordering as NanoDet. Only the first vehicle can have a plate and a read. */
    fun observe(frame: Frame, vehicles: List<Box>, plate: Box? = null,
                read: EnglishOcr.Read? = null): List<Selection> {
        check(!closed)
        require(frame.index >= 0 && frame.elapsedMs >= 0 && frame.capturedAt in MIN_TIME..MAX_TIME)
        previous?.let {
            require(frame.index > it.index && frame.elapsedMs > it.elapsedMs && frame.capturedAt > it.capturedAt)
        }
        require(vehicles.size <= 100 && vehicles.all { valid(it) && it.category in categories })
        require(plate == null || valid(plate))
        previous = frame
        recent.entries.removeAll { frame.elapsedMs - it.value >= 30_000 }
        val output = mutableListOf<Selection>()
        for (track in tracks) {
            if (!track.retired && (expired(track,frame) || frame.elapsedMs-track.first.elapsedMs >= 8000)) {
                finish(track,frame.elapsedMs)?.let { output.add(it) }
                track.retire()
            }
        }
        tracks.removeAll { expired(it,frame) }

        // Match against the previous snapshot only. Never let two boxes vote for one track.
        val matches = vehicles.map { box -> tracks.filter { it.box.overlaps(box,.35f) } }
        val votes = matches.flatten().groupingBy { it }.eachCount()
        for ((i,box) in vehicles.withIndex()) {
            val candidates = matches[i]
            if (candidates.size > 1 || candidates.any { votes[it] != 1 || it.box.category != box.category }) {
                candidates.forEach { it.retire() }
                continue
            }
            if (box.confidence <= .35f) continue
            val existing = candidates.singleOrNull()
            val track = if (existing != null) {
                existing.last = frame
                existing.box = box
                if (existing.count < Int.MAX_VALUE) existing.count++
                existing
            } else {
                if (tracks.size >= 16 || nextId > Int.MAX_VALUE ||
                    vehicles.indices.any { j -> i != j && box.overlaps(vehicles[j],.35f) }) continue
                Track(nextId++.toInt(),frame,box).also { tracks.add(it) }
            }
            if (i != 0 || track.retired || plate == null || read == null) continue
            if (plate.category != 2 || plate.confidence <= .5f || !belongsToFirst(plate,vehicles)) continue
            val w = plate.right-plate.left
            val h = plate.bottom-plate.top
            if (w < 32 || h < 12 || w < h || read.score !in .80..1.0 ||
                read.text.length !in 4..24 || !textPattern.matches(read.text)) continue
            track.consider(Evidence(frame,box,plate,read))
        }
        return output
    }

    private fun expired(track: Track, frame: Frame) = frame.elapsedMs-track.last.elapsedMs >= 2000

    private fun finish(track: Track, now: Long): Selection? {
        val e = track.best ?: return null
        if (!track.confirmed || e.read.text in recent || recent.size >= 64) return null
        val metadata = JSONObject()
            .put("camera_id",cameraId).put("camera",camera.trim()).put("clip_sha256",digest)
            .put("first_frame",track.first.index).put("track_id",track.id)
            .put("passage_start_ms",track.first.elapsedMs).put("frame_count",track.count)
            .put("timestamp_ms",e.frame.elapsedMs).put("captured_at",e.frame.capturedAt.toString())
            .put("vehicle_category",categories.getValue(e.vehicle.category))
            .put("vehicle_confidence",e.vehicle.confidence.toDouble())
            .put("plate_confidence",e.plate.confidence.toDouble()).put("ocr_confidence",e.read.score)
            .put("read_status","uncertain").put("raw_ocr",e.read.text).toString()
        recent[e.read.text] = now
        return Selection(e,metadata)
    }

    override fun close() {
        closed = true
        previous = null
        tracks.clear()
        recent.clear()
    }

    private companion object {
        val MIN_TIME = Instant.EPOCH
        val MAX_TIME = Instant.parse("9999-12-31T23:59:59.999999Z")
    }
}
