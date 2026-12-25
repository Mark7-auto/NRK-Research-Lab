package com.sharp.qnn.ui.models

import android.app.Application
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Build
import androidx.compose.material.icons.filled.Cancel
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.UploadFile
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.collectAsState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import com.sharp.qnn.R
import com.sharp.qnn.SHARPApplication
import com.sharp.qnn.data.ModelEntry
import com.sharp.qnn.data.ModelFormat
import com.sharp.qnn.data.ModelStatus
import com.sharp.qnn.data.ModelType
import com.sharp.qnn.data.ModelDownloader
import com.sharp.qnn.data.ModelCatalog
import com.sharp.qnn.ui.components.SetupCard
import com.sharp.qnn.util.FileUtil.formatFileSize
import com.sharp.qnn.util.LocaleUtil
import com.sharp.qnn.util.MsgKey
import com.sharp.qnn.util.i18nMessage
import com.sharp.qnn.util.resolveMessage
import com.sharp.qnn.ui.theme.Spacing
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/**
 * 模型管理 ViewModel。
 * Model management view model.
 */
class ModelsViewModel(app: Application) : AndroidViewModel(app) {
    private val sharpApp = app as SHARPApplication

    val models = sharpApp.modelStore.models
    internal val setup = sharpApp.spatialSetup
    val managing = sharpApp.pipelineManager.managingModels
    val pipeline = sharpApp.pipelineManager.state
    val settings = sharpApp.settingsRepository.settingsFlow

    private val _busy = androidx.compose.runtime.mutableStateOf<ModelType?>(null)
    val busy: androidx.compose.runtime.State<ModelType?> = _busy

    private val _message = androidx.compose.runtime.mutableStateOf<String?>(null)
    val message: androidx.compose.runtime.State<String?> = _message

    // ====== Model download state ======
    data class DownloadProgress(
        val fileName: String,
        val downloadedBytes: Long,
        val totalBytes: Long
    )

    // ====== AnyCalib download state ======
    private val _acDownloadProgress = androidx.compose.runtime.mutableStateOf<DownloadProgress?>(null)
    val acDownloadProgress: androidx.compose.runtime.State<DownloadProgress?> = _acDownloadProgress

    private val _acDownloading = androidx.compose.runtime.mutableStateOf(false)
    val acDownloading: androidx.compose.runtime.State<Boolean> = _acDownloading

    // ====== Compile-All state ======
    data class CompileAllState(
        val running: Boolean = false,
        val currentModel: ModelType? = null,
        val currentIndex: Int = 0,
        val totalCount: Int = 0,
        val successCount: Int = 0,
        val failCount: Int = 0
    )

    private val _compileAllState = androidx.compose.runtime.mutableStateOf(CompileAllState())
    val compileAllState: androidx.compose.runtime.State<CompileAllState> = _compileAllState

    private val _compileAllCancelled = java.util.concurrent.atomic.AtomicBoolean(false)

    private var optionalWorker: ModelDownloader? = null

    private fun manage(action: suspend () -> Unit) {
        viewModelScope.launch { sharpApp.pipelineManager.withModelAccess(action) }
    }

    fun startAnyCalibDownload() {
        if (_acDownloading.value) return
        val worker = ModelDownloader()
        optionalWorker = worker
        _acDownloading.value = true
        val spec = ModelCatalog.anyCalib
        _acDownloadProgress.value = DownloadProgress(spec.name, 0, spec.bytes)
        manage {
            try {
                val source = settings.first().downloadSource
                withContext(Dispatchers.IO) {
                    val file = File(sharpApp.modelStore.dlcDir(), spec.name)
                    worker.obtain(spec, file, source) { update ->
                        _acDownloadProgress.value = DownloadProgress(spec.name, update.bytes, spec.bytes)
                    }
                    sharpApp.modelStore.scanModelDirectory()
                }
                _message.value = MsgKey.k(MsgKey.MSG_AC_DOWNLOAD_OK)
            } catch (e: ModelDownloader.Failure) {
                if (e.problem != ModelDownloader.Problem.PAUSED) {
                    val reason = when (e.problem) {
                        ModelDownloader.Problem.INTEGRITY -> R.string.setup_integrity
                        ModelDownloader.Problem.CONFLICT -> R.string.setup_conflict
                        ModelDownloader.Problem.STORAGE -> R.string.setup_storage
                        else -> R.string.setup_network
                    }
                    _message.value = localeCtx().getString(reason)
                }
            } catch (e: java.io.IOException) {
                _message.value = localeCtx().getString(R.string.setup_storage)
            } finally {
                _acDownloading.value = false
                _acDownloadProgress.value = null
                optionalWorker = null
            }
        }
    }

    fun cancelAnyCalibDownload() {
        val worker = optionalWorker ?: return
        worker.pause()
        viewModelScope.launch(Dispatchers.IO) { worker.disconnect() }
    }

    /**
     * 一键编译所有未编译的 DLC 模型 (从上到下顺序)。
     * Compile all uncompiled DLC models sequentially (top to bottom order).
     */
    fun startCompileAll() {
        if (_compileAllState.value.running) return
        _compileAllCancelled.set(false)

        manage {
            val allTypes = ModelType.coreTypes + if (models.value[ModelType.ANYCALIB] != null) listOf(ModelType.ANYCALIB) else emptyList()
            val toCompile = allTypes.filter { type ->
                val entry = models.value[type]
                entry != null && entry.format == ModelFormat.DLC && entry.status == ModelStatus.UNCOMPILED
            }
            if (toCompile.isEmpty()) {
                _compileAllState.value = CompileAllState()
                _message.value = MsgKey.k(MsgKey.MSG_COMPILE_ALL_NONE)
                return@manage
            }

            _compileAllState.value = CompileAllState(running = true, totalCount = toCompile.size)
            var successCount = 0
            var failCount = 0

            for ((index, type) in toCompile.withIndex()) {
                if (_compileAllCancelled.get()) break

                _compileAllState.value = CompileAllState(
                    running = true,
                    currentModel = type,
                    currentIndex = index,
                    totalCount = toCompile.size,
                    successCount = successCount,
                    failCount = failCount
                )

                val result = withContext(Dispatchers.IO) {
                    val initResult = kotlin.runCatching { sharpApp.pipelineManager.ensureQnnInitialized() }
                    if (initResult.isFailure) {
                        Result.failure(initResult.exceptionOrNull() ?: RuntimeException(MsgKey.ERR_QNN_INIT_DEFAULT))
                    } else {
                        sharpApp.modelStore.compileModel(type)
                    }
                }

                if (_compileAllCancelled.get()) {
                    sharpApp.modelStore.cancelCompile(type)
                    break
                }

                if (result.isSuccess) {
                    successCount++
                } else {
                    failCount++
                }
            }

            val finalState = CompileAllState(
                running = false,
                successCount = successCount,
                failCount = failCount,
                totalCount = toCompile.size
            )
            _compileAllState.value = finalState
            _message.value = MsgKey.k(
                MsgKey.MSG_COMPILE_ALL_DONE,
                successCount.toString(),
                failCount.toString()
            )
        }
    }

    /**
     * 取消一键编译。
     * Cancel the compile-all operation.
     */
    fun cancelCompileAll() {
        _compileAllCancelled.set(true)
        _compileAllState.value.currentModel?.let { sharpApp.modelStore.cancelCompile(it) }
    }

    // Locale-wrapped context for the current language (message-key arguments)
    private suspend fun localeCtx() =
        LocaleUtil.wrap(sharpApp, sharpApp.settingsRepository.settingsFlow.first().language)

    /** Localized model name (embedded into message-key arguments) */
    private suspend fun modelName(type: ModelType): String =
        LocaleUtil.modelName(localeCtx(), type)

    /** Exception → localized error text (the exception message may itself be a key) */
    private suspend fun errorText(e: Throwable?): String =
        resolveMessage(localeCtx(), e?.message ?: "")

    fun importModel(type: ModelType, uri: Uri) {
        _busy.value = type
        manage {
            // File copy + JNI are blocking IO and must not run on the main thread
            val result = withContext(Dispatchers.IO) { sharpApp.modelStore.importModel(type, uri) }
            _message.value = if (result.isSuccess) MsgKey.k(MsgKey.MSG_IMPORT_OK, modelName(type))
            else MsgKey.k(MsgKey.ERR_IMPORT_FAIL, errorText(result.exceptionOrNull()))
            _busy.value = null
        }
    }

    fun compileModel(type: ModelType) {
        _busy.value = type
        manage {
            // nativeInit / compileDlc are blocking JNI calls (compilation can take tens of seconds); must run on the IO thread
            val result = withContext(Dispatchers.IO) {
                val initResult = kotlin.runCatching { sharpApp.pipelineManager.ensureQnnInitialized() }
                if (initResult.isFailure) {
                    Result.failure(initResult.exceptionOrNull() ?: RuntimeException(MsgKey.ERR_QNN_INIT_DEFAULT))
                } else {
                    sharpApp.modelStore.compileModel(type)
                }
            }
            _message.value = if (result.isSuccess) MsgKey.k(MsgKey.MSG_COMPILE_OK, modelName(type))
            else MsgKey.k(MsgKey.ERR_COMPILE_FAIL, errorText(result.exceptionOrNull()))
            _busy.value = null
        }
    }

    /** Cancels compilation: asks native to abort and discards the in-progress result. */
    fun cancelCompile(type: ModelType) {
        sharpApp.modelStore.cancelCompile(type)
    }

    fun removeModel(type: ModelType) {
        _busy.value = type
        manage {
            val result = withContext(Dispatchers.IO) { sharpApp.modelStore.removeModel(type) }
            _message.value = if (result.isSuccess) MsgKey.k(MsgKey.MSG_REMOVE_OK, modelName(type))
            else MsgKey.k(MsgKey.ERR_REMOVE_FAIL, errorText(result.exceptionOrNull()))
            _busy.value = null
        }
    }

    fun clearMessage() { _message.value = null }

    /** Re-scans the model directory (called on entry); the directory is the source of truth. */
    fun scanModels() {
        viewModelScope.launch(Dispatchers.IO) { sharpApp.modelStore.scanModelDirectory() }
    }
}

@Composable
fun ModelsScreen(
    vm: ModelsViewModel = viewModel(),
    snackbarHostState: SnackbarHostState = androidx.compose.runtime.remember { SnackbarHostState() }
) {
    val models by vm.models.collectAsState()
    val busy by vm.busy
    val message by vm.message
    val setup by vm.setup.state.collectAsState()
    val managing by vm.managing.collectAsState()
    val pipeline by vm.pipeline.collectAsState()
    val settings by vm.settings.collectAsState(initial = com.sharp.qnn.data.SettingsRepository.DEFAULTS)
    val locked = managing || pipeline.isRunning
    val acDownloadProgress by vm.acDownloadProgress
    val acDownloading by vm.acDownloading
    val compileAllState by vm.compileAllState
    val context = LocalContext.current

    // Re-scan the directory on every visit; the directory is the source of truth (.bin/.dlc auto-detected)
    LaunchedEffect(Unit) { vm.scanModels() }

    // Import/compile/remove result -> snackbar (short duration so it does not linger; keys resolved in the current language)
    LaunchedEffect(message) {
        message?.let { msg ->
            snackbarHostState.showSnackbar(resolveMessage(context, msg), duration = SnackbarDuration.Short)
            vm.clearMessage()
        }
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize().padding(Spacing.lg),
        verticalArrangement = Arrangement.spacedBy(Spacing.md)
    ) {
        item(key = "setup") {
            SetupCard(setup, settings.downloadSource, locked, vm.setup, showReady = true)
        }
        if (setup.running) return@LazyColumn

        // Manual controls remain available for local .bin / .dlc imports and optional models.
        val anycalibPresent = models[ModelType.ANYCALIB]?.let { it.status != ModelStatus.NOT_IMPORTED } ?: false
        val hasAnyUncompiled = models.values.any { it.format == ModelFormat.DLC && it.status == ModelStatus.UNCOMPILED }
        val uncompiledCount = models.values.count { it.format == ModelFormat.DLC && it.status == ModelStatus.UNCOMPILED }

        if (hasAnyUncompiled || compileAllState.running) item {
            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(
                    containerColor = if (compileAllState.running)
                        MaterialTheme.colorScheme.primaryContainer
                    else
                        MaterialTheme.colorScheme.surfaceContainerLow
                )
            ) {
                Column(
                    modifier = Modifier.fillMaxWidth().padding(Spacing.lg),
                    verticalArrangement = Arrangement.spacedBy(Spacing.sm)
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = stringResource(R.string.models_compile_all_title),
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.SemiBold
                            )
                            Text(
                                text = if (compileAllState.running)
                                    stringResource(
                                        R.string.models_compile_all_progress,
                                        compileAllState.currentIndex + 1,
                                        compileAllState.totalCount,
                                        compileAllState.currentModel?.let { stringResource(it.nameRes) } ?: ""
                                    )
                                else
                                    stringResource(R.string.models_compile_all_desc, uncompiledCount),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }

                    if (compileAllState.running) {
                        val rawProgress = if (compileAllState.totalCount > 0)
                            compileAllState.currentIndex.toFloat() / compileAllState.totalCount
                        else 0f
                        val animatedProgress by animateFloatAsState(
                            targetValue = rawProgress,
                            animationSpec = spring(dampingRatio = 0.6f, stiffness = 100f),
                            label = "compileAllProgress"
                        )
                        LinearProgressIndicator(
                            progress = { animatedProgress },
                            modifier = Modifier.fillMaxWidth()
                        )
                        Button(
                            onClick = { vm.cancelCompileAll() },
                            modifier = Modifier.fillMaxWidth(),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = MaterialTheme.colorScheme.errorContainer,
                                contentColor = MaterialTheme.colorScheme.onErrorContainer
                            )
                        ) {
                            Icon(Icons.Filled.Cancel, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.size(Spacing.sm))
                            Text(stringResource(R.string.models_download_cancel))
                        }
                    } else {
                        Button(
                            onClick = { vm.startCompileAll() },
                            modifier = Modifier.fillMaxWidth(),
                            enabled = hasAnyUncompiled && !locked
                        ) {
                            Icon(Icons.Filled.PlayArrow, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.size(Spacing.sm))
                            Text(stringResource(R.string.models_compile_all_btn))
                        }
                    }
                }
            }
        }

        item {
            Text(stringResource(R.string.models_subtitle), style = MaterialTheme.typography.titleMedium)
        }

        // Any model compiling? (while compiling, other compile buttons are disabled so only one compile runs at a time)
        val anyCompiling = models.values.any { it.status == ModelStatus.COMPILING }

        items(ModelType.coreTypes) { type ->
            ModelSlotCard(
                type = type,
                entry = models[type],
                isBusy = busy == type,
                locked = locked,
                compileLocked = anyCompiling && models[type]?.status != ModelStatus.COMPILING,
                onImport = { uri -> vm.importModel(type, uri) },
                onCompile = { vm.compileModel(type) },
                onCancelCompile = { vm.cancelCompile(type) },
                onRemove = { vm.removeModel(type) }
            )
        }

        // Extension models section
        val extTypes = ModelType.extTypes
        if (extTypes.isNotEmpty()) {
            item {
                Spacer(Modifier.size(Spacing.sm))
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.tertiaryContainer.copy(alpha = 0.4f)
                    )
                ) {
                    Column(
                        modifier = Modifier.padding(Spacing.lg),
                        verticalArrangement = Arrangement.spacedBy(Spacing.xs)
                    ) {
                        Text(
                            text = stringResource(R.string.models_extension_title),
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.onTertiaryContainer
                        )
                        Text(
                            text = stringResource(R.string.models_extension_desc),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onTertiaryContainer.copy(alpha = 0.7f)
                        )
                    }
                }
            }

            // ====== AnyCalib download card ======
            item {
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surfaceContainerLow
                    )
                ) {
                    Column(
                        modifier = Modifier.fillMaxWidth().padding(Spacing.lg),
                        verticalArrangement = Arrangement.spacedBy(Spacing.sm)
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = stringResource(R.string.models_ac_download_title),
                                    style = MaterialTheme.typography.titleMedium,
                                    fontWeight = FontWeight.SemiBold
                                )
                                Text(
                                    text = stringResource(R.string.models_ac_download_desc),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                        }

                        if (acDownloading) {
                            acDownloadProgress?.let { dp ->
                                if (dp.totalBytes > 0L) {
                                    val rawProgress = dp.downloadedBytes.toFloat() / dp.totalBytes
                                    val animatedProgress by animateFloatAsState(
                                        targetValue = rawProgress,
                                        animationSpec = spring(dampingRatio = 0.6f, stiffness = 100f),
                                        label = "acDownloadProgress"
                                    )
                                    Text(
                                        text = stringResource(R.string.models_ac_download_downloading),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.primary
                                    )
                                    LinearProgressIndicator(
                                        progress = { animatedProgress },
                                        modifier = Modifier.fillMaxWidth()
                                    )
                                } else {
                                    Text(
                                        text = stringResource(R.string.models_download_preparing),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.primary
                                    )
                                    LinearProgressIndicator(
                                        modifier = Modifier.fillMaxWidth()
                                    )
                                }
                            }

                            Button(
                                onClick = { vm.cancelAnyCalibDownload() },
                                modifier = Modifier.fillMaxWidth(),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = MaterialTheme.colorScheme.errorContainer,
                                    contentColor = MaterialTheme.colorScheme.onErrorContainer
                                )
                            ) {
                                Icon(Icons.Filled.Cancel, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.size(Spacing.sm))
                                Text(stringResource(R.string.models_download_cancel))
                            }
                        } else {
                            Button(
                                onClick = { vm.startAnyCalibDownload() },
                                modifier = Modifier.fillMaxWidth(),
                                enabled = !anycalibPresent && !locked
                            ) {
                                Icon(Icons.Filled.Download, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.size(Spacing.sm))
                                Text(stringResource(R.string.models_ac_download_btn))
                            }
                        }
                    }
                }
            }

            items(extTypes) { type ->
                ModelSlotCard(
                    type = type,
                    entry = models[type],
                    isBusy = busy == type,
                    locked = locked,
                    compileLocked = anyCompiling && models[type]?.status != ModelStatus.COMPILING,
                    onImport = { uri -> vm.importModel(type, uri) },
                    onCompile = { vm.compileModel(type) },
                    onCancelCompile = { vm.cancelCompile(type) },
                    onRemove = { vm.removeModel(type) }
                )
            }
        }
    }
}

/** A single model slot card. */
@Composable
private fun ModelSlotCard(
    type: ModelType,
    entry: ModelEntry?,
    isBusy: Boolean,
    locked: Boolean,
    compileLocked: Boolean,
    onImport: (Uri) -> Unit,
    onCompile: () -> Unit,
    onCancelCompile: () -> Unit,
    onRemove: () -> Unit
) {
    // File picker (.bin / .dlc)
    val filePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.GetContent()
    ) { uri ->
        if (uri != null) onImport(uri)
    }

    val status = entry?.status ?: ModelStatus.NOT_IMPORTED
    val isCompiling = status == ModelStatus.COMPILING

    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainerLow
        )
    ) {
        Column(modifier = Modifier.padding(Spacing.lg), verticalArrangement = Arrangement.spacedBy(Spacing.sm)) {
            // Title row: type + status chip
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = stringResource(type.nameRes),
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.weight(1f)
                )
                StatusChip(status = status)
            }

            // Details
            if (entry != null) {
                InfoLine(stringResource(R.string.models_file_name), entry.sourceName)
                InfoLine(stringResource(R.string.models_format), entry.format.name)
                InfoLine(stringResource(R.string.models_size), formatFileSize(entry.fileSize))
                entry.compiledBinPath?.let { InfoLine(stringResource(R.string.models_artifact), File(it).name) }
            } else {
                Text(
                    text = stringResource(R.string.models_not_imported_hint),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            // Compiling: progress hints + cancel button
            if (isCompiling) {
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.primaryContainer
                    ),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(
                        modifier = Modifier.padding(Spacing.md),
                        verticalArrangement = Arrangement.spacedBy(Spacing.sm)
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(20.dp),
                                strokeWidth = 2.dp,
                                color = MaterialTheme.colorScheme.primary
                            )
                            Spacer(Modifier.size(Spacing.sm))
                            Text(
                                text = stringResource(R.string.models_compiling),
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.Medium,
                                color = MaterialTheme.colorScheme.onPrimaryContainer,
                                modifier = Modifier.weight(1f)
                            )
                        }
                        // Indeterminate progress bar (native graphFinalize reports no progress)
                        LinearProgressIndicator(
                            modifier = Modifier.fillMaxWidth().height(4.dp),
                            color = MaterialTheme.colorScheme.primary,
                            trackColor = MaterialTheme.colorScheme.surface
                        )
                        Text(
                            text = stringResource(R.string.models_compile_cancel_hint),
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.7f)
                        )
                        Button(
                            onClick = onCancelCompile,
                            modifier = Modifier.fillMaxWidth(),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = MaterialTheme.colorScheme.errorContainer,
                                contentColor = MaterialTheme.colorScheme.onErrorContainer
                            )
                        ) {
                            Icon(Icons.Filled.Cancel, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.size(Spacing.sm))
                            Text(stringResource(R.string.models_cancel_compile))
                        }
                    }
                }
            } else {
                // Action buttons (not compiling)
                Column(
                    modifier = Modifier.fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(Spacing.sm)
                ) {
                    // Import button (disabled when model already exists)
                    OutlinedButton(
                        onClick = { filePicker.launch("*/*") },
                        enabled = !locked && !isBusy && entry == null,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Icon(Icons.Filled.UploadFile, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.size(Spacing.sm))
                        Text(stringResource(R.string.models_import))
                    }

                    // Compile button
                    val canCompile = entry != null &&
                            entry.format == com.sharp.qnn.data.ModelFormat.DLC &&
                            (entry.status == ModelStatus.UNCOMPILED)
                    OutlinedButton(
                        onClick = onCompile,
                        enabled = canCompile && !locked && !isBusy && !compileLocked,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Icon(Icons.Filled.Build, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.size(Spacing.sm))
                        Text(stringResource(R.string.models_compile))
                    }

                    // Remove button
                    OutlinedButton(
                        onClick = onRemove,
                        enabled = entry != null && !isBusy && !locked,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Icon(Icons.Filled.Delete, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.size(Spacing.sm))
                        Text(stringResource(R.string.models_remove))
                    }

                    if (isBusy) {
                        Spacer(Modifier.size(Spacing.xs))
                        CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                    }
                }

                // Locked reason while another model compiles (its own line so buttons stay compact)
                if (compileLocked) {
                    Text(
                        text = stringResource(R.string.models_compile_locked),
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.outline
                    )
                }
            }
        }
    }
}

/**
 * 状态标签: 使用 MD3 tonal container 配对色 (容器色 + 内容色),
 * Status chip: uses MD3 tonal container pairs (container + on-container colors),
 * instead of plain text color on a neutral background, for clearer state feedback.
 *
 * onTertiaryContainer
 * onSecondaryContainer
 * onPrimaryContainer
 * onSurfaceVariant
 */
@Composable
private fun StatusChip(status: ModelStatus) {
    val (containerColor, contentColor) = when (status) {
        ModelStatus.COMPILED -> MaterialTheme.colorScheme.tertiaryContainer to MaterialTheme.colorScheme.onTertiaryContainer
        ModelStatus.UNCOMPILED -> MaterialTheme.colorScheme.secondaryContainer to MaterialTheme.colorScheme.onSecondaryContainer
        ModelStatus.COMPILING -> MaterialTheme.colorScheme.primaryContainer to MaterialTheme.colorScheme.onPrimaryContainer
        ModelStatus.NOT_IMPORTED -> MaterialTheme.colorScheme.surfaceContainerHigh to MaterialTheme.colorScheme.onSurfaceVariant
    }
    Surface(
        shape = RoundedCornerShape(8.dp),
        color = containerColor
    ) {
        Text(
            text = stringResource(status.labelRes),
            style = MaterialTheme.typography.labelMedium,
            color = contentColor,
            modifier = Modifier.padding(horizontal = Spacing.sm, vertical = Spacing.xs)
        )
    }
}

@Composable
private fun InfoLine(label: String, value: String) {
    Row(modifier = Modifier.fillMaxWidth()) {
        Text(
            text = "$label: ",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodySmall,
            fontWeight = FontWeight.Medium
        )
    }
}
