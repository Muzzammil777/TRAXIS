package org.traxis.edge

import android.content.Context
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.URI
import java.net.URL
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.util.UUID
import javax.net.ssl.HttpsURLConnection

/** One instance per camera on a serial background executor. No automatic retry loop. */
internal class EdgeDelivery(
    private val endpoint: Endpoint,
    private val vault: DeviceVault,
    private val simulation: ((String, ByteArray?) -> Pair<Int, JSONObject?>)? = null,
    private val connect: (URL) -> HttpsURLConnection = { it.openConnection() as HttpsURLConnection }
) {
    class Endpoint(origin: String, val cameraId: Long) {
        val path: String
        val scope: String

        init {
            val uri = URI(origin)
            require(cameraId > 0 && uri.scheme == "https" && uri.host != null &&
                uri.userInfo == null && uri.rawQuery == null && uri.fragment == null &&
                uri.path in listOf("", "/") && (uri.port == -1 || uri.port in 1..65535))
            path = "https://${uri.rawAuthority}/api/edge/cameras/$cameraId"
            scope = MessageDigest.getInstance("SHA-256").digest(path.toByteArray())
                .joinToString("") { "%02x".format(it) }
        }
    }

    companion object {
        fun forCamera(context: Context, endpoint: Endpoint) =
            EdgeDelivery(endpoint, DeviceVault.forCamera(context, endpoint.scope))
    }

    enum class Result { EMPTY, UNPAIRED, ACKNOWLEDGED, RETRY, REVOKED, HOLD }
    init { require(endpoint.scope == vault.scope) }
    private val queue = vault.queue()
    private val format = Regex("edge_[0-9a-f]{64}")

    private fun JSONObject.integer(name: String): Long? = when (val value = opt(name)) {
        is Int -> value.toLong()
        is Long -> value
        else -> null
    }

    data class Config(val revision: Long, val running: Boolean)
    fun pending() = queue.size()
    fun paired() = vault.token() != null

    private fun config(json: JSONObject?): Config? {
        if (json == null || json.integer("id") != endpoint.cameraId) return null
        val revision = json.integer("revision") ?: return null
        val mode = json.opt("mode")
        if (revision < 0 || (mode != "running" && mode != "stopped")) return null
        return Config(revision, mode == "running")
    }

    @Synchronized
    fun refresh(): Pair<Result?, Config?> {
        val token = vault.token() ?: return Result.UNPAIRED to null
        val (code, reply) = try { request(token) } catch (_: IOException) { return Result.RETRY to null }
        if (code == 401 || code == 403) {
            vault.forget()
            return Result.REVOKED to null
        }
        if (code in listOf(408,429) || code in 500..599) return Result.RETRY to null
        val current = config(reply)
        if (code != 200 || current == null || !current.running) return Result.HOLD to null
        return null to current
    }

    // The origin comes from trusted app configuration, never a credential or a redirect.
    @Synchronized
    fun pair(token: String): Long {
        require(format.matches(token))
        val (status, reply) = request(token)
        require(status == 200)
        val current = requireNotNull(config(reply))
        vault.save(token)
        return current.revision
    }

    @Synchronized
    fun unpair() = vault.forget()

    @Synchronized
    fun enqueue(revision: Long, metadata: String, vehicle: ByteArray, plate: ByteArray? = null): Boolean {
        check(vault.token() != null) { "Camera not paired" }
        require(revision >= 0 && metadata.toByteArray().size in 1..4096)
        val json = JSONObject(metadata)
        require(json.integer("camera_id") == endpoint.cameraId)
        require(Regex("[0-9a-f]{64}").matches(json.getString("clip_sha256")))
        java.time.OffsetDateTime.parse(json.getString("captured_at"))
        val boundary = UUID.randomUUID().toString()
        val out = ByteArrayOutputStream()
        fun line(value: String) = out.write((value + "\r\n").toByteArray())
        fun jpeg(name: String, image: ByteArray) {
            require(image.size in 4..(5 * 1024 * 1024))
            require(image[0] == (-1).toByte() && image[1] == (-40).toByte() &&
                image[image.lastIndex - 1] == (-1).toByte() && image.last() == (-39).toByte())
            line("--$boundary")
            line("Content-Disposition: form-data; name=\"$name\"; filename=\"$name.jpg\"")
            line("Content-Type: image/jpeg")
            line("")
            out.write(image)
            line("")
        }
        out.write(ByteBuffer.allocate(8).putLong(revision).array())
        out.write(boundary.toByteArray())
        line("--$boundary")
        line("Content-Disposition: form-data; name=\"metadata\"")
        line("")
        line(metadata)
        jpeg("vehicle", vehicle)
        if (plate != null) jpeg("plate", plate)
        line("--$boundary--")
        return queue.offer(vault.seal("passage", out.toByteArray()))
    }

    @Synchronized
    fun deliverOne(expectedRevision: Long? = null): Result {
        val token = vault.token() ?: return Result.UNPAIRED
        var outcome = Result.EMPTY
        queue.deliverNext { sealed ->
            val body = vault.open("passage", sealed)
            if (expectedRevision != null && ByteBuffer.wrap(body).long != expectedRevision) {
                outcome = Result.HOLD
                return@deliverNext false
            }
            outcome = try {
                val (code, reply) = request(token, body)
                when {
                    code == 401 || code == 403 -> {
                        vault.forget()
                        Result.REVOKED
                    }
                    code in listOf(408, 429) || code in 500..599 -> Result.RETRY
                    code in 200..201 && reply?.opt("created") == (code == 201) &&
                        (reply.integer("id") ?: 0L) > 0 -> Result.ACKNOWLEDGED
                    else -> Result.HOLD
                }
            } catch (_: IOException) {
                Result.RETRY
            }
            outcome == Result.ACKNOWLEDGED
        }
        return outcome
    }

    private fun request(token: String, body: ByteArray? = null): Pair<Int, JSONObject?> {
        simulation?.let { return it(token, body) }
        val url = URL(endpoint.path + if (body == null) "" else "/sightings")
        val connection = connect(url)
        try {
            connection.instanceFollowRedirects = false
            connection.useCaches = false
            connection.connectTimeout = 5000
            connection.readTimeout = 10000
            connection.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                val boundary = body.decodeToString(8, 44)
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("X-Camera-Revision", ByteBuffer.wrap(body).long.toString())
                connection.setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
                connection.setFixedLengthStreamingMode(body.size - 44)
                connection.outputStream.use { it.write(body, 44, body.size - 44) }
            }
            val code = connection.responseCode
            if (code !in 200..201) return code to null
            val bytes = ByteArray(4097)
            var n = 0
            connection.inputStream.use { input ->
                while (n < bytes.size) {
                    val count = input.read(bytes, n, bytes.size - n)
                    if (count < 0) break
                    n += count
                }
            }
            if (n == bytes.size) return code to null
            return code to try {
                JSONObject(bytes.decodeToString(0, n))
            } catch (_: org.json.JSONException) {
                null
            }
        } finally {
            connection.disconnect()
        }
    }
}
