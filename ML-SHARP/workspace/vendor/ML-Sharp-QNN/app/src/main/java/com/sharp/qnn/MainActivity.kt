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
            val testPly = testInput("sharp_test_ply")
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
            testInput("sharp_test_image")?.let(::startDebugPipelineTest)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (BuildConfig.DEBUG) {
            testInput("sharp_test_image")?.let(::startDebugPipelineTest)
        }
    }

    // The launcher is exported. A preview self-test may read only a staged,
    // private fixture. Normal use never creates this directory.
    private fun testInput(key: String): String? {
        if (!BuildConfig.DEBUG) return null
        val path = intent?.getStringExtra(key)?.takeIf { it.isNotBlank() } ?: return null
        if (packageName == "com.sharp.qnn.lab") return path
        // Accept a fixture basename only. Android may expose two paths for one private cache.
        if (!Regex("[A-Za-z0-9_-]{1,64}[.][A-Za-z0-9]{3,4}").matches(path)) return null
        val dir = File(cacheDir, "spatial-test")
        val file = File(dir, path)
        val extensions = if (key == "sharp_test_ply") setOf("ply") else
            setOf("jpg", "jpeg", "heic", "heif", "webp", "png")
        if (file.extension.lowercase() !in extensions) return null
        val noLinks = java.nio.file.LinkOption.NOFOLLOW_LINKS
        if (!java.nio.file.Files.isDirectory(dir.toPath(), noLinks)) return null
        if (!java.nio.file.Files.isRegularFile(file.toPath(), noLinks)) return null
        return file.absolutePath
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
                app.pipelineManager.runPipeline(
                    Uri.fromFile(File(testImage)),
                    isolatedCheck = packageName != "com.sharp.qnn.lab"
                )
            }
            Log.i("SHARPTEST", "Pipeline test result=${result.isSuccess} error=${result.exceptionOrNull()?.message}")
        }.start()
    }
}
