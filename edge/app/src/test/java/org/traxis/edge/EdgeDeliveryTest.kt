package org.traxis.edge

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import java.util.UUID
import javax.crypto.AEADBadTagException
import javax.crypto.KeyGenerator
import javax.net.ssl.HttpsURLConnection
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.traxis.edge.EdgeDelivery.Result

class EdgeDeliveryTest {
    @get:Rule val folder = TemporaryFolder()
    private val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    private val token = "edge_" + UUID.randomUUID().toString().replace("-", "").repeat(2)
    private val metadata = """{"camera_id":7,"camera":"Test","captured_at":"2026-12-01T10:00:00Z",
        "clip_sha256":"${"a".repeat(64)}","first_frame":0,"track_id":1,"passage_start_ms":0,
        "timestamp_ms":17,"frame_count":1,"read_status":"unreadable"}"""
    private val jpeg = byteArrayOf(-1, -40, 42, -1, -39) // framing fixture only

    @Test fun boundedQueueRejectsExcessRecords() {
        val queue = OfflineQueue(folder.root, 1024)
        repeat(128) { assertTrue(queue.offer(byteArrayOf(1))) }
        assertFalse(queue.offer(byteArrayOf(2)))
        assertTrue(queue.deliverNext { true })
        assertTrue(queue.offer(byteArrayOf(2)))
    }

    @Test fun authenticatedStorageRejectsTamperingAndCrossScopeReuse() {
        val vault = DeviceVault(folder.root, "one", key)
        val blob = vault.seal("passage", byteArrayOf(1, 2))
        assertThrows(AEADBadTagException::class.java) { vault.open("credential", blob) }
        assertThrows(AEADBadTagException::class.java) {
            DeviceVault(folder.root, "two", key).open("passage", blob)
        }
        blob[14] = (blob[14].toInt() xor 1).toByte()
        assertThrows(AEADBadTagException::class.java) { vault.open("passage", blob) }
        for (url in listOf("http://localhost", "https://user@localhost", "https://localhost/path")) {
            assertThrows(IllegalArgumentException::class.java) { EdgeDelivery.Endpoint(url, 7) }
        }
    }

    @Test fun loopbackDeliveryAndCredentialLifecycle() {
        val cert = HeldCertificate.Builder().addSubjectAlternativeName("localhost").build()
        val serverKeys = HandshakeCertificates.Builder().heldCertificate(cert).build()
        val trust = HandshakeCertificates.Builder().addTrustedCertificate(cert.certificate).build()
        val server = MockWebServer()
        server.useHttps(serverKeys.sslSocketFactory(), false)
        server.start()
        try {
            fun respond(code: Int, body: String) {
                val reply = MockResponse().setResponseCode(code).setBody(body)
                if (code == 302) reply.addHeader("Location", "/redirected")
                server.enqueue(reply)
            }
            val endpoint = EdgeDelivery.Endpoint("https://localhost:${server.port}", 7)
            fun client() = EdgeDelivery(endpoint, DeviceVault(folder.root, endpoint.scope, key)) {
                (it.openConnection() as HttpsURLConnection).apply { sslSocketFactory = trust.sslSocketFactory() }
            }
            var worker = client()
            assertEquals(Result.UNPAIRED, worker.deliverOne())
            assertThrows(IllegalArgumentException::class.java) { worker.pair("invalid") }
            val config = """{"id":7,"mode":"running","revision":9}"""
            respond(200, config.replace("7", "8"))
            assertThrows(IllegalArgumentException::class.java) { worker.pair(token) }
            assertEquals(Result.UNPAIRED, worker.deliverOne())
            respond(200, config)
            assertEquals(9L, worker.pair(token))
            assertThrows(IllegalArgumentException::class.java) {
                worker.enqueue(9, metadata.replace("id\":7", "id\":8"), jpeg)
            }
            assertThrows(IllegalArgumentException::class.java) { worker.enqueue(9, metadata, ByteArray(5242881)) }
            assertTrue(worker.enqueue(9, metadata, jpeg))
            assertFalse(folder.root.resolve("credential.bin").readText().contains(token))
            assertFalse(folder.root.resolve("pending").listFiles()!!.single().readText().contains("clip_sha256"))
            worker = client()
            fun deliver(code: Int, result: Result, body: String = "{}") {
                respond(code, body)
                assertEquals(result, worker.deliverOne())
            }
            deliver(503, Result.RETRY)
            deliver(409, Result.HOLD)
            deliver(302, Result.HOLD)
            assertEquals(5, server.requestCount)
            deliver(200, Result.HOLD)
            deliver(200, Result.HOLD, """{"id":1.5,"created":false}""")
            deliver(403, Result.REVOKED)
            assertEquals(Result.UNPAIRED, client().deliverOne())
            respond(200, config)
            worker.pair(token)
            deliver(200, Result.ACKNOWLEDGED, """{"id":1,"created":false}""")
            assertEquals(Result.EMPTY, worker.deliverOne())
            val bodies = mutableListOf<ByteArray>()
            repeat(10) {
                val request = server.takeRequest()
                assertEquals("Bearer $token", request.getHeader("Authorization"))
                if (request.method == "GET") {
                    assertEquals("/api/edge/cameras/7", request.path)
                } else {
                    assertEquals("/api/edge/cameras/7/sightings", request.path)
                    assertEquals("9", request.getHeader("X-Camera-Revision"))
                    assertEquals(request.bodySize.toString(), request.getHeader("Content-Length"))
                    assertTrue(request.getHeader("Content-Type")!!.startsWith("multipart/form-data; boundary="))
                    bodies.add(request.body.readByteArray())
                }
            }
            assertEquals(7, bodies.size)
            assertTrue(bodies.first().decodeToString().contains(metadata))
            bodies.forEach { assertArrayEquals(bodies.first(), it) }
            worker.enqueue(9, metadata, jpeg, jpeg)
            deliver(201, Result.ACKNOWLEDGED, """{"id":2,"created":true}""")
            assertTrue(server.takeRequest().body.readUtf8().contains("plate.jpg"))
            worker.enqueue(9, metadata, jpeg)
            deliver(401, Result.REVOKED)
            assertEquals(Result.UNPAIRED, client().deliverOne())
            worker.unpair()
            assertEquals(Result.UNPAIRED, client().deliverOne())
        } finally {
            server.shutdown()
        }
    }
}
