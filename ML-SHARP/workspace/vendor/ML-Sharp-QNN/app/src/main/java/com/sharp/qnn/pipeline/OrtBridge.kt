package com.sharp.qnn.pipeline

object OrtBridge {
    init {
        System.loadLibrary("ort_bridge")
    }

    interface PatchProgress {
        fun onProgress(current: Int, total: Int)
    }

    private external fun nativeRunOnce(
        modelPath: String,
        explicitNames: Array<String>,
        explicitPaths: Array<String>,
        searchDirs: Array<String>,
        outDir: String,
        threads: Int
    ): String?

    private external fun nativeRunPatches(
        modelPath: String,
        workDir: String,
        outPeDir: String,
        threads: Int,
        progress: PatchProgress?
    ): String?

    fun runOnce(
        modelPath: String,
        explicitNames: Array<String>,
        explicitPaths: Array<String>,
        searchDirs: Array<String>,
        outDir: String,
        threads: Int = 4
    ): String? = nativeRunOnce(modelPath, explicitNames, explicitPaths, searchDirs, outDir, threads)

    fun runPatches(
        modelPath: String,
        workDir: String,
        outPeDir: String,
        threads: Int = 4,
        progress: PatchProgress? = null
    ): String? = nativeRunPatches(modelPath, workDir, outPeDir, threads, progress)
}
