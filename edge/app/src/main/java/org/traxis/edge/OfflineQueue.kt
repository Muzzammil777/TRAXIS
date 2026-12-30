package org.traxis.edge

import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE

/**
 * One instance per app-private, camera-specific directory. Single consumer.
 * Payloads must already be sealed evidence envelopes, never raw camera frames.
 * Only fictional fixtures enter the queue in the offline settings lab.
 */
internal class OfflineQueue(private val dir: File, private val budget: Long) {
    init {
        require(budget > 0)
        check(dir.mkdirs() || dir.isDirectory)
        // A process killed before publication may leave one incomplete write.
        Files.deleteIfExists(File(dir, "pending.part").toPath())
    }

    private fun entries() = checkNotNull(dir.listFiles())
        .filter { it.extension == "sealed" }
        .sortedBy { it.name }

    @Synchronized
    fun size() = entries().size

    @Synchronized
    fun offer(sealedEnvelope: ByteArray): Boolean {
        require(sealedEnvelope.isNotEmpty())
        val files = entries()
        if (files.size >= 128 || sealedEnvelope.size > budget - files.sumOf { it.length() }) return false
        val sequence = (files.lastOrNull()?.nameWithoutExtension?.toLong() ?: 0L) + 1
        val target = File(dir, sequence.toString().padStart(19, '0') + ".sealed")
        val temp = File(dir, "pending.part")
        try {
            temp.outputStream().use {
                it.write(sealedEnvelope)
                it.fd.sync()
            }
            Files.move(temp.toPath(), target.toPath(), ATOMIC_MOVE)
        } finally {
            Files.deleteIfExists(temp.toPath())
        }
        return true
    }

    // Retain the head on rejection, exception or process death. Retry identical bytes.
    @Synchronized
    fun deliverNext(acknowledged: (ByteArray) -> Boolean): Boolean {
        val head = entries().firstOrNull() ?: return false
        if (!acknowledged(head.readBytes())) return false
        Files.delete(head.toPath())
        return true
    }
}
