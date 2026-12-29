package org.traxis.edge

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Per-origin, per-camera key. Only the encrypted credential and sealed queue reach disk. */
internal class DeviceVault(
    private val directory: File,
    val scope: String,
    private val key: SecretKey
) {
    private val credential = File(directory, "credential.bin")

    init { check(directory.mkdirs() || directory.isDirectory) }

    fun seal(kind: String, bytes: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        check(cipher.iv.size == 12)
        cipher.updateAAD("edge-v1/$scope/$kind".toByteArray())
        return cipher.iv + cipher.doFinal(bytes)
    }

    fun open(kind: String, bytes: ByteArray): ByteArray {
        require(bytes.size >= 28)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, bytes, 0, 12))
        cipher.updateAAD("edge-v1/$scope/$kind".toByteArray())
        return cipher.doFinal(bytes, 12, bytes.size - 12)
    }

    fun save(token: String) {
        val temp = File(directory, "credential.part")
        val sealed = seal("credential", token.toByteArray())
        temp.outputStream().use { it.write(sealed); it.fd.sync() }
        Files.move(temp.toPath(), credential.toPath(), ATOMIC_MOVE, REPLACE_EXISTING)
    }

    fun token(): String? {
        if (!credential.exists()) return null
        require(credential.length() in 28L..256L)
        return open("credential", credential.readBytes()).decodeToString()
    }

    fun forget() { Files.deleteIfExists(credential.toPath()) }

    companion object {
        @Synchronized
        fun forCamera(context: Context, scope: String): DeviceVault {
            require(scope.matches(Regex("[a-f0-9]{64}")))
            val alias = "traxis.edge.$scope"
            val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            val dir = File(context.noBackupFilesDir, alias)
            val key = store.getKey(alias, null) as? SecretKey ?: run {
                check(!dir.exists()) { "Device key missing. Preserve queued evidence." }
                val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
                generator.init(KeyGenParameterSpec.Builder(alias,
                    KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setKeySize(256)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .build())
                generator.generateKey()
            }
            return DeviceVault(dir, scope, key)
        }
    }

    fun queue() = OfflineQueue(File(directory, "pending"), 32L * 1024 * 1024)
}
