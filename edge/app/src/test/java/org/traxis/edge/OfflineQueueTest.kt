package org.traxis.edge

import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class OfflineQueueTest {
    @get:Rule val folder = TemporaryFolder()

    @Test fun restartRetainsOrderAndSkipsInterruptedWrite() {
        val queue = OfflineQueue(folder.root, 3)
        assertTrue(queue.offer(byteArrayOf(1, 2)))
        assertTrue(queue.offer(byteArrayOf(3)))
        assertFalse(queue.offer(byteArrayOf(4)))
        File(folder.root, "pending.part").writeBytes(byteArrayOf(5))
        val restored = OfflineQueue(folder.root, 3)
        assertFalse(restored.deliverNext { false })
        assertTrue(restored.deliverNext { it.contentEquals(byteArrayOf(1, 2)) })
        assertTrue(restored.deliverNext { it.contentEquals(byteArrayOf(3)) })
        assertFalse(restored.deliverNext { true })
        assertTrue(restored.offer(byteArrayOf(6, 7, 8)))
    }

    @Test fun exceptionLeavesHeadIntact() {
        val queue = OfflineQueue(folder.root, 1)
        assertTrue(queue.offer(byteArrayOf(9)))
        assertThrows(IllegalStateException::class.java) {
            queue.deliverNext { error("interrupted") }
        }
        assertTrue(queue.deliverNext { it.contentEquals(byteArrayOf(9)) })
    }
}
