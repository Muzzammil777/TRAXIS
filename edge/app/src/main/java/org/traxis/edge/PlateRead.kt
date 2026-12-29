package org.traxis.edge

import java.math.BigDecimal
import java.math.MathContext

/** Postprocessing only. The caller must supply actual decoded CCT text and probabilities. */
internal class PlateRead private constructor(
    val raw: String,
    val normalized: String,
    val confidence: Double?,
    val confidentText: Boolean,
    val reliable: Boolean
) {
    fun status(confidentReads: Set<String>): String = when {
        normalized.isEmpty() -> "unreadable"
        reliable && confidentReads == setOf(normalized) -> "readable"
        else -> "uncertain"
    }

    companion object {
        private val plate = Regex("[a-zA-Z0-9]+")

        fun decode(raw: String, slots: DoubleArray, height: Int): PlateRead {
            val text = raw.filterNot { it == ' ' || it == '-' }
            val key = if (plate.matches(text)) text.uppercase() else ""
            // CCT can return probabilities for unused trailing slots.
            val scores = if (slots.size < raw.length) emptyList() else
                raw.indices.filter { raw[it] != ' ' && raw[it] != '-' }.map { slots[it] }
            val mean = scores.takeIf { it.isNotEmpty() && it.all { p -> p in 0.0..1.0 } }
                ?.let { valid ->
                    // Match Python statistics.mean near the review threshold.
                    // Repeated double addition rounds six 0.8 values below 0.8.
                    valid.sumOf { BigDecimal(it) }
                        .divide(BigDecimal(valid.size), MathContext.DECIMAL128).toDouble()
                }
            val confident = key.length >= 4 && mean != null && mean >= 0.80
            return PlateRead(
                raw, key, mean, confident,
                confident && height >= 12 && scores.all { it >= 0.5 }
            )
        }
    }
}
