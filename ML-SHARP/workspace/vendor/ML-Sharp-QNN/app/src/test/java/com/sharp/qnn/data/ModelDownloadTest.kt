package com.sharp.qnn.data

import com.sharp.qnn.data.LoopbackServer.Exchange as HttpExchange
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.CopyOnWriteArrayList

internal class ModelDownloadTest {
    @get:Rule val folder = TemporaryFolder()
    private val payload = ByteArray(620_173) { (it * 17 + 3).toByte() }
    private val hash = MessageDigest.getInstance("SHA-256").digest(payload).joinToString("") { "%02x".format(it) }
    private val spec = ModelArtifact("test.dlc", payload.size.toLong(), hash, "test")
    private val target get() = File(folder.root, "test.dlc")
    private val part get() = ModelDownloader.partial(target, spec)
    private val requests = CopyOnWriteArrayList<Pair<String, String?>>()
    private lateinit var local: LoopbackServer
    @Volatile private var reply: (HttpExchange) -> Unit = { it.respond(200, payload) }

    @Before fun start() {
        local = LoopbackServer {
            requests += it.path to it.range
            reply(it)
        }
    }

    @After fun stop() = local.close()

    private fun worker() = local.client()

    private fun HttpExchange.respond(status: Int, body: ByteArray) {
        sendResponseHeaders(status, body.size.toLong())
        responseBody.use { it.write(body) }
    }

    private fun HttpExchange.redirect(status: Int, location: String) {
        responseHeaders.set("Location", location)
        sendResponseHeaders(status, -1)
    }

    private fun HttpExchange.serveRange() {
        val from = requireNotNull(range).removePrefix("bytes=").removeSuffix("-").toInt()
        responseHeaders.set("Content-Range", "bytes $from-${payload.lastIndex}/${payload.size}")
        respond(206, payload.copyOfRange(from, payload.size))
    }

    private fun expect(problem: ModelDownloader.Problem, block: () -> Unit) {
        assertEquals(problem, assertThrows(ModelDownloader.Failure::class.java, block).problem)
    }

    @Test fun localeAndSavedPreferenceAreIndependent() {
        assertEquals(DownloadSource.HM, DownloadSource.fromKey(null, "CN"))
        assertEquals(DownloadSource.HG, DownloadSource.fromKey(null, "HK"))
        assertEquals(DownloadSource.HG, DownloadSource.fromKey(null, "US"))
        assertEquals(DownloadSource.HG, DownloadSource.fromKey("hg", "CN"))
        assertEquals(DownloadSource.HM, DownloadSource.fromKey("hm", "GB"))
        assertEquals(DownloadSource.HM, DownloadSource.fromKey("invalid", "cn"))
    }

    @Test fun pinnedCatalogIsCompleteAndOptionalIsSeparate() {
        assertEquals(listOf("pe.dlc", "ie.dlc", "rest_a.dlc", "rest_b.dlc", "rest_c.dlc"),
            ModelCatalog.core.map { it.name })
        assertEquals(658_635_400L, ModelCatalog.coreBytes)
        assertFalse(ModelCatalog.anyCalib in ModelCatalog.core)
        for (file in ModelCatalog.core + ModelCatalog.anyCalib) {
            assertTrue(file.sha256.matches(Regex("[0-9a-f]{64}")))
            assertTrue(file.path.contains(Regex("/resolve/[0-9a-f]{40}/")))
        }
    }

    @Test fun fullThenOfflineReuse() {
        val w = worker()
        w.obtain(spec, target, DownloadSource.HM)
        assertArrayEquals(payload, target.readBytes())
        assertFalse(part.exists())
        w.obtain(spec, target, DownloadSource.HG)
        assertEquals(1, requests.size)
        assertTrue(requests.single().first.startsWith("/hf-mirror.com/"))
    }

    @Test fun existingImportIsNotOverwrittenEvenWithSameSize() {
        val other = payload.reversedArray()
        target.writeBytes(other)
        expect(ModelDownloader.Problem.CONFLICT) { worker().obtain(spec, target, DownloadSource.HG) }
        assertArrayEquals(other, target.readBytes())
        assertTrue(requests.isEmpty())
    }

    @Test fun interruptedStreamSwitchesSourceAndResumesAtExactByte() {
        reply = {
            if (requests.size == 1) {
                it.sendResponseHeaders(200, payload.size.toLong())
                it.responseBody.write(payload, 0, 19283)
                it.responseBody.flush()
            } else it.serveRange()
        }
        val final = worker().obtain(spec, target, DownloadSource.HM)
        assertEquals(DownloadSource.HG, final)
        assertEquals("bytes=19283-", requests[1].second)
        assertArrayEquals(payload, target.readBytes())
    }

    @Test fun pauseAndRelaunchResumesWithoutExposingPartialFile() {
        val first = worker()
        expect(ModelDownloader.Problem.PAUSED) {
            first.obtain(spec, target, DownloadSource.HG) { if (it.bytes > 0) first.pause() }
        }
        assertFalse(target.exists())
        val saved = part.length()
        assertTrue(saved in 1 until spec.bytes)
        reply = { it.serveRange() }
        val offsets = mutableListOf<Long>()
        local.client { _, start -> offsets.add(start) }.obtain(spec, target, DownloadSource.HG)
        assertEquals(listOf(saved), offsets)
        assertEquals("bytes=$saved-", requests[1].second)
        assertArrayEquals(payload, target.readBytes())
        assertFalse(part.exists())
    }

    @Test fun fullResponseToRangeRestartsWithoutAppending() {
        part.writeBytes(payload.copyOf(281))
        local.client { _, _ -> fail("HTTP 200 must not acknowledge a resume") }.obtain(spec, target, DownloadSource.HG)
        assertEquals("bytes=281-", requests.single().second)
        assertArrayEquals(payload, target.readBytes())
    }

    @Test fun unsatisfiableRangeTriggersOneFreshRequest() {
        part.writeBytes(payload.copyOf(421))
        reply = {
            if (requests.size == 1) it.sendResponseHeaders(416, -1)
            else it.respond(200, payload)
        }
        worker().obtain(spec, target, DownloadSource.HG)
        assertEquals(listOf("bytes=421-", null), requests.map { it.second })
        assertArrayEquals(payload, target.readBytes())
    }

    @Test fun redirectChainRetainsRangeAcrossHosts() {
        part.writeBytes(payload.copyOf(37))
        reply = {
            when (requests.size) {
                1 -> it.redirect(308, "/new-location")
                2 -> it.redirect(302, "https://cdn.example.org/asset?signature=hidden")
                else -> it.serveRange()
            }
        }
        worker().obtain(spec, target, DownloadSource.HM)
        assertEquals(3, requests.size)
        assertTrue(requests.all { it.second == "bytes=37-" })
        assertArrayEquals(payload, target.readBytes())
    }

    @Test fun insecureRedirectFailsClosed() {
        reply = { it.redirect(302, "http://cdn.example.org/file") }
        expect(ModelDownloader.Problem.NETWORK) { worker().obtain(spec, target, DownloadSource.HG) }
        assertEquals(2, requests.size)
        assertFalse(target.exists())
    }

    @Test fun corruptFirstHostCanBeReplacedByVerifiedSecondHost() {
        reply = { it.respond(200, if (requests.size == 1) payload.reversedArray() else payload) }
        assertEquals(DownloadSource.HM, worker().obtain(spec, target, DownloadSource.HG))
        assertArrayEquals(payload, target.readBytes())
    }

    @Test fun corruptBothHostsNeverInstalls() {
        reply = { it.respond(200, payload.reversedArray()) }
        expect(ModelDownloader.Problem.INTEGRITY) { worker().obtain(spec, target, DownloadSource.HG) }
        assertFalse(target.exists())
        assertFalse(part.exists())
    }

    @Test fun wrongRangeDoesNotDamagePreviousPrefix() {
        val prefix = payload.copyOf(343)
        part.writeBytes(prefix)
        reply = {
            it.responseHeaders.set("Content-Range", "bytes 100-199/${payload.size}")
            it.respond(206, payload.copyOfRange(100, 200))
        }
        expect(ModelDownloader.Problem.NETWORK) { worker().obtain(spec, target, DownloadSource.HM) }
        assertArrayEquals(prefix, part.readBytes())
        assertFalse(target.exists())
    }

    @Test fun networkErrorKeepsPartialAndDoesNotLeakAddress() {
        part.writeBytes(payload.copyOf(800))
        reply = { it.sendResponseHeaders(503, -1) }
        val error = assertThrows(ModelDownloader.Failure::class.java) {
            worker().obtain(spec, target, DownloadSource.HG)
        }
        assertEquals("NETWORK", error.message)
        assertFalse(target.exists())
        assertEquals(800L, part.length())
        assertEquals(2, requests.size)
    }

    @Test fun crashAfterLastByteNeedsNoNetwork() {
        part.writeBytes(payload)
        worker().obtain(spec, target, DownloadSource.HG)
        assertTrue(requests.isEmpty())
        assertArrayEquals(payload, target.readBytes())
        assertFalse(part.exists())
    }

    @Test fun refusesAnHtmlBodyAndTruncatedContentLength() {
        reply = { it.respond(200, "<html>no file</html>".toByteArray()) }
        expect(ModelDownloader.Problem.NETWORK) { worker().obtain(spec, target, DownloadSource.HG) }
        assertFalse(target.exists())
        assertFalse(part.exists())
    }
}
