package org.traxis.edge

/** Raw COCO [1,84,N] only. Coordinates remain in model input pixels. */
internal object VehicleDecoder {
    data class Box(val left: Float, val top: Float, val right: Float, val bottom: Float,
                   val category: Int, val confidence: Float) {
        fun overlaps(other: Box, threshold: Float = .70f): Boolean {
            val w = minOf(right, other.right) - maxOf(left, other.left)
            val h = minOf(bottom, other.bottom) - maxOf(top, other.top)
            if (w <= 0 || h <= 0) return false
            val union = (right - left) * (bottom - top) +
                (other.right - other.left) * (other.bottom - other.top) - w * h
            return w * h > threshold * union
        }
    }

    fun decode(raw: FloatArray, anchors: Int): List<Box> {
        require(anchors in 1..30000 && raw.size == 84 * anchors)
        val candidates = mutableListOf<Box>()
        for (i in 0 until anchors) {
            var score = 0f
            var category = -1
            // Select the best COCO class before applying the vehicle filter.
            for (c in 0 until 80) {
                val p = raw[(4 + c) * anchors + i]
                require(p in 0f..1f)
                if (p > score) {
                    score = p
                    category = c
                }
            }
            if (score <= .10f || category !in vehicleClasses) continue
            val x = raw[i]
            val y = raw[anchors + i]
            val w = raw[2 * anchors + i] / 2
            val h = raw[3 * anchors + i] / 2
            require(x.isFinite() && y.isFinite() && w.isFinite() && h.isFinite())
            if (w <= 0 || h <= 0) continue
            candidates.add(Box(x - w, y - h, x + w, y + h, category, score))
        }
        candidates.sortByDescending { it.confidence }
        val kept = mutableListOf<Box>()
        for (box in candidates) {
            if (kept.none { it.overlaps(box) }) kept.add(box)
            if (kept.size == 300) break
        }
        return kept
    }

    private val vehicleClasses = setOf(2, 3, 5, 7)
}
