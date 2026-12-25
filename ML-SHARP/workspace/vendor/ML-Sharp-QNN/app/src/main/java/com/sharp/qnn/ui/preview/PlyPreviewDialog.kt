package com.sharp.qnn.ui.preview

import android.annotation.SuppressLint
import android.graphics.Color as AndroidColor
import android.view.ViewGroup
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.clickable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.filled.KeyboardArrowLeft
import androidx.compose.material.icons.filled.KeyboardArrowRight
import androidx.compose.ui.BiasAlignment
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.sharp.qnn.R
import java.io.File

/**
 * 全屏 3D 预览对话框: 用本地回环 HTTP 服务把 assets/viewer 与 output.ply 提供给 WebView。
 *
 * Full-screen 3D preview. A loopback HTTP server exposes the viewer assets plus the PLY file,
 * and a WebView renders it. Single finger rotates, two fingers zoom/pan.
 */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun PlyPreviewDialog(
    plyFile: File,
    benchmark: Boolean = false,
    onDismiss: () -> Unit
) {
    val lab = LocalContext.current.packageName == "com.sharp.qnn.lab"
    var compensate by remember(plyFile) { mutableStateOf(if (lab) FillMode.FINE else FillMode.LIGHT) }
    val modes = if (lab) listOf(FillMode.FINE, FillMode.LIGHT, FillMode.RAW, FillMode.COVER, FillMode.LOCAL) else
        listOf(FillMode.LIGHT, FillMode.FINE, FillMode.RAW, FillMode.COVER)
    var transfer by remember(plyFile, plyFile.lastModified()) { mutableStateOf<String?>(null) }
    androidx.compose.runtime.key(plyFile, plyFile.lastModified(), compensate) {
        PreviewContent(plyFile, benchmark, lab, compensate, transfer, { saved ->
            transfer = saved
            compensate = modes[(modes.indexOf(compensate)+1)%modes.size]
        }, onDismiss)
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
private fun PreviewContent(
    plyFile: File, benchmark: Boolean, lab: Boolean, compensate: FillMode,
    saved: String?, toggle: (String?) -> Unit, onDismiss: () -> Unit
) {
    val context = LocalContext.current
    var active by remember { mutableStateOf<FillMode?>(null) }
    var capturing by remember { mutableStateOf(false) }
    var didRestore by remember { mutableStateOf(false) }
    val server = remember { PlyPreviewServer(context, compensate, benchmark) { active = it } }
    var loading by remember { mutableStateOf(true) }

    val url = remember(plyFile.absolutePath, plyFile.lastModified()) {
        val port = server.start(plyFile)
        if (port > 0) {
            "http://127.0.0.1:$port/index.html?content=/scene.ply&settings=/settings.json&noanim" +
                server.frameSuffix + if (compensate == FillMode.FINE) "&fine=1" else ""
        } else {
            null
        }
    }

    var controlsVisible by remember(url) { mutableStateOf(true) }
    var viewer by remember(url) { mutableStateOf<WebView?>(null) }

    DisposableEffect(Unit) {
        onDispose {
            server.stop()
            val old = viewer
            viewer = null
            old?.apply { stopLoading(); destroy() }
        }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(
            usePlatformDefaultWidth = false,
            decorFitsSystemWindows = false
        )
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black)
        ) {
            if (url != null) {
                AndroidView(
                    modifier = Modifier.fillMaxSize(),
                    factory = { ctx ->
                        WebView(ctx).apply {
                            layoutParams = ViewGroup.LayoutParams(
                                ViewGroup.LayoutParams.MATCH_PARENT,
                                ViewGroup.LayoutParams.MATCH_PARENT
                            )
                            if (saved != null) alpha = 0f
                            setBackgroundColor(AndroidColor.BLACK)
                            settings.apply {
                                javaScriptEnabled = true
                                domStorageEnabled = true
                                allowFileAccess = false
                                allowContentAccess = false
                                useWideViewPort = true
                                loadWithOverviewMode = false
                                setSupportZoom(false)
                                builtInZoomControls = false
                                displayZoomControls = false
                                mediaPlaybackRequiresUserGesture = false
                            }
                            isVerticalScrollBarEnabled = false
                            isHorizontalScrollBarEnabled = false
                            keepScreenOn = benchmark
                            overScrollMode = WebView.OVER_SCROLL_NEVER
                            webViewClient = object : WebViewClient() {
                                override fun onPageFinished(view: WebView?, url: String?) {
                                    if (view != null && saved != null && !didRestore) {
                                        didRestore = true
                                        PreviewPose.apply(view, saved) { restored ->
                                            if (viewer === view) {
                                                view.alpha = 1f
                                                loading = false
                                                if (!restored) android.util.Log.w("SpatialLab","Camera transfer fell back to initial view")
                                            }
                                        }
                                    } else if (saved == null) loading = false
                                    if (view != null && context.packageName == "com.sharp.qnn.lab" &&
                                        benchmark &&
                                        (plyFile == File(context.filesDir, "bench.ply") ||
                                            plyFile == File(context.cacheDir, "sharp_work/output.ply"))) {
                                        runSpatialBenchmark(view)
                                    }
                                }
                            }
                            viewer = this
                            loadUrl(url)
                        }
                    },
                    update = { webView ->
                        if (webView.url != url) webView.loadUrl(url)
                    }
                )
                if (loading && compensate == FillMode.FINE) {
                    Text("正在准备精细补偿…", color = Color.White,
                        modifier = Modifier.align(Alignment.Center).padding(top = 104.dp))
                }
                if (loading) {
                    CircularProgressIndicator(
                        modifier = Modifier.align(Alignment.Center).size(36.dp),
                        color = Color(0xFF8AA2FF)
                    )
                }
            } else {
                Text(
                    text = stringResource(R.string.preview_no_ply),
                    color = Color(0xFFE8E8F0),
                    modifier = Modifier.align(Alignment.Center).padding(24.dp)
                )
            }

            if (url != null && !loading) {
                // Keep the edge handle outside the WebView so it survives hiding the entire dock.
                Box(
                    modifier = Modifier
                        .align(BiasAlignment(1f, -0.42f))
                        .size(44.dp, 52.dp)
                        .clickable(role = Role.Button) {
                            controlsVisible = !controlsVisible
                            viewer?.evaluateJavascript(
                                "document.documentElement.classList.toggle('nrk-collapsed', ${!controlsVisible}); window.__nrkControls?.resetJoystick()", null
                            )
                        },
                    contentAlignment = Alignment.CenterEnd
                ) {
                    Icon(
                        imageVector = if (controlsVisible) Icons.Filled.KeyboardArrowRight
                            else Icons.Filled.KeyboardArrowLeft,
                        contentDescription = stringResource(
                            if (controlsVisible) R.string.preview_hide_controls else R.string.preview_show_controls
                        ),
                        tint = Color.White,
                        modifier = Modifier.size(28.dp, 44.dp)
                            .background(Color(0x66000000), RoundedCornerShape(topStart = 16.dp, bottomStart = 16.dp))
                            .padding(horizontal = 3.dp)
                    )
                }
            }

            if ((lab || com.sharp.qnn.BuildConfig.DEVICE_FILL) && controlsVisible && !loading && url != null) {
                val label = when {
                    compensate == FillMode.RAW -> "原始模型"
                    active == null -> "分析空间层…"
                    active == compensate -> compensate.title
                    active == FillMode.LIGHT -> "已回退 · 轻量补偿"
                    else -> "原始模型 · 未补点"
                }
                Text(label, color = Color.White, modifier = Modifier.align(Alignment.TopStart)
                    .windowInsetsPadding(WindowInsets.statusBars).padding(12.dp)
                    .background(Color(0xA6253346), RoundedCornerShape(20.dp))
                    .clickable(enabled = !capturing && (compensate == FillMode.RAW || active != null)) {
                        val web = viewer
                        if (web == null || (lab && benchmark)) toggle(null) else {
                            capturing = true
                            PreviewPose.capture(web) { pose ->
                                if (viewer === web) toggle(pose)
                            }
                        }
                    }
                    .padding(horizontal = 14.dp, vertical = 10.dp))
            }
            if (controlsVisible) IconButton(
                onClick = onDismiss,
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .windowInsetsPadding(WindowInsets.statusBars)
                    .padding(8.dp)
                    .size(40.dp)
                    .background(Color(0x66000000), CircleShape),
                colors = IconButtonDefaults.iconButtonColors(contentColor = Color.White)
            ) {
                Icon(
                    imageVector = Icons.Filled.Close,
                    contentDescription = stringResource(R.string.preview_close)
                )
            }
        }
    }
}
