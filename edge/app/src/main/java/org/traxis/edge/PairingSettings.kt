package org.traxis.edge

import java.security.MessageDigest
import java.security.SecureRandom
import org.json.JSONObject
import org.traxis.edge.EdgeDelivery.Result

/** Called on one serial executor. The only enqueue action takes bundled TEST42 assets. */
internal class PairingSettings(
    private val worker: EdgeDelivery,
    private val asset: (String) -> ByteArray
) {
    data class State(val message: String, val paired: Boolean, val pending: Int)

    fun state(message: String = if (worker.paired()) "Saved • check required" else "Unpaired") =
        State(message, worker.paired(), worker.pending())

    fun pair(token: String): State {
        check(!worker.paired())
        worker.pair(token)
        return state("Credential saved • check mode")
    }

    fun forget(): State {
        worker.unpair()
        return state("Unpaired • pending items retained")
    }

    enum class Action { CHECK, QUEUE, SEND }

    fun run(action: Action): State {
        val (failure, config) = worker.refresh()
        if (failure != null) return result(failure)
        val revision = checkNotNull(config).revision
        return when (action) {
            Action.CHECK -> state("Running • revision $revision")
            Action.QUEUE -> when {
                worker.pending() > 0 -> state("TEST42 already pending")
                TestPassage.enqueue(worker, revision, TestPassage.selections(false).single(), asset) ->
                    state("TEST42 encrypted and queued")
                else -> state("Queue full")
            }
            Action.SEND -> result(worker.deliverOne(revision))
        }
    }

    private fun result(value: Result) = state(when (value) {
        Result.UNPAIRED -> "Pair first"
        Result.EMPTY -> "Queue empty"
        Result.RETRY -> "Unavailable • retry manually"
        Result.REVOKED -> "Revoked • credential removed"
        Result.HOLD -> "Held • check mode and revision"
        Result.ACKNOWLEDGED -> "TEST42 acknowledged"
    })
}

/** In-process test issuer and responder. Only the issuer digest persists outside the vault. */
internal class OfflineLab(
    vault: DeviceVault,
    private val digest: () -> String?,
    private val saveDigest: (String?) -> Unit,
    asset: (String) -> ByteArray
) {
    companion object {
        val endpoint = EdgeDelivery.Endpoint("https://pairing.invalid", 1)
    }

    private var failPost = false
    val settings = PairingSettings(EdgeDelivery(endpoint, vault, simulation = ::respond) {
        error("Network disabled")
    }, asset)

    private fun ByteArray.hex() = joinToString("") { "%02x".format(it) }
    private fun hash(token: String) = MessageDigest.getInstance("SHA-256").digest(token.toByteArray()).hex()

    fun pair(): PairingSettings.State {
        check(!settings.state().paired)
        val token = "edge_" + ByteArray(32).also { SecureRandom().nextBytes(it) }.hex()
        saveDigest(hash(token))
        return settings.pair(token)
    }

    fun revoke(): PairingSettings.State {
        saveDigest(null)
        return settings.run(PairingSettings.Action.CHECK)
    }

    fun simulateOutage(): PairingSettings.State {
        failPost = true
        return try { settings.run(PairingSettings.Action.SEND) } finally { failPost = false }
    }

    private fun respond(token: String, body: ByteArray?): Pair<Int, JSONObject?> {
        if (hash(token) != digest()) return 403 to null
        if (body == null) return 200 to JSONObject("""{"id":1,"revision":0,"mode":"running"}""")
        if (failPost) return 503 to null
        return 201 to JSONObject("""{"id":1,"created":true}""")
    }
}
