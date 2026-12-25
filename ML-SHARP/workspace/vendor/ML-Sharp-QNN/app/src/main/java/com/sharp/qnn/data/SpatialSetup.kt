package com.sharp.qnn.data

import android.os.StatFs
import com.sharp.qnn.pipeline.PipelineManager
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.File
import java.util.concurrent.atomic.AtomicReference

/** Application scoped. Home and Models observe one task and share the same pause/retry actions. */
internal class SpatialSetup(
    private val scope: CoroutineScope,
    private val store: ModelStore,
    private val settings: SettingsRepository,
    private val runtime: PipelineManager
) {
    private val _state = MutableStateFlow(SetupStatus())
    val state = _state.asStateFlow()
    private val current = AtomicReference<ModelDownloader?>(null)
    private var inventory: List<ModelEntry?>? = null

    init {
        scope.launch {
            store.awaitInitialScan()
            store.models.map { entries -> ModelType.coreTypes.map { entries[it] } }
                .distinctUntilChanged().collect {
                    if (current.get() == null) run(checkOnly = true, auto = true)
                }
        }
    }

    fun checkAgain() = run(checkOnly = true)
    fun start() = run(checkOnly = false)

    fun pause() {
        val worker = current.get() ?: return
        if (state.value.phase !in setOf(SetupPhase.DOWNLOADING, SetupPhase.VERIFYING)) return
        worker.pause()
        _state.update { if (it.running) it.copy(phase = SetupPhase.STOPPING) else it }
        scope.launch { worker.disconnect() }
    }

    private fun snapshot() = ModelType.coreTypes.map { store.getModel(it) }

    // Count only free blocks. Preparing models must not require eviction of other apps' caches.
    private fun availableBytes() = StatFs(store.dlcDir().absolutePath).availableBytes

    private fun plan(): PreparationPlan {
        val directory = store.dlcDir()
        return PreparationPlan(ModelCatalog.core.map { spec ->
            val type = requireNotNull(ModelType.fromCode(spec.name.removeSuffix(".dlc")))
            val entry = store.getModel(type)
            val ready = entry?.status == ModelStatus.COMPILED &&
                entry.runtimeBinPath?.let { File(it).isFile && File(it).length() > 0 } == true
            val file = if (entry?.format == ModelFormat.DLC) File(entry.sourcePath) else File(directory, spec.name)
            SetupFile(spec, file, ready)
        })
    }

    private fun run(checkOnly: Boolean, auto: Boolean = false) {
        val worker = ModelDownloader(onResume = { artifact, offset ->
            android.util.Log.i("SpatialSetup", "HTTP 206 ${artifact.name} from byte $offset")
        })
        if (!current.compareAndSet(null, worker)) return
        scope.launch {
            try {
                store.awaitInitialScan()
                runtime.withModelAccess {
                    if (auto && inventory == snapshot()) return@withModelAccess
                    _state.value = SetupStatus()
                    if (!auto) store.scanModelDirectory()
                    val existing = snapshot()
                    inventory = existing
                    if (runtime.hasOrtModels() || existing.all { it?.status == ModelStatus.COMPILED }) {
                        _state.value = SetupStatus(SetupPhase.EXISTING)
                        return@withModelAccess
                    }
                    val pending = plan()
                    val status = pending.check(runtime.supportedHtp(), availableBytes())
                    if (checkOnly || status.phase != SetupPhase.AVAILABLE) {
                        _state.value = status
                        return@withModelAccess
                    }
                    var scanned = false
                    val result = pending.prepare(
                        status, settings.settingsFlow.first().downloadSource, worker,
                        initialize = { runtime.ensureQnnInitialized() },
                        compile = { item ->
                            if (!scanned) {
                                store.scanModelDirectory()
                                scanned = true
                            }
                            val type = requireNotNull(ModelType.fromCode(item.artifact.name.removeSuffix(".dlc")))
                            // Compile exactly the file that passed verification, never an unrelated import.
                            val entry = store.getModel(type)
                            entry?.sourcePath == item.target.absolutePath &&
                                entry.format == ModelFormat.DLC && store.compileModel(type).isSuccess
                        },
                        progress = { next ->
                            _state.update { previous -> if (previous.phase == SetupPhase.STOPPING) previous else next }
                        }
                    )
                    store.scanModelDirectory()
                    inventory = snapshot()
                    val disk = plan().check(status.arch, availableBytes())
                    _state.value = when {
                        result.phase == SetupPhase.COMPLETE && disk.phase != SetupPhase.EXISTING ->
                            result.copy(phase = SetupPhase.COMPILE_ERROR)
                        else -> result.copy(free = disk.free, remaining = disk.remaining, saved = disk.saved,
                            localFiles = disk.localFiles)
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                _state.value = SetupStatus(SetupPhase.STORAGE_ERROR)
            } finally {
                current.compareAndSet(worker, null)
            }
        }
    }
}
