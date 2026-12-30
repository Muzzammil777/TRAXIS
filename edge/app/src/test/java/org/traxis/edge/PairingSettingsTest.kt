package org.traxis.edge

import java.io.File
import javax.crypto.KeyGenerator
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.traxis.edge.PairingSettings.Action

class PairingSettingsTest {
    @get:Rule val folder = TemporaryFolder()

    @Test fun offlineButtonsRecoverAcrossRecreationWithoutRetainingPlaintext() {
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        var digest: String? = null
        fun reopen() = OfflineLab(DeviceVault(folder.root, OfflineLab.endpoint.scope, key),
            { digest }, { digest = it }, { File("src/main/assets", it).readBytes() })
        assertFalse(reopen().settings.state().paired)
        assertEquals(0, reopen().settings.run(Action.QUEUE).pending)
        assertTrue(reopen().pair().paired)
        val original = digest
        assertTrue(original!!.matches(Regex("[a-f0-9]{64}")))
        assertThrows(IllegalStateException::class.java) { reopen().pair() }
        assertTrue(reopen().settings.state().message.contains("check required"))
        assertTrue(reopen().settings.run(Action.CHECK).message.contains("Running"))
        repeat(2) { assertEquals(1, reopen().settings.run(Action.QUEUE).pending) }
        val head = folder.root.resolve("pending").listFiles()!!.single()
        val sealed = head.readBytes()
        assertFalse(sealed.decodeToString().contains("TEST42"))
        assertTrue(reopen().simulateOutage().message.contains("retry"))
        assertFalse(reopen().revoke().paired)
        assertNull(digest)
        assertFalse(folder.root.resolve("credential.bin").exists())
        assertEquals(1, reopen().settings.run(Action.SEND).pending)
        assertTrue(reopen().pair().paired)
        assertNotEquals(original, digest)
        assertEquals(1, reopen().settings.forget().pending)
        assertFalse(reopen().settings.state().paired)
        reopen().pair()
        assertArrayEquals(sealed, head.readBytes())
        assertEquals(0, reopen().settings.run(Action.SEND).pending)
        assertFalse(head.exists())
    }
}
