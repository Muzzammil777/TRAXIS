package org.traxis.edge

import java.io.File
import org.traxis.edge.TestPassage.selections
import org.traxis.edge.PairingSettings.Action
import java.util.Base64
import java.util.UUID
import javax.crypto.KeyGenerator
import javax.net.ssl.HttpsURLConnection
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.traxis.edge.EdgeDelivery.Result

/** Host-only integration using the fictional TEST42 fixtures and a disposable key. */
class SyntheticDeliveryTest {
    @get:Rule val folder = TemporaryFolder()

    private fun enqueue(worker: EdgeDelivery, revision: Long, choice: PassageTracker.Selection) =
        TestPassage.enqueue(worker, revision, choice) { File("src/main/assets", it).readBytes() }

    @Test fun fullQueueRejectsSelectionWithoutEvictionAndDamagedHeadNeverSends() {
        val endpoint = EdgeDelivery.Endpoint("https://localhost",1)
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        val vault = DeviceVault(folder.root,endpoint.scope,key)
        vault.save("edge_" + UUID.randomUUID().toString().replace("-","").repeat(2))
        val worker = EdgeDelivery(endpoint,vault) { error("Unexpected transport") }
        val choice = selections(false).single()
        assertTrue(enqueue(worker,0,choice))
        val pending = folder.root.resolve("pending")
        val head = pending.listFiles()!!.single()
        val original = head.readBytes()
        val queue = vault.queue()
        repeat(127) { assertTrue(queue.offer(vault.seal("passage",byteArrayOf(it.toByte())))) }
        assertFalse(enqueue(worker,0,choice))
        assertArrayEquals(original,head.readBytes())
        original[original.lastIndex] = (original.last().toInt() xor 1).toByte()
        head.writeBytes(original)
        assertThrows(javax.crypto.AEADBadTagException::class.java) { worker.deliverOne() }
        assertEquals(128,pending.listFiles()!!.size)
        assertArrayEquals(original,head.readBytes())
    }

    @Test fun selectedEvidenceSurvivesRestartAndDuplicateAck() {
        val cert = HeldCertificate.Builder().addSubjectAlternativeName("localhost").build()
        val trust = HandshakeCertificates.Builder().addTrustedCertificate(cert.certificate).build()
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        val token = "edge_" + UUID.randomUUID().toString().replace("-","").repeat(2)
        MockWebServer().use { server ->
            server.useHttps(HandshakeCertificates.Builder().heldCertificate(cert).build().sslSocketFactory(),false)
            server.start(java.net.InetAddress.getLoopbackAddress(),0)
            val endpoint = EdgeDelivery.Endpoint("https://localhost:${server.port}",1)
            fun reopen() = EdgeDelivery(endpoint,DeviceVault(folder.root,endpoint.scope,key)) {
                (it.openConnection() as HttpsURLConnection).apply { sslSocketFactory = trust.sslSocketFactory() }
            }
            val worker = reopen()
            fun settings() = PairingSettings(reopen()) { File("src/main/assets",it).readBytes() }
            fun config(id: Int = 1, revision: Int = 0, mode: String = "running") {
                server.enqueue(MockResponse().setBody("""{"id":$id,"revision":$revision,"mode":"$mode"}"""))
            }
            config()
            assertTrue(settings().pair(token).paired)
            assertEquals("/api/edge/cameras/1",server.takeRequest().path)
            val conflict = selections(true)
            assertTrue(conflict.isEmpty())
            assertEquals(Result.EMPTY,worker.deliverOne())
            config()
            assertEquals(1,settings().run(Action.QUEUE).pending)
            assertEquals("GET",server.takeRequest().method)
            val pending = folder.root.resolve("pending")
            val sealed = pending.listFiles()!!.single().readBytes()
            assertFalse(sealed.decodeToString().contains("TEST42"))
            assertFalse(folder.root.resolve("credential.bin").readText().contains(token))

            for (blocked in listOf({ config(id=2) }, { config(mode="stopped") }, { config(revision=1) })) {
                blocked()
                assertTrue(settings().run(Action.SEND).message.contains("Held"))
                assertEquals("GET",server.takeRequest().method)
                assertArrayEquals(sealed,pending.listFiles()!!.single().readBytes())
            }
            var first: ByteArray? = null
            fun attempt(code: Int, reply: String, expected: Result) {
                config()
                server.enqueue(MockResponse().setResponseCode(code).setBody(reply))
                val state = settings().run(Action.SEND)
                val label = when (expected) {
                    Result.RETRY -> "retry"
                    Result.HOLD -> "Held"
                    Result.ACKNOWLEDGED -> "acknowledged"
                    else -> error("Unexpected outcome")
                }
                assertTrue(state.message.contains(label))
                assertEquals("GET",server.takeRequest().method)
                val request = server.takeRequest()
                assertEquals("POST",request.method)
                assertEquals("/api/edge/cameras/1/sightings",request.path)
                assertEquals("Bearer $token",request.getHeader("Authorization"))
                assertEquals("0",request.getHeader("X-Camera-Revision"))
                val bytes = request.body.readByteArray()
                assertEquals(bytes.size.toString(),request.getHeader("Content-Length"))
                val boundary = bytes.decodeToString().substringBefore("\r\n").removePrefix("--")
                assertEquals("multipart/form-data; boundary=$boundary",request.getHeader("Content-Type"))
                if (first == null) first = bytes else assertArrayEquals(first,bytes)
                if (expected != Result.ACKNOWLEDGED) {
                    assertArrayEquals(sealed,pending.listFiles()!!.single().readBytes())
                }
            }
            attempt(503,"{}",Result.RETRY)
            attempt(409,"{}",Result.HOLD)
            attempt(200,"""{"id":1,"created":true}""",Result.HOLD)
            attempt(200,"""{"id":1,"created":false}""",Result.ACKNOWLEDGED)
            assertTrue(pending.listFiles()!!.isEmpty())
            assertEquals(Result.EMPTY,reopen().deliverOne())
            assertEquals(13,server.requestCount)
            val body = checkNotNull(first)
            assertTrue(body.decodeToString().contains("TEST42"))
            assertFalse(body.decodeToString().contains(token))
            // No request headers or credentials. Only the generated test multipart for local replay.
            println("SYNTHETIC_MULTIPART="+Base64.getEncoder().encodeToString(body))
            config()
            assertEquals(1,settings().run(Action.QUEUE).pending)
            server.enqueue(MockResponse().setResponseCode(403))
            assertFalse(settings().run(Action.SEND).paired)
            assertEquals(Result.UNPAIRED,reopen().deliverOne())
            assertEquals(1,pending.listFiles()!!.size)
        }
    }
}
