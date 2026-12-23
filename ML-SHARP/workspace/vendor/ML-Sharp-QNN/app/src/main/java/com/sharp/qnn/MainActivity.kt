package com.sharp.qnn

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.remember
import com.sharp.qnn.ui.nav.SHARPApp
import com.sharp.qnn.ui.preview.PlyPreviewDialog
import java.io.File
import kotlinx.coroutines.runBlocking

/**
 * 唯一 Activity。采用 edge-to-edge 布局，全部 UI 由 Jetpack Compose (MD3) 构建。
 * The single Activity. Uses an edge-to-edge layout; all UI is built with
 * Jetpack Compose (MD3).
 *
 * 日志记录由 [com.sharp.qnn.service.LogRecorderService] 承载, 不依赖
 * Activity 被回收时仍持续记录。
 * Log recording is hosted by [com.sharp.qnn.service.LogRecorderService] and does
 * not depend on the Activity lifecycle; it keeps running in the background /
 * when the Activity is reclaimed.
 */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (BuildConfig.DEBUG) {
            val testPly = intent?.getStringExtra("sharp_test_ply")
            if (!testPly.isNullOrBlank()) {
                setContent {
                    val plyFile = remember { File(testPly) }
                    PlyPreviewDialog(plyFile = plyFile, benchmark = true, onDismiss = { finish() })
                }
                return
            }
        }
        setContent {
            val demo = remember { File(filesDir, "bench.ply") }
            val showDemo = remember { androidx.compose.runtime.mutableStateOf(
                BuildConfig.DEBUG && packageName == "com.sharp.qnn.lab" && demo.isFile && !intent.hasExtra("sharp_test_image")
            ) }
            if (showDemo.value) {
                PlyPreviewDialog(plyFile = demo, onDismiss = { showDemo.value = false })
            } else {
                SHARPApp()
            }
        }
        if (BuildConfig.DEBUG) {
            intent?.getStringExtra("sharp_test_image")?.takeIf { it.isNotBlank() }?.let(::startDebugPipelineTest)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (BuildConfig.DEBUG) {
            intent.getStringExtra("sharp_test_image")?.takeIf { it.isNotBlank() }?.let(::startDebugPipelineTest)
        }
    }

    private fun startDebugPipelineTest(testImage: String) {
        Thread {
            val app = application as SHARPApplication
            var waited = 0
            while (app.modelStore.models.value.isEmpty() && waited < 60_000) {
                Thread.sleep(500)
                waited += 500
            }
            Thread.sleep(1_000)
            val result = runBlocking {
                app.pipelineManager.runPipeline(Uri.fromFile(File(testImage)))
            }
            Log.i("SHARPTEST", "Pipeline test result=${result.isSuccess} error=${result.exceptionOrNull()?.message}")
        }.start()
    }
}
