package com.sharp.qnn.data

import java.io.File

internal enum class SetupPhase {
    CHECKING, AVAILABLE, INITIALIZING, DOWNLOADING, VERIFYING, COMPILING,
    PAUSED, STOPPING, EXISTING, COMPLETE, UNSUPPORTED, LOW_SPACE,
    NETWORK_ERROR, INTEGRITY_ERROR, FILE_CONFLICT, STORAGE_ERROR, INIT_ERROR, COMPILE_ERROR
}

internal data class SetupStatus(
    val phase: SetupPhase = SetupPhase.CHECKING,
    val arch: String? = null,
    val free: Long = 0,
    val remaining: Long = 0,
    val saved: Long = 0,
    val localFiles: Int = 0,
    val file: String = "",
    val source: DownloadSource? = null,
    val switched: Boolean = false,
    val index: Int = 0,
    val count: Int = 0,
    val done: Long = 0,
    val total: Long = 0,
    val compileStartNs: Long = 0
) {
    val hasProgress: Boolean get() = saved > 0 || localFiles > 0
    val running: Boolean get() = phase in setOf(SetupPhase.INITIALIZING, SetupPhase.DOWNLOADING,
        SetupPhase.VERIFYING, SetupPhase.COMPILING, SetupPhase.STOPPING)
}

internal data class SetupFile(val artifact: ModelArtifact, val target: File, val compiled: Boolean)

/** A snapshot taken under the pipeline lock. No Android or JNI dependency in the transfer policy. */
internal class PreparationPlan(files: List<SetupFile>) {
    private val pending = files.filterNot { it.compiled }
    private val missing = pending.filterNot { it.target.isFile }
    private val total = files.sumOf { it.artifact.bytes }
    private val missingBytes = missing.sumOf { it.artifact.bytes }
    private val localFiles = files.size - missing.size
    private val saved = missing.sumOf {
        ModelDownloader.partial(it.target, it.artifact).length().takeIf { n -> n <= it.artifact.bytes } ?: 0L
    }
    // Allow room for the per-device graphs plus fixed per-graph overhead. Actual sizes vary.
    private val required = missingBytes - saved + pending.sumOf { it.artifact.bytes + 40_000_000 } + 150_000_000

    fun check(arch: String?, free: Long): SetupStatus {
        val phase = when {
            pending.isEmpty() -> SetupPhase.EXISTING
            arch.isNullOrBlank() -> SetupPhase.UNSUPPORTED
            free < required -> SetupPhase.LOW_SPACE
            else -> SetupPhase.AVAILABLE
        }
        return SetupStatus(phase, arch, free, missingBytes - saved, saved, localFiles)
    }

    suspend fun prepare(
        status: SetupStatus,
        preferred: DownloadSource,
        worker: ModelDownloader,
        initialize: suspend () -> Unit,
        compile: suspend (SetupFile) -> Boolean,
        progress: (SetupStatus) -> Unit
    ): SetupStatus {
        if (status.phase != SetupPhase.AVAILABLE) return status
        var step = status.copy(phase = SetupPhase.INITIALIZING)
        fun report(value: SetupStatus) {
            step = value
            progress(value)
        }
        return try {
            report(step)
            // Fail before spending network traffic if the device cannot initialize QNN.
            initialize()
            var downloaded = total - missingBytes + saved
            var source = preferred
            // Check existing uncompiled imports before downloading anything else.
            val ordered = pending.sortedBy { it in missing }
            for ((i, item) in ordered.withIndex()) {
                worker.checkpoint()
                val spec = item.artifact
                val needed = item in missing
                val prefix = if (needed) ModelDownloader.partial(item.target, spec)
                    .length().takeIf { it <= spec.bytes } ?: 0 else 0
                val base = downloaded - prefix
                step = step.copy(file = spec.name, index = i + 1, count = pending.size,
                    phase = SetupPhase.VERIFYING, total = total)
                source = worker.obtain(spec, item.target, source) { update ->
                    report(step.copy(
                        phase = if (update.verifying) SetupPhase.VERIFYING else SetupPhase.DOWNLOADING,
                        source = if (needed) update.source else null,
                        switched = update.source != preferred,
                        done = if (needed) base + update.bytes else downloaded
                    ))
                }
                if (needed) downloaded = base + spec.bytes
            }

            // Never start compilation until all pending inputs match the pinned manifest.
            for ((i, item) in pending.withIndex()) {
                worker.checkpoint()
                report(step.copy(phase = SetupPhase.COMPILING, file = item.artifact.name,
                    index = i + 1, count = pending.size, source = null, compileStartNs = System.nanoTime()))
                if (!compile(item)) return step.copy(phase = SetupPhase.COMPILE_ERROR)
            }
            step.copy(phase = SetupPhase.COMPLETE)
        } catch (e: ModelDownloader.Failure) {
            step.copy(phase = when (e.problem) {
                ModelDownloader.Problem.NETWORK -> SetupPhase.NETWORK_ERROR
                ModelDownloader.Problem.INTEGRITY -> SetupPhase.INTEGRITY_ERROR
                ModelDownloader.Problem.CONFLICT -> SetupPhase.FILE_CONFLICT
                ModelDownloader.Problem.STORAGE -> SetupPhase.STORAGE_ERROR
                ModelDownloader.Problem.PAUSED -> SetupPhase.PAUSED
            })
        } catch (e: java.util.concurrent.CancellationException) {
            throw e
        } catch (_: Exception) {
            step.copy(phase = when (step.phase) {
                SetupPhase.INITIALIZING -> SetupPhase.INIT_ERROR
                SetupPhase.COMPILING -> SetupPhase.COMPILE_ERROR
                else -> SetupPhase.STORAGE_ERROR
            })
        }
    }
}
