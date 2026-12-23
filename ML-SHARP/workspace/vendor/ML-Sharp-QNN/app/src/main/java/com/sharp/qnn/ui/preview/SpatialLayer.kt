package com.sharp.qnn.ui.preview

import android.util.Log
import java.io.DataInputStream
import java.io.File
import java.io.OutputStream
import java.security.MessageDigest

/** On-device or PC-approved extra vertices. Original PLY data and camera trailer stay immutable. */
enum class FillMode(val title: String) {
    COVER("增强补偿"), RAW("原始模型"), LIGHT("轻量补偿"), LOCAL("局部深度·实验")
}

internal class SpatialLayer private constructor(
    private val header: ByteArray, private val extra: ByteArray, val pushCap: Float
) {
    val length get() = RAW_BYTES + extra.size
    fun send(file: File, out: OutputStream) {
        file.inputStream().buffered(65536).use { input ->
            input.skipNBytesCompat(HEADER)
            out.write(header)
            var left = COUNT * STRIDE
            val buf = ByteArray(65536)
            while (left > 0) {
                val got = input.read(buf, 0, minOf(left, buf.size))
                check(got > 0)
                out.write(buf, 0, got)
                left -= got
            }
            out.write(extra)
            input.copyTo(out)
        }
    }
    private fun java.io.InputStream.skipNBytesCompat(n: Int) {
        DataInputStream(this).readFully(ByteArray(n))
    }
    companion object {
        const val COUNT = 1179648
        const val STRIDE = 56
        const val RAW_BYTES = 66061086L
        const val HEADER = RAW_BYTES.toInt() - COUNT * STRIDE - 128
        fun generate(file: File, diagnostic: Boolean, mode: FillMode): SpatialLayer? {
            val t = android.os.SystemClock.elapsedRealtime()
            return try {
                val candidate = when(mode) {
                    FillMode.RAW -> null
                    FillMode.COVER -> DeviceFillV2.generate(file)?.let { DeviceFill.Result(it.header,it.extra,it.cap) }
                    else -> DeviceFill.generate(file, mode == FillMode.LOCAL)
                }
                val elapsed = android.os.SystemClock.elapsedRealtime() - t
                if (candidate == null) {
                    Log.i("SpatialLab", "device=0 fallback=original ms=$elapsed")
                    null
                } else {
                    val count = candidate.extra.size / STRIDE
                    Log.i("SpatialLab", "mode=$mode device=$count generatedMs=$elapsed cap=${candidate.cap}")
                    if (diagnostic) {
                        val digest = MessageDigest.getInstance("SHA-256").digest(candidate.extra)
                        Log.i("SpatialLab", "deviceDigest=" + digest.joinToString("") { "%02x".format(it) })
                    }
                    SpatialLayer(candidate.header, candidate.extra, candidate.cap)
                }
            } catch (e: Exception) {
                Log.w("SpatialLab", "device generation failed, using original", e)
                null
            }
        }

        fun load(file: File): SpatialLayer? {
            val patch = File(file.path + ".nrkl")
            if (!patch.isFile || file.length() != RAW_BYTES) return null
            val t = android.os.SystemClock.elapsedRealtime()
            return try {
                DataInputStream(patch.inputStream().buffered()).use { stream ->
                    require(stream.readInt() == 0x4e524b32)
                    val count = stream.readInt()
                    require(count in 1..32768 && patch.length() == 76L + count * STRIDE)
                    val pushCap = stream.readFloat()
                    require(pushCap.isFinite() && pushCap > 0f)
                    val expected = ByteArray(32).also { stream.readFully(it) }
                    val result = ByteArray(32).also { stream.readFully(it) }
                    val extra = ByteArray(count * STRIDE).also { stream.readFully(it) }
                    val src = MessageDigest.getInstance("SHA-256")
                    val dst = MessageDigest.getInstance("SHA-256")
                    DataInputStream(file.inputStream().buffered(65536)).use { input ->
                        val old = ByteArray(HEADER).also { input.readFully(it) }
                        val text = old.toString(Charsets.US_ASCII)
                        require(text.endsWith("end_header\n") && text.contains("element vertex $COUNT\n"))
                        val header = text.replace("element vertex $COUNT\n","element vertex ${COUNT+count}\n").toByteArray()
                        src.update(old)
                        dst.update(header)
                        val buf = ByteArray(65536)
                        var left = COUNT * STRIDE
                        while (left > 0) {
                            val n = minOf(left, buf.size)
                            input.readFully(buf, 0, n)
                            src.update(buf, 0, n)
                            dst.update(buf, 0, n)
                            left -= n
                        }
                        dst.update(extra)
                        val tail = ByteArray(128).also { input.readFully(it) }
                        src.update(tail)
                        dst.update(tail)
                        require(src.digest().contentEquals(expected) && dst.digest().contentEquals(result))
                        Log.i("SpatialLab", "layer=$count verifiedMs=${android.os.SystemClock.elapsedRealtime()-t}")
                        SpatialLayer(header, extra, pushCap)
                    }
                }
            } catch (e: Exception) {
                Log.w("SpatialLab", "layer rejected, using original")
                null
            }
        }
    }
}
