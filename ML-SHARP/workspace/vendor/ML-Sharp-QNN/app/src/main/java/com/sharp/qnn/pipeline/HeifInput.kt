package com.sharp.qnn.pipeline

import android.graphics.Bitmap
import android.graphics.ColorSpace
import android.graphics.ImageDecoder
import android.media.ExifInterface
import java.io.File
import java.io.IOException
import kotlin.math.hypot
import kotlin.math.roundToInt

// Native prep uses stb_image. Decode only HEIF via Android, leaving JPEG/PNG untouched.
internal fun prepareImage(input: File, raw: File): FloatArray? {
    val header = ByteArray(12)
    input.inputStream().use { it.read(header) }
    if (!isHeif(input.extension, header)) return QnnJni.prepImage(input.path, raw.path)

    val exif = runCatching { ExifInterface(input) }.getOrNull()
    val equivalent = exif?.getAttributeDouble(ExifInterface.TAG_FOCAL_LENGTH_IN_35MM_FILM, 0.0) ?: 0.0
    val physical = exif?.getAttributeDouble(ExifInterface.TAG_FOCAL_LENGTH, 0.0) ?: 0.0
    val png = File.createTempFile("heif-", ".png", raw.parentFile)
    try {
        var width = 0
        var height = 0
        // ImageDecoder applies orientation. Do not copy the orientation tag into the PNG.
        val bitmap = ImageDecoder.decodeBitmap(ImageDecoder.createSource(input)) { decoder, info, _ ->
            width = info.size.width
            height = info.size.height
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            decoder.setTargetColorSpace(ColorSpace.get(ColorSpace.Named.SRGB))
            // Bound native float RGB allocations for large camera photos.
            val scale = 3072.0 / maxOf(width, height)
            if (scale < 1) decoder.setTargetSize(
                (width * scale).roundToInt().coerceAtLeast(1),
                (height * scale).roundToInt().coerceAtLeast(1)
            )
        }
        try {
            png.outputStream().use {
                if (!bitmap.compress(Bitmap.CompressFormat.PNG, 100, it)) throw IOException("PNG encode failed")
            }
        } finally {
            bitmap.recycle()
        }
        if (QnnJni.prepImage(png.path, raw.path) == null || raw.length() != 1536L * 1536 * 3 * 4)
            throw IOException("Invalid SHARP input tensor")
        return originalMeta(width, height, equivalent, physical)
    } catch (e: IOException) {
        throw IOException("HEIC/HEIF 图片预处理失败 · ${e.message}", e)
    } finally {
        if (!png.delete()) android.util.Log.w("SHARP", "Could not remove temporary HEIF conversion")
    }
}

internal fun isHeif(extension: String, header: ByteArray): Boolean {
    if (extension.lowercase() in setOf("heic", "heif", "hif")) return true
    if (header.size < 12 || String(header, 4, 4, Charsets.US_ASCII) != "ftyp") return false
    return String(header, 8, 4, Charsets.US_ASCII) in
        setOf("heic", "heix", "hevc", "hevx", "mif1", "msf1")
}

// Mirror pipeline_core.c focal_length_from_exif, using original display dimensions
// so manual focal lengths in pixels and PLY intrinsics remain in the same units.
internal fun originalMeta(w: Int, h: Int, equivalent: Double, physical: Double): FloatArray {
    val mm = when {
        equivalent >= 1 && equivalent.isFinite() -> equivalent
        physical <= 0 || !physical.isFinite() -> 30.0
        physical < 10 -> physical * 8.4
        else -> physical
    }
    val px = (mm * hypot(w.toDouble(), h.toDouble()) / hypot(36.0, 24.0)).toFloat()
    return floatArrayOf(px, px / w, w.toFloat(), h.toFloat())
}
