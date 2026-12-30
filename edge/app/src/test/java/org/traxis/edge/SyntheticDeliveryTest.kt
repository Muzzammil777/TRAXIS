package org.traxis.edge

import java.io.File
import java.time.Instant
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
import org.traxis.edge.VehicleDecoder.Box

/** Host-only integration using the fictional TEST42 fixtures and a disposable key. */
class SyntheticDeliveryTest {
    @get:Rule val folder = TemporaryFolder()

    private fun selections(conflict: Boolean): List<PassageTracker.Selection> {
        val start = Instant.parse("2026-12-01T10:00:00Z")
        fun frame(ms: Long) = PassageTracker.Frame(5+ms/500,ms,start.plusMillis(ms))
        return PassageTracker(1,"Synthetic",160,100).use { tracker ->
            for (i in 0..2) {
                val x = 10f + 5*i
                val car = Box(x,10f,x+120,90f,2,.96f)
                val plate = Box(x+30,50f,x+90,68f,2,.93f)
                val text = if (conflict && i == 2) "TEST43" else "TEST42"
                val read = EnglishOcr.Read(text,if (i == 1) .91 else .82)
                assertTrue(tracker.observe(frame(i*500L),listOf(car),plate,read).isEmpty())
            }
            tracker.observe(frame(3000),emptyList())
        }
    }

    // Fixed fictional scene and its crop, keyed to the best frame only.
    private fun enqueue(worker: EdgeDelivery, revision: Long, choice: PassageTracker.Selection): Boolean {
        val e = choice.evidence
        check(e.frame.index == 6L && e.frame.elapsedMs == 500L && e.read.text == "TEST42")
        check(e.vehicle == Box(15f,10f,135f,90f,2,.96f))
        check(e.plate == Box(45f,50f,105f,68f,2,.93f))
        fun fixture(part: String) = File("src/test/resources/synthetic-${e.frame.index}-$part.jpg").readBytes()
        return worker.enqueue(revision,choice.metadata,fixture("vehicle"),fixture("plate"))
    }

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
            server.enqueue(MockResponse().setBody("""{"id":1,"revision":0,"mode":"running"}"""))
            val revision = worker.pair(token)
            assertEquals("/api/edge/cameras/1",server.takeRequest().path)
            val conflict = selections(true)
            assertTrue(conflict.isEmpty())
            assertEquals(Result.EMPTY,worker.deliverOne())
            val choice = selections(false).single()
            assertTrue(enqueue(worker,revision,choice))
            val pending = folder.root.resolve("pending")
            val sealed = pending.listFiles()!!.single().readBytes()
            assertFalse(sealed.decodeToString().contains("TEST42"))
            assertFalse(folder.root.resolve("credential.bin").readText().contains(token))

            var first: ByteArray? = null
            fun attempt(code: Int, reply: String, expected: Result) {
                server.enqueue(MockResponse().setResponseCode(code).setBody(reply))
                assertEquals(expected,reopen().deliverOne())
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
            assertEquals(5,server.requestCount)
            val body = checkNotNull(first)
            assertTrue(body.decodeToString().contains(choice.metadata))
            assertFalse(body.decodeToString().contains(token))
            // No request headers or credentials. Only the generated test multipart for local replay.
            println("SYNTHETIC_MULTIPART="+Base64.getEncoder().encodeToString(body))
            assertTrue(enqueue(reopen(),revision,choice))
            server.enqueue(MockResponse().setResponseCode(403))
            assertEquals(Result.REVOKED,reopen().deliverOne())
            assertEquals(Result.UNPAIRED,reopen().deliverOne())
            assertEquals(1,pending.listFiles()!!.size)
        }
    }
}
