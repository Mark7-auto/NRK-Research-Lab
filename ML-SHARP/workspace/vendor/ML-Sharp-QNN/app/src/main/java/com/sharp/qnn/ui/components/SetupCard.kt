package com.sharp.qnn.ui.components

import android.os.Build
import androidx.compose.foundation.Image
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.TextButton
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.sharp.qnn.R
import com.sharp.qnn.data.DownloadSource
import com.sharp.qnn.data.SetupPhase
import com.sharp.qnn.data.SetupStatus
import com.sharp.qnn.data.SpatialSetup
import com.sharp.qnn.ui.theme.Spacing
import kotlinx.coroutines.delay

private fun DownloadSource.label() = if (this == DownloadSource.HM) "HF-Mirror" else "Hugging Face"

@Composable
internal fun SetupCard(
    state: SetupStatus,
    preferred: DownloadSource,
    locked: Boolean,
    setup: SpatialSetup,
    showReady: Boolean = false
) {
    val phase = state.phase
    if (phase == SetupPhase.EXISTING && !showReady) return
    val dark = isSystemInDarkTheme()
    val accent = if (dark) Color(0xFFFF9466) else Color(0xFFA6380D)
    val recheck = phase == SetupPhase.UNSUPPORTED || phase == SetupPhase.LOW_SPACE
    val ready = phase == SetupPhase.EXISTING || phase == SetupPhase.COMPLETE
    val title = when (phase) {
        SetupPhase.CHECKING -> R.string.setup_checking
        SetupPhase.UNSUPPORTED -> R.string.setup_unsupported
        SetupPhase.LOW_SPACE -> R.string.setup_low
        SetupPhase.AVAILABLE -> if (state.hasProgress) R.string.setup_continue else R.string.setup_first
        SetupPhase.INITIALIZING -> R.string.setup_init
        SetupPhase.DOWNLOADING -> R.string.setup_fetch
        SetupPhase.VERIFYING -> R.string.setup_hash
        SetupPhase.COMPILING -> R.string.setup_compile
        SetupPhase.PAUSED -> R.string.setup_paused
        SetupPhase.STOPPING -> R.string.setup_stop
        SetupPhase.EXISTING, SetupPhase.COMPLETE -> R.string.setup_complete
        else -> R.string.setup_fail
    }
    val body = when (phase) {
        SetupPhase.AVAILABLE -> when {
            state.remaining == 0L -> R.string.setup_local
            state.hasProgress -> R.string.setup_remaining
            else -> R.string.setup_description
        }
        SetupPhase.UNSUPPORTED -> R.string.setup_unsupported_detail
        SetupPhase.LOW_SPACE -> R.string.setup_low_detail
        SetupPhase.INIT_ERROR -> R.string.setup_init_fail
        SetupPhase.NETWORK_ERROR -> R.string.setup_network
        SetupPhase.INTEGRITY_ERROR -> R.string.setup_integrity
        SetupPhase.FILE_CONFLICT -> R.string.setup_conflict
        SetupPhase.STORAGE_ERROR -> R.string.setup_storage
        SetupPhase.COMPILING -> R.string.setup_compile_tip
        SetupPhase.COMPILE_ERROR -> R.string.setup_compile_fail
        SetupPhase.COMPLETE -> R.string.setup_use
        SetupPhase.EXISTING -> R.string.setup_ready_local
        else -> null
    }

    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = if (dark) Color(0xFF30241F) else Color(0xFFFFF0E6),
            contentColor = if (dark) Color(0xFFFFF1E9) else Color(0xFF301D14)
        )
    ) {
        Column(
            Modifier.fillMaxWidth().padding(Spacing.lg),
            verticalArrangement = Arrangement.spacedBy(Spacing.sm)
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(Spacing.md)
            ) {
                Image(painterResource(R.drawable.ic_spatial_layers), null, Modifier.size(32.dp))
                Text(
                    stringResource(title, state.index, state.count),
                    Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite },
                    style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold
                )
            }
            if (body != null) Text(stringResource(body), style = MaterialTheme.typography.bodyMedium)
            if (ready && showReady) ModelLicense()
            if (state.arch != null && !ready && !state.running) {
                Text(
                    stringResource(R.string.setup_device, Build.VERSION.RELEASE, state.arch, state.free / 1e9),
                    style = MaterialTheme.typography.bodySmall, color = accent
                )
            }
            if (state.file.isNotBlank() && !ready) {
                val host = state.source?.takeIf { phase == SetupPhase.DOWNLOADING }
                val suffix = if (host == null) "" else "  ·  " +
                    if (state.switched) stringResource(R.string.setup_fallback, host.label()) else host.label()
                val timing = if (phase == SetupPhase.COMPILING) {
                    // Native graph finalization has no percentage callback. Show real elapsed time.
                    var elapsed by remember(state.compileStartNs) { mutableLongStateOf(0L) }
                    LaunchedEffect(state.compileStartNs) {
                        while (true) {
                            elapsed = (System.nanoTime() - state.compileStartNs).coerceAtLeast(0L) / 1_000_000_000L
                            delay(1000)
                        }
                    }
                    "  ·  " + stringResource(R.string.setup_elapsed, elapsed / 60, elapsed % 60)
                } else ""
                Text(state.file + suffix + timing, style = MaterialTheme.typography.bodySmall, color = accent)
            }
            if (phase == SetupPhase.CHECKING || state.running) {
                if (phase == SetupPhase.DOWNLOADING && state.total > 0) {
                    val fraction = (state.done.toFloat() / state.total).coerceIn(0f, 1f)
                    LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth(), color = accent)
                    Text(
                        stringResource(R.string.setup_progress, state.done / 1e6, state.total / 1e6, (fraction * 100).toInt()),
                        style = MaterialTheme.typography.labelMedium
                    )
                } else {
                    LinearProgressIndicator(modifier = Modifier.fillMaxWidth(), color = accent)
                }
                if (phase == SetupPhase.DOWNLOADING || phase == SetupPhase.VERIFYING) {
                    OutlinedButton(onClick = setup::pause, modifier = Modifier.fillMaxWidth()) {
                        Text(stringResource(R.string.setup_pause), color = accent)
                    }
                }
            } else if (!ready) {
                if (state.localFiles > 0 && state.remaining > 0) {
                    Text(stringResource(R.string.setup_found, state.localFiles), style = MaterialTheme.typography.bodySmall)
                }
                if (state.saved > 0) {
                    Text(stringResource(R.string.setup_saved, state.saved / 1e6), style = MaterialTheme.typography.bodySmall)
                }
                if (state.remaining > 0 && !recheck) {
                    Text(
                        stringResource(R.string.setup_size, (state.remaining + 999999) / 1000000) + " " +
                            stringResource(R.string.setup_source, preferred.label()),
                        style = MaterialTheme.typography.bodySmall
                    )
                }
                if (!recheck) ModelLicense()
                val action = when {
                    recheck -> R.string.setup_check
                    phase == SetupPhase.PAUSED || (phase == SetupPhase.AVAILABLE && state.hasProgress) -> R.string.setup_resume
                    phase == SetupPhase.AVAILABLE -> R.string.setup_start
                    else -> R.string.setup_retry
                }
                Button(
                    onClick = { if (recheck) setup.checkAgain() else setup.start() },
                    enabled = !locked, modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFB8400E), contentColor = Color.White)
                ) {
                    Text(stringResource(action))
                }
            }
        }
    }
}

@Composable
private fun ModelLicense() {
    var open by remember { mutableStateOf(false) }
    Text(stringResource(R.string.setup_terms), style = MaterialTheme.typography.bodySmall)
    TextButton(onClick = { open = true }) {
        Text(stringResource(R.string.setup_license))
    }
    if (open) {
        val context = LocalContext.current
        val license = remember(context) {
            context.assets.open("licenses/Apple-SHARP-LICENSE_MODEL.txt").bufferedReader().use { it.readText() }
        }
        AlertDialog(
            onDismissRequest = { open = false },
            title = { Text("SHARP · W8A16") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Spacing.md)) {
                    Text(stringResource(R.string.setup_model_origin))
                    Text("Apple Machine Learning Research Model is licensed under the Apple Machine Learning Research Model License Agreement.")
                    Text(license, style = MaterialTheme.typography.bodySmall)
                }
            },
            confirmButton = {
                TextButton(onClick = { open = false }) { Text(stringResource(R.string.preview_close)) }
            }
        )
    }
}
