package com.sharp.qnn.data

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicBoolean

/** One IO worker per preparation. Partial files never have an extension scanned by ModelStore. */
internal class ModelDownloader(
    private val onResume: (ModelArtifact, Long) -> Unit = { _, _ -> },
    private val connect: (URL) -> HttpURLConnection = { it.openConnection() as HttpURLConnection }
) {
    enum class Problem { NETWORK, INTEGRITY, CONFLICT, STORAGE, PAUSED }
    class Failure(val problem: Problem) : IOException(problem.name)
    data class Update(val source: DownloadSource, val bytes: Long, val verifying: Boolean)

    private val paused = AtomicBoolean()
    @Volatile private var active: HttpURLConnection? = null

    fun pause() {
        paused.set(true)
    }

    // Disconnect may wait for a socket lock. Only call from an IO dispatcher.
    fun disconnect() {
        if (paused.get()) runCatching { active?.disconnect() }
    }

    fun checkpoint() {
        if (paused.get()) throw Failure(Problem.PAUSED)
    }

    /** Fetches exactly one pinned object, or validates an existing file without making a request. */
    fun obtain(
        spec: ModelArtifact,
        dest: File,
        preferred: DownloadSource,
        progress: (Update) -> Unit = {}
    ): DownloadSource {
        val part = partial(dest, spec)
        checkpoint()
        if (dest.exists()) {
            progress(Update(preferred, dest.length().coerceAtMost(spec.bytes), true))
            // A user-imported file might have a different precision. Never overwrite or delete it.
            if (!matches(dest, spec)) throw Failure(Problem.CONFLICT)
            return preferred
        }
        if (!dest.parentFile!!.isDirectory && !dest.parentFile!!.mkdirs()) throw Failure(Problem.STORAGE)
        if (part.length() > spec.bytes) discard(part)
        if (part.length() == spec.bytes) {
            progress(Update(preferred, spec.bytes, true))
            if (matches(part, spec)) {
                publish(part, dest)
                return preferred
            }
            discard(part)
        }

        var badHash = false
        for (source in listOf(preferred, preferred.alternate())) {
            checkpoint()
            try {
                transfer(spec, source, part) { count -> progress(Update(source, count, false)) }
                progress(Update(source, spec.bytes, true))
                if (!matches(part, spec)) {
                    discard(part)
                    badHash = true
                    continue
                }
                publish(part, dest)
                return source
            } catch (e: Failure) {
                throw e
            } catch (_: IOException) {
                // Keep the valid prefix for the other host. Never expose signed redirect URLs.
                checkpoint()
            }
        }
        throw Failure(if (badHash) Problem.INTEGRITY else Problem.NETWORK)
    }

    private fun publish(part: File, dest: File) {
        checkpoint()
        if (dest.exists()) throw Failure(Problem.CONFLICT)
        disk { Files.move(part.toPath(), dest.toPath(), StandardCopyOption.ATOMIC_MOVE) }
    }

    private fun discard(part: File) {
        if (part.exists() && !part.delete()) throw Failure(Problem.STORAGE)
    }

    private fun matches(file: File, spec: ModelArtifact): Boolean = disk {
        if (!file.isFile || file.length() != spec.bytes) return@disk false
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { stream ->
            val buffer = ByteArray(BUFFER)
            while (true) {
                checkpoint()
                val n = stream.read(buffer)
                if (n == -1) break
                digest.update(buffer, 0, n)
            }
        }
        digest.digest().joinToString("") { "%02x".format(it) } == spec.sha256
    }

    private fun transfer(spec: ModelArtifact, source: DownloadSource, part: File, report: (Long) -> Unit) {
        var offset = part.length()
        var retryFull = offset > 0
        while (offset < spec.bytes) {
            checkpoint()
            report(offset)
            val conn = open(source, spec, offset)
            try {
                val status = conn.responseCode
                val endExclusive = when (status) {
                    HttpURLConnection.HTTP_OK -> {
                        // A server can ignore Range. Never append a complete body to a prefix.
                        offset = 0
                        spec.bytes
                    }
                    HttpURLConnection.HTTP_PARTIAL -> {
                        val range = CONTENT_RANGE.matchEntire(conn.getHeaderField("Content-Range").orEmpty())
                            ?.groupValues ?: throw IOException("Missing range")
                        val end = range[2].toLongOrNull() ?: throw IOException("Bad range")
                        if (range[1].toLongOrNull() != offset || end !in offset until spec.bytes ||
                            range[3].toLongOrNull() != spec.bytes) throw IOException("Range mismatch")
                        end + 1
                    }
                    416 -> {
                        if (!retryFull) throw IOException("Invalid range")
                        retryFull = false
                        offset = 0
                        continue
                    }
                    else -> throw IOException("HTTP $status")
                }
                val length = conn.contentLengthLong
                if ((length >= 0 && length != endExclusive - offset) ||
                    !conn.contentEncoding.orEmpty().let { it.isEmpty() || it.equals("identity", true) }) {
                    throw IOException("Unexpected response size or encoding")
                }
                checkpoint()
                if (offset > 0) onResume(spec, offset)
                conn.inputStream.use { input ->
                    disk { FileOutputStream(part, offset > 0) }.use { output ->
                        val buffer = ByteArray(BUFFER)
                        var lastReport = 0L
                        while (offset < endExclusive) {
                            checkpoint()
                            val n = input.read(buffer, 0, minOf(buffer.size.toLong(), endExclusive - offset).toInt())
                            if (n < 0) throw IOException("Incomplete model")
                            disk { output.write(buffer, 0, n) }
                            offset += n
                            val now = System.nanoTime()
                            if (now - lastReport > 120_000_000L || offset == endExclusive) {
                                report(offset)
                                lastReport = now
                            }
                        }
                        if (offset == spec.bytes) disk { output.fd.sync() }
                    }
                }
            } finally {
                conn.disconnect()
                active = null
            }
        }
    }

    private fun open(source: DownloadSource, spec: ModelArtifact, offset: Long): HttpURLConnection {
        var url = URL(spec.url(source))
        repeat(9) {
            checkpoint()
            if (url.protocol != "https") throw IOException("Insecure redirect")
            val conn = connect(url)
            active = conn
            var keep = false
            try {
                conn.instanceFollowRedirects = false
                conn.useCaches = false
                conn.connectTimeout = 15_000
                conn.readTimeout = 30_000
                conn.setRequestProperty("Accept-Encoding", "identity")
                if (offset > 0) conn.setRequestProperty("Range", "bytes=$offset-")
                checkpoint()
                when (conn.responseCode) {
                    301, 302, 303, 307, 308 -> {
                        val location = conn.getHeaderField("Location") ?: throw IOException("Empty redirect")
                        url = URL(url, location)
                    }
                    else -> {
                        keep = true
                        return conn
                    }
                }
            } finally {
                if (!keep) {
                    conn.disconnect()
                    active = null
                }
            }
        }
        throw IOException("Too many redirects")
    }

    private inline fun <T> disk(operation: () -> T): T = try {
        operation()
    } catch (e: Failure) {
        throw e
    } catch (_: IOException) {
        throw Failure(Problem.STORAGE)
    }

    companion object {
        private const val BUFFER = 128 * 1024
        private val CONTENT_RANGE = Regex("""bytes (\d+)-(\d+)/(\d+)""", RegexOption.IGNORE_CASE)

        fun partial(dest: File, spec: ModelArtifact) =
            File(dest.parentFile, ".${spec.name}.${spec.sha256.take(12)}.part")
    }
}
