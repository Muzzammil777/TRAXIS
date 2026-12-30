package org.traxis.edge

import ai.onnxruntime.OnnxJavaType
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import java.io.Closeable
import java.io.InputStream
import java.nio.FloatBuffer
import java.security.MessageDigest

/** Fixed single-input, single-output float graphs only. Supply specs from trusted app code. */
internal class LocalGraph private constructor(
    private val session: OrtSession,
    private val input: Port
) : Closeable {
    class Port(val name: String, vararg dimensions: Long) {
        private val shape = dimensions.copyOf()
        val elements = shape.fold(1) { n, d ->
            require(d in 1L..MAX_ELEMENTS / n)
            n * d.toInt()
        }

        fun checkPort(nodes: Map<String, ai.onnxruntime.NodeInfo>) {
            require(nodes.size == 1)
            val tensor = nodes[name]?.info as? TensorInfo ?: error("Unexpected model port")
            require(tensor.type == OnnxJavaType.FLOAT && tensor.shape.contentEquals(shape))
        }

        fun requireShape(expected: LongArray) {
            require(shape.contentEquals(expected)) { "Unexpected input layout" }
        }

        fun tensor(data: FloatBuffer): OnnxTensor {
            require(data.remaining() == elements)
            return OnnxTensor.createTensor(environment, data, shape)
        }
    }

    fun requireInputShape(vararg dimensions: Long) = input.requireShape(dimensions)

    // Run on the analyzer executor. Copy output before closing the native result.
    fun run(data: FloatBuffer): FloatArray = input.tensor(data).use { tensor ->
        session.run(mapOf(input.name to tensor)).use { result ->
            val buffer = (result[0] as OnnxTensor).floatBuffer
            FloatArray(buffer.remaining()).also { buffer.get(it) }
        }
    }

    override fun close() = session.close()

    companion object {
        private const val MAX_ELEMENTS = 4_194_304
        private const val MAX_BYTES = 32 * 1024 * 1024
        private val environment by lazy { OrtEnvironment.getEnvironment() }

        /** Only load bytes pinned by trusted application code or a reviewed build manifest. */
        fun open(source: InputStream, sha256: String, input: Port, output: Port, exactBytes: Int? = null): LocalGraph {
            val bytes = source.use { stream ->
                if (exactBytes != null) {
                    require(exactBytes in 1..MAX_BYTES)
                    val data = ByteArray(exactBytes)
                    java.io.DataInputStream(stream).readFully(data)
                    require(stream.read() == -1) { "Unexpected trailing data" }
                    return@use data
                }
                val sink = java.io.ByteArrayOutputStream()
                val chunk = ByteArray(8192)
                while (true) {
                    val count = stream.read(chunk)
                    if (count < 0) break
                    require(count > 0 && sink.size() + count <= MAX_BYTES)
                    sink.write(chunk, 0, count)
                }
                sink.toByteArray()
            }
            val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
            require(digest.joinToString("") { "%02x".format(it) } == sha256) { "Model hash mismatch" }
            val session = OrtSession.SessionOptions().use { options ->
                options.setIntraOpNumThreads(2)
                options.setInterOpNumThreads(1)
                environment.createSession(bytes, options)
            }
            try {
                input.checkPort(session.inputInfo)
                output.checkPort(session.outputInfo)
                return LocalGraph(session, input)
            } catch (failure: Throwable) {
                session.close()
                throw failure
            }
        }
    }
}
