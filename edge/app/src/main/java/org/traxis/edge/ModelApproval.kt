package org.traxis.edge

import java.io.InputStream
import java.nio.FloatBuffer
import java.util.Base64

/** Build-pinned, verification-only contract. No model, URI or tensor escapes the check. */
internal class ModelApproval private constructor(
    val name: String,
    val version: String,
    val license: String,
    private val size: Int,
    private val digest: String
) {
    val label = if (name == "synthetic-check") "Synthetic fixture" else "YOLO11n export"

    fun verify(source: InputStream) {
        LocalGraph.open(source, digest, LocalGraph.Port("images", 1, 3, 640, 640),
            LocalGraph.Port("output0", 1, 84, 8400), size).use { graph ->
            val raw = graph.run(FloatBuffer.allocate(3 * 640 * 640))
            require(raw.size == 84 * 8400)
            for (i in raw.indices) {
                require(raw[i].isFinite())
                if (i >= 4 * 8400) require(raw[i] in 0f..1f)
            }
            if (name == "synthetic-check") check(raw.all { it == 0f })
        }
    }

    companion object {
        fun bundled() = parse(Base64.getDecoder().decode(BuildConfig.MODEL_APPROVAL))

        // Canonical ASCII, fixed order and exactly one final LF. No duplicate or extra keys.
        internal fun parse(bytes: ByteArray): ModelApproval {
            require(bytes.size in 1..1024 && bytes.all { it.toInt() == 10 || it.toInt() in 32..126 })
            val lines = bytes.decodeToString().split('\n')
            require(lines.size == 10 && lines.last().isEmpty())
            fun field(index: Int, key: String): String {
                require(lines[index].startsWith("$key="))
                return lines[index].substringAfter('=')
            }
            require(lines[0] == "schema=traxis-edge-1")
            val name = field(1, "model")
            val version = field(2, "version")
            val license = field(3, "license")
            require(version.matches(Regex("[0-9]{1,5}([.][0-9]{1,5}){2}")))
            when (name) {
                "synthetic-check" -> require(license == "LicenseRef-LocalFixture" && version == "1.0.0")
                "yolo11n" -> require(license == "AGPL-3.0-only" ||
                    license.matches(Regex("LicenseRef-Reviewed-[A-Za-z0-9.-]{1,48}")))
                else -> error("Unsupported model family")
            }
            require(lines[4] == "usage=offline-verification")
            require(lines[5] == "input=images:float32:1x3x640x640")
            require(lines[6] == "output=output0:float32:1x84x8400")
            val length = field(7, "bytes")
            val size = length.toInt()
            require(size in 1..32 * 1024 * 1024 && size.toString() == length)
            val digest = field(8, "sha256")
            require(digest.matches(Regex("[0-9a-f]{64}")))
            return ModelApproval(name, version, license, size, digest)
        }
    }
}
