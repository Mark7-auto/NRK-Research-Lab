package com.sharp.qnn.ui.preview

import java.io.DataInputStream
import java.io.File
import java.io.OutputStream

/**
 * C-04Z.6 joint pipeline wrapper combining frozen B4-01 geometry overlay (SurfaceB2 + B4Detail + B4Packing)
 * with the upgraded DeviceFillZ6 compensation engine.
 * Preserves one-shot generation, multi-frame reuse, <=16 MiB GeometryPages cap, <=12,000 added points,
 * deterministic thread-count invariance (workers=1/2/3), and safe fallback when disabled.
 */
internal class JointLayerZ6 private constructor(
    private val src: File,
    private val stamp: Long,
    val overlay: GeometryPages?,
    val fill: DeviceFillZ6.Result?,
    val reason: String,
    val detectionMs: Double,
    val warpMs: Double,
    val fillMs: Double,
) {
    val cap: Float get() = fill?.cap ?: 0f
    val length: Long get() = 66061086L + (fill?.extra?.size ?: 0)
    val addedCount: Int get() = (fill?.extra?.size ?: 0) / 56

    fun send(file: File, out: OutputStream) {
        check(file == src && file.lastModified() == stamp && file.length() == 66061086L)
        DataInputStream(file.inputStream()).use { input ->
            val header = ByteArray(670)
            input.readFully(header)
            out.write(fill?.header ?: header)
            val buf = ByteArray(GeometryPages.PAGE)
            repeat(GeometryPages.PAGES) { block ->
                input.readFully(buf)
                overlay?.patch(block, buf)
                out.write(buf)
            }
            fill?.let { out.write(it.extra) }
            input.readFully(buf, 0, 128)
            check(input.read() == -1)
            out.write(buf, 0, 128)
        }
    }

    companion object {
        fun generate(
            src: File,
            cfg: DeviceFillZ6.Config = DeviceFillZ6.frozenAB,
            workers: Int = 3,
            diag: DeviceFillZ6.Diag? = null,
        ): JointLayerZ6 {
            val stamp = src.lastModified()
            val pages = GeometryPages()
            val result = SurfaceB2.processIfAccepted(
                src, pages,
                SurfaceB2.Config(residualPx = 8.0, residualGain = 1.0)
            ) { nx, ny, nz, f ->
                val detail = B4Detail(nx, ny, nz, f)
                SurfaceDetail { v, off, z ->
                    val i = off + 10
                    val w0 = v[i]; val x0 = v[i + 1]; val y0 = v[i + 2]; val z0 = v[i + 3]
                    detail.correct(v, off, z)
                    if (w0 != v[i] || x0 != v[i + 1] || y0 != v[i + 2] || z0 != v[i + 3]) {
                        B4Packing.canonicalize(v, off)
                    }
                }
            }
            pages.verify(result.modified)
            val overlay = pages.takeIf { it.count > 0 }
            val start = System.nanoTime()
            val fill = DeviceFillZ6.generate(src, cfg = cfg, diag = diag, workers = workers, overlay = overlay)
            check(src.lastModified() == stamp && src.length() == 66061086L)
            return JointLayerZ6(
                src, stamp, overlay, fill, result.reason,
                result.detectionMs, result.outputMs, (System.nanoTime() - start) * 1.0e-6
            )
        }
    }
}
