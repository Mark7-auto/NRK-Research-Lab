package com.sharp.qnn.data

import java.util.Locale

enum class DownloadSource(val key: String, val hostname: String) {
    HG("hg", "huggingface.co"),
    HM("hm", "hf-mirror.com");

    fun alternate() = if (this == HG) HM else HG

    companion object {
        // A saved preference wins. Use the system region, never GPS, IP or the app's language.
        fun fromKey(key: String?, country: String = Locale.getDefault().country): DownloadSource =
            entries.firstOrNull { it.key == key }
                ?: if (country.equals("CN", ignoreCase = true)) HM else HG
    }
}

internal data class ModelArtifact(
    val name: String,
    val bytes: Long,
    val sha256: String,
    val path: String
) {
    fun url(source: DownloadSource) = "https://${source.hostname}/kjcpc/$path"
}

/** LFS object IDs and byte counts pinned to the same revision on both download hosts. */
internal object ModelCatalog {
    private const val REVISION = "cc712e2be0ee925beda4d8a83e2fcac0e8a4d161"

    private fun coreFile(name: String, bytes: Long, sha256: String) =
        ModelArtifact(name, bytes, sha256, "ML-Sharp-QNN/resolve/$REVISION/dlc/w8a16/$name")

    val core = listOf(
        coreFile("pe.dlc", 305824768, "50fb4ef1a32d0f029d85bd454dbe23fe03b7f676f62e3388363a032b0cee78c1"),
        coreFile("ie.dlc", 305821072, "be05aaebfe30d4db18159a78271b101a9933eaec85dd1d4d0f2a1bc3f77c0ba0"),
        coreFile("rest_a.dlc", 33121552, "e72588dd912395b3c6bdb8c75794937d2b3541124e750bceb2f4aa0f6c83adb7"),
        coreFile("rest_b.dlc", 6168688, "a8d82cd1ff0ff516bcebd2ee291fcbcb7c70c2e636ae6b4679245a350728e395"),
        coreFile("rest_c.dlc", 7699320, "6750d204f4ec6945488f7b570cc37d893d2fb30cd94eaa394c9996599d0676c8")
    )
    val coreBytes = core.sumOf { it.bytes }

    // AI focal length suggestion is optional. Never include it in first-run preparation.
    val anyCalib = ModelArtifact(
        "anycalib.dlc", 639329848,
        "dba4a486c7251fde43e7a9c814e4538280614a440351efb4c316ce96494f17c0",
        "anycalib-qnn-dlc/resolve/aff197743be893bee35efe246777af446525c8f8/dlc/fp16/anycalib_gen_fp16.dlc"
    )
}
