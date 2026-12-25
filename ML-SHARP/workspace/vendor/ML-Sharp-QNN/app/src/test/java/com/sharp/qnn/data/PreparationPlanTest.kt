package com.sharp.qnn.data

import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.io.IOException
import java.security.MessageDigest

internal class PreparationPlanTest {
    @get:Rule val folder = TemporaryFolder()

    private val payload = "verified model bytes".toByteArray()
    private val hash = MessageDigest.getInstance("SHA-256").digest(payload).joinToString("") { "%02x".format(it) }

    private fun files() = ModelCatalog.core.map {
        SetupFile(it.copy(bytes = payload.size.toLong(), sha256 = hash), File(folder.root, it.name), false)
    }
    private fun offline() = ModelDownloader { error("No HTTP requests expected") }
    private fun PreparationPlan.supported() = check("V79", 5_000_000_000L)

    @Test fun noHtpOrLowStorageCannotStart() = runBlocking {
        val plan = PreparationPlan(files())
        for ((input, expected) in listOf(
            plan.check(null, Long.MAX_VALUE) to SetupPhase.UNSUPPORTED,
            plan.check("", Long.MAX_VALUE) to SetupPhase.UNSUPPORTED,
            plan.check("V73", 512L) to SetupPhase.LOW_SPACE
        )) {
            val result = plan.prepare(input, DownloadSource.HM, offline(), { fail() }, { fail(); false }, { fail() })
            assertEquals(expected, result.phase)
        }
    }

    @Test fun completeInstallationRequestsNothingAndDoesNotRecompile() = runBlocking {
        val plan = PreparationPlan(files().map { it.copy(compiled = true) })
        val result = plan.prepare(plan.check(null, 0L), DownloadSource.HM, offline(), { fail() }, { fail(); false }, { fail() })
        assertEquals(SetupPhase.EXISTING, result.phase)
        assertEquals(0, result.remaining)
    }

    @Test fun initFailureHappensBeforeNetworkOrCompile() = runBlocking {
        val plan = PreparationPlan(files())
        val result = plan.prepare(plan.supported(), DownloadSource.HM, offline(), { throw IOException("init") },
            { fail(); false }, {})
        assertEquals(SetupPhase.INIT_ERROR, result.phase)
    }

    @Test fun localImportsAreVerifiedAndConflictStopsBeforeNetwork() = runBlocking {
        val slots = files()
        val custom = slots.last().target
        custom.writeText("other precision")
        val plan = PreparationPlan(slots)
        val result = plan.prepare(plan.supported(), DownloadSource.HM, offline(), {}, { fail(); false }, {})
        assertEquals(SetupPhase.FILE_CONFLICT, result.phase)
        assertEquals("rest_c.dlc", result.file)
        assertEquals("other precision", custom.readText())
    }

    @Test fun compileFailureRetriesOnlyOutstandingFilesWithoutNetwork() = runBlocking {
        val slots = files()
        slots.forEach { it.target.writeBytes(payload) }
        val compiled = mutableListOf<String>()
        val plan = PreparationPlan(slots)
        val result = plan.prepare(plan.supported(), DownloadSource.HG, offline(), {}, {
            if (compiled.size == 2) false else compiled.add(it.artifact.name)
        }, {})
        assertEquals(SetupPhase.COMPILE_ERROR, result.phase)
        assertEquals("rest_a.dlc", result.file)
        val retry = PreparationPlan(slots.map { it.copy(compiled = it.artifact.name in compiled) })
        val retried = retry.prepare(retry.supported(), DownloadSource.HG, offline(), {}, {
            compiled.add(it.artifact.name)
        }, {})
        assertEquals(SetupPhase.COMPLETE, retried.phase)
        assertEquals(slots.map { it.artifact.name }, compiled)
    }

    @Test fun resumeBetweenFilesKeepsFullProgressAndLocalCount() = runBlocking {
        val slots = files()
        slots.take(2).forEach { it.target.writeBytes(payload) }
        val plan = PreparationPlan(slots)
        val status = plan.supported()
        assertEquals(2, status.localFiles)
        assertTrue(status.hasProgress)
        assertEquals(0L, status.saved)
        assertEquals(payload.size * 3L, status.remaining)
        val updates = mutableListOf<SetupStatus>()
        LoopbackServer {
            it.sendResponseHeaders(200, payload.size.toLong())
            it.responseBody.write(payload)
        }.use { local ->
            val result = plan.prepare(status, DownloadSource.HG, local.client(), {}, { true }) { updates.add(it) }
            assertEquals(SetupPhase.COMPLETE, result.phase)
        }
        val resumed = updates.first { it.phase == SetupPhase.DOWNLOADING }
        assertEquals(3, resumed.index)
        assertEquals(2L * payload.size, resumed.done)
        assertEquals(5L * payload.size, resumed.total)
    }

    @Test fun checksumFailureOnLastFilePreventsAnyCompilation() = runBlocking {
        val slots = files()
        val plan = PreparationPlan(slots)
        LoopbackServer { request ->
            request.sendResponseHeaders(200, payload.size.toLong())
            request.responseBody.write(if (request.path.endsWith("rest_c.dlc")) payload.reversedArray() else payload)
        }.use { local ->
            val result = plan.prepare(plan.supported(), DownloadSource.HM, local.client(), {}, { fail(); false }, {})
            assertEquals(SetupPhase.INTEGRITY_ERROR, result.phase)
            assertEquals(4, slots.count { it.target.exists() })
        }
    }

    @Test fun fallbackContinuesOnWorkingHostAndReportsProgress() = runBlocking {
        val slots = files()
        val plan = PreparationPlan(slots)
        val reports = mutableListOf<SetupStatus>()
        val calls = mutableListOf<String>()
        LoopbackServer { request ->
            synchronized(calls) { calls.add(request.path) }
            if (request.path.startsWith("/huggingface.co")) request.sendResponseHeaders(503, -1)
            else {
                request.sendResponseHeaders(200, payload.size.toLong())
                request.responseBody.write(payload)
            }
        }.use { local ->
            val result = plan.prepare(plan.supported(), DownloadSource.HG, local.client(), {}, { true }, { reports.add(it) })
            assertEquals(SetupPhase.COMPLETE, result.phase)
            assertTrue(reports.any { it.switched && it.phase == SetupPhase.DOWNLOADING })
            assertEquals(6, calls.size)
            assertEquals(1, calls.count { it.startsWith("/huggingface.co") })
            val verified = reports.filter { it.phase == SetupPhase.VERIFYING }
            assertEquals(5, verified.size)
            assertEquals(verified.last().total, verified.last().done)
            assertEquals(5, reports.count { it.phase == SetupPhase.COMPILING })
            assertTrue(reports.indexOfLast { it.phase == SetupPhase.VERIFYING } <
                reports.indexOfFirst { it.phase == SetupPhase.COMPILING })
        }
    }

    @Test fun realW8A16FilesResumeAfterRestartAndPassAllFiveHashes() = runBlocking {
        // Optional local fixture. No model or private path is in the repository.
        val directory = System.getenv("NRK_W8A16_TEST_DIR")
        assumeTrue("Set NRK_W8A16_TEST_DIR to run the 659 MB loopback check", !directory.isNullOrEmpty())
        val source = File(requireNotNull(directory))
        val slots = ModelCatalog.core.map { SetupFile(it, File(folder.root, it.name), false) }
        var transferred = 0L
        val compiled = mutableListOf<String>()
        LoopbackServer { request ->
            val part = ModelCatalog.core.single { request.path.endsWith("/" + it.name) }
            val from = request.range?.removePrefix("bytes=")?.removeSuffix("-")?.toLong() ?: 0
            if (from > 0) request.responseHeaders["Content-Range"] = "bytes $from-${part.bytes - 1}/${part.bytes}"
            request.sendResponseHeaders(if (from == 0L) 200 else 206, part.bytes - from)
            File(source, part.name).inputStream().use { stream ->
                stream.channel.position(from)
                stream.copyTo(request.responseBody, 128 * 1024)
            }
        }.use { local ->
            val first = local.client()
            val plan = PreparationPlan(slots)
            val aborted = plan.prepare(plan.supported(), DownloadSource.HG, first, {}, { fail(); false }) {
                if (it.phase == SetupPhase.DOWNLOADING && it.done >= 8_000_000L) first.pause()
            }
            assertEquals(SetupPhase.PAUSED, aborted.phase)
            assertFalse(slots.first().target.exists())
            val retry = PreparationPlan(slots)
            assertTrue(retry.supported().saved > 0)
            val result = retry.prepare(retry.supported(), DownloadSource.HM, local.client(), {}, {
                // On the JVM this records a request, never simulates the Qualcomm compiler itself.
                compiled.add(it.artifact.name)
            }) { status -> transferred = maxOf(status.done, transferred) }
            assertEquals(SetupPhase.COMPLETE, result.phase)
        }
        assertEquals(ModelCatalog.coreBytes, transferred)
        assertEquals(ModelCatalog.core.map { it.name }, compiled)
        assertEquals(ModelCatalog.coreBytes, slots.sumOf { it.target.length() })
        assertEquals(5, folder.root.listFiles()!!.size)
    }
}
