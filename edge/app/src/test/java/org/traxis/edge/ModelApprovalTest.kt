package org.traxis.edge

import java.io.EOFException
import java.io.File
import java.security.MessageDigest
import org.junit.Assert.*
import org.junit.Test

class ModelApprovalTest {
    private val fixture = File("src/test/resources/synthetic-check.bin").readBytes()
    private val manifest = File("src/test/resources/synthetic-check.manifest").readText()
    private fun parse(text: String) = ModelApproval.parse(text.toByteArray())

    @Test fun verifiesFixtureViaLauncherContract() {
        val contract = ModelApproval.bundled()
        if (contract.name == "synthetic-check") contract.verify(fixture.inputStream())
        parse(manifest).verify(fixture.inputStream())
    }

    @Test fun refusesSchemaDriftAndUnreviewedLicenses() {
        for ((before, after) in listOf(
            "edge-1" to "edge-2", "1.0.0" to "latest", "LocalFixture" to "Unknown",
            "synthetic-check" to "yolo11n", "offline-verification" to "production",
            "3x640x640" to "3x320x320", "84x8400" to "8400x84", "202" to "33554433",
            "202" to "0", "sha256=" to "sha256=0", "schema=" to "model=x\nschema="
        )) {
            assertThrows(before, IllegalArgumentException::class.java) {
                parse(manifest.replace(before, after))
            }
        }
        assertThrows(IllegalArgumentException::class.java) { parse(manifest + "x".repeat(1025)) }
    }

    @Test fun rejectsWrongBytesAndLength() {
        val contract = parse(manifest)
        val tampered = fixture.copyOf().also { it[0] = 0 }
        assertThrows(IllegalArgumentException::class.java) { contract.verify(tampered.inputStream()) }
        assertThrows(IllegalArgumentException::class.java) { contract.verify((fixture + 0.toByte()).inputStream()) }
        assertThrows(EOFException::class.java) { contract.verify(fixture.copyOf(20).inputStream()) }
    }

    @Test fun matchingHashCannotOverrideTensorContract() {
        val bytes = File("src/main/assets", VehiclePipeline.ASSET).readBytes()
        val digest = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        val contract = parse(manifest.substringBefore("bytes=") + "bytes=${bytes.size}\nsha256=$digest\n")
        assertThrows(IllegalStateException::class.java) { contract.verify(bytes.inputStream()) }
    }
}
