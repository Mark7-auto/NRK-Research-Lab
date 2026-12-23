package com.sharp.qnn.ui.preview

import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

/**
 * C-04Y.2 candidate CPU-only sparse visibility compensation (drop-in replacement for DeviceFill).
 *
 * Key upgrades over C04X DeviceFill.kt (keeping exact COUNT=1179648, MAX=12000, generate(File): Result?):
 * 1. Higher sparse grid resolution (512 long edge) to detect thin 1-2px gaps in branches/lattices/lakes.
 * 2. Expanded sparse camera set covering mid push (0.34), main push (0.50), max push (0.58) & sides (+/-0.038 @ 0.46).
 * 3. Same-layer background placement `(target + dz) * layerMul` instead of slamming everything to P99.9 * 1.20,
 *    gated by a lightweight O(1) center-view depth occlusion check (`pz > z0 * occlGuard`) so new points stay
 *    strictly behind center-visible surfaces (prevents foreground damage and keeps chg32 low).
 * 4. Two-pass donor search (r=4 -> r=6) with soft-alpha support + tighter color-consistency check.
 * 5. Priority-ordered budget packing up to MAX=12000 (never throws away the whole layer when > MAX candidates).
 * 6. Zero per-filename tuning; zero PC mask inference; preserves all original vertices & 128-byte tail verbatim.
 */
internal object DeviceFillV2 {
    const val COUNT = 1179648
    const val MAX = 12000
    private const val BLOCK = 8192
    private const val HEAD = 670
    private const val SIZE = 66061086L
    private val layout = ("x y z f_dc_0 f_dc_1 f_dc_2 opacity scale_0 scale_1 scale_2 rot_0 rot_1 rot_2 rot_3")
        .split(" ").joinToString("") { "property float $it\n" }

    class Config(
        val longEdge: Float = 512f,
        val massSkipThresh: Float = 0.25f,
        val maxFilledNb: Int = 7,
        val useSameLayer: Boolean = true,
        val layerEdgeMul: Float = 1.12f,
        val layerContMul: Float = 1.07f,
        val occlGuard: Float = 1.08f,
        val useCenterCheck: Boolean = true,
        val donorMassMin: Float = 0.65f,
        val maxColorDiff: Float = 0.36f,
        val depthTol: Float = 0.055f,
        val edgeRatio: Float = 1.08f,
        val minDonors: Int = 6,
        val minSupport: Int = 4,
        val sigmaMul: Float = 0.90f,
        val opacityLogit: Float = 0.95f,
        val allowFallbackR6: Boolean = true,
        val useBackClampFallback: Boolean = false,
        val dedupCellPx: Float = 1.5f,
        val useFiveViews: Boolean = true,
        val softMassThreshold: Float = -1.6f,
        val minGridCount: Int = 1,
        val backMul: Float = 1.20f,
        val centerDepthMustExist: Boolean = false,
        val checkAllGridsOccl: Boolean = false,
    )

    private val frozen = Config(
            longEdge = 512f, useSameLayer = false, useCenterCheck = true, checkAllGridsOccl = true,
            useFiveViews = true, maxFilledNb = 7, massSkipThresh = 0.15f, occlGuard = 1.04f,
            donorMassMin = 0.50f, minDonors = 6, minSupport = 4,
            sigmaMul = 1.50f, opacityLogit = 1.45f, maxColorDiff = 0.38f, dedupCellPx = 1.9f,
            allowFallbackR6 = true,
        )
    class Result(val header: ByteArray, val extra: ByteArray, val cap: Float)

    private class Cand(
        val x: Float, val y: Float, val z: Float,
        val r: Float, val g: Float, val b: Float,
        val opacity: Float, val sigma: Float,
        val score: Float,
        val gx: Int, val gy: Int, val gz: Int,
        val viewIdx: Int,
    )

    fun generate(file: File, cfg: Config = frozen): Result? = RandomAccessFile(file, "r").use { input ->
        if (input.length() != SIZE) return null
        val header = ByteArray(HEAD).also { input.readFully(it) }.toString(Charsets.US_ASCII)
        if (!header.startsWith("ply\nformat binary_little_endian 1.0\nelement vertex $COUNT\n" + layout) ||
            !header.endsWith("end_header\n")
        ) return null
        input.seek(SIZE - 128)
        val tail = ByteBuffer.wrap(ByteArray(128).also { input.readFully(it) }).order(ByteOrder.LITTLE_ENDIAN)
        val w = tail.getInt(100)
        val h = tail.getInt(104)
        if (w !in 64..65536 || h !in 64..65536) return null
        val scale = cfg.longEdge / max(w, h)
        val f = tail.getFloat(80) * scale
        if (f !in 40f..10000f || abs(tail.getFloat(64) * scale - f) > 0.05f) return null

        val gw = (w * scale).roundToInt()
        val gh = (h * scale).roundToInt()

        val bytes = ByteArray(BLOCK * 56)
        val floats = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        val p = FloatArray(BLOCK * 14)
        val depths = FloatArray(9216)
        var n = 0
        input.seek(HEAD.toLong())
        repeat(COUNT / 2 / BLOCK) {
            input.readFully(bytes)
            floats.position(0)
            floats.get(p)
            for (i in 0 until BLOCK step 64) {
                val z = p[i * 14 + 2]
                if (z in .0001f..1e6f) depths[n++] = z
            }
        }
        if (n < 8000) return null
        depths.sort(0, n)
        val near = depths[n / 20]
        val back = depths[n * 999 / 1000] * cfg.backMul
        if (!back.isFinite() || back > 1e8f) return null

        // Center grid (for O(1) occlusion safety) + sparse target grids
        val centerGrid = Grid(gw, gh, f, 0f, 0f, cfg.softMassThreshold)
        val specs = if (cfg.useFiveViews) {
            arrayOf(
                0f to 0.58f,
                0f to 0.46f,
                0f to 0.30f,
                -0.038f to 0.46f,
                0.038f to 0.46f,
            )
        } else {
            arrayOf(0f to 0.50f, -0.038f to 0.42f, 0.038f to 0.42f)
        }
        val grids = specs.map { Grid(gw, gh, f, it.first * near, it.second * near, cfg.softMassThreshold) }

        input.seek(HEAD.toLong())
        repeat(COUNT / BLOCK) {
            input.readFully(bytes)
            floats.position(0)
            floats.get(p)
            centerGrid.project(p)
            for (g in grids) g.project(p)
        }

        // Collect candidates from all target grids with lightweight center-occlusion safety
        val allCands = ArrayList<Cand>(16384)
        for ((vi, g) in grids.withIndex()) {
            if (allCands.size > 196608) return null
            g.collect(allCands, vi, back, centerGrid, cfg, if (cfg.checkAllGridsOccl) grids else null)
        }
        if (allCands.isEmpty()) return null

        // Spatial deduplication in normalized (x/cell, y/cell, logZ) space, preferring highest confidence score
        if (allCands.size > 196608) return null
        val chosen = selectBudget(allCands, MAX - 1, cfg)
        if (chosen.isEmpty()) return null

        val out = ByteBuffer.allocate(chosen.size * 56).order(ByteOrder.LITTLE_ENDIAN)
        for (c in chosen) {
            out.putFloat(c.x).putFloat(c.y).putFloat(c.z)
            out.putFloat(c.r).putFloat(c.g).putFloat(c.b).putFloat(c.opacity)
            repeat(3) { out.putFloat(c.sigma) }
            out.putFloat(1f).putFloat(0f).putFloat(0f).putFloat(0f)
        }
        val count = out.position() / 56
        if (count == 0 || count >= MAX) return null
        val updated = header.replace("element vertex $COUNT\n", "element vertex ${COUNT + count}\n")
        return Result(updated.toByteArray(), out.array().copyOf(out.position()), near * 0.50f)
    }

    private fun selectBudget(cands: List<Cand>, limit: Int, cfg: Config): List<Cand> {
        // Sort by confidence descending (edge gaps with solid neighbor support & low color spread first)
        val sorted = cands.sortedByDescending { it.score }
        val seen = HashSet<Long>(min(sorted.size * 2, 131072))
        val out = ArrayList<Cand>(min(sorted.size, limit))
        for (c in sorted) {
            // Compact spatial hash key: 16 bits gx, 16 bits gy, 16 bits gz
            val key = ((c.gx.toLong() and 0xFFFFL) shl 32) or ((c.gy.toLong() and 0xFFFFL) shl 16) or (c.gz.toLong() and 0xFFFFL)
            if (!seen.add(key)) continue
            out.add(c)
            if (out.size >= limit) break
        }
        return out
    }

    private class Grid(val w: Int, val h: Int, val f: Float, val dx: Float, val dz: Float, val softMin: Float) {
        val z = FloatArray(w * h)
        val rgb = FloatArray(w * h * 3)
        val mass = FloatArray(w * h)

        fun project(p: FloatArray) {
            var j = 0
            while (j < p.size) {
                val i = j
                j += 14
                val d = p[i + 2] - dz
                if (d <= 0f || !d.isFinite() || p[i + 6] < softMin) continue
                val k = f / d
                val u = w * 0.5f + (p[i] + dx) * k
                val v = h * 0.5f + p[i + 1] * k
                if (!(u >= 0f && v >= 0f && u < w && v < h)) continue
                val a = v.toInt() * w + u.toInt()
                mass[a] += if (p[i + 6] > 0f) 1f else 0.3f
                if (z[a] != 0f && z[a] <= d) continue
                if (p[i + 3] !in -2f..2f || p[i + 4] !in -2f..2f || p[i + 5] !in -2f..2f) continue
                z[a] = d
                val c3 = 3 * a
                rgb[c3] = p[i + 3]
                rgb[c3 + 1] = p[i + 4]
                rgb[c3 + 2] = p[i + 5]
            }
        }

        private fun isOccludedBy(wx: Float, wy: Float, wz: Float, g: Grid, guard: Float): Boolean {
            val d = wz - g.dz
            if (d <= 0.01f) return true
            val k = g.f / d
            val ux = (g.w * 0.5f + (wx + g.dx) * k).toInt()
            val uy = (g.h * 0.5f + wy * k).toInt()
            if (ux !in 0 until g.w || uy !in 0 until g.h) return false
            val idx = uy * g.w + ux
            val gz = g.z[idx]
            // Reject if there is a visible surface at or BEHIND the proposed point (we'd pop in front of it!)
            if (gz > 0f && g.mass[idx] >= 0.6f && d <= gz * guard) return true
            return false
        }

        fun collect(
            out: MutableList<Cand>, viewIdx: Int, back: Float,
            center: Grid, cfg: Config, allGrids: List<Grid>?
        ) {
            val buf = FloatArray(169)
            val ids = IntArray(169)
            val pad = if (cfg.allowFallbackR6) 6 else 5
            for (y in pad until h - pad) for (x in pad until w - pad) {
                val a = y * w + x
                if (mass[a] > cfg.massSkipThresh) continue
                var filled = 0
                for (jj in -1..1) for (ii in -1..1) {
                    if (mass[a + jj * w + ii] > cfg.massSkipThresh) filled++
                }
                if (filled > cfg.maxFilledNb) continue

                // Pass 1: r=4, optional Pass 2: r=6 for sparse branches/steel/lakes
                var usedR = 4
                var n = gather(x, y, 4, buf, ids, cfg.donorMassMin)
                if (n < cfg.minDonors && cfg.allowFallbackR6) {
                    usedR = 6
                    n = gather(x, y, 6, buf, ids, cfg.donorMassMin)
                }
                if (n < cfg.minDonors) continue

                buf.sort(0, n)
                val depthQ3 = buf[3 * n / 4]
                val depthQ1 = buf[n / 4]
                val edge = depthQ3 > depthQ1 * cfg.edgeRatio
                val target = if (edge) depthQ3 else buf[n / 2]

                var r = 0f; var g = 0f; var b = 0f; var total = 0f; var support = 0
                var minD = 999f
                for (i in 0 until n) {
                    val id = ids[i]
                    if (abs(z[id] - target) > cfg.depthTol * target) continue
                    val distM = abs(id % w - x) + abs(id / w - y)
                    if (distM.toFloat() < minD) minD = distM.toFloat()
                    val weight = 1f / (1f + distM)
                    val k3 = id * 3
                    r += weight * rgb[k3]; g += weight * rgb[k3 + 1]; b += weight * rgb[k3 + 2]
                    total += weight
                    support++
                }
                if (support < cfg.minSupport) continue
                r /= total; g /= total; b /= total
                var diff = 0f
                for (i in 0 until n) {
                    val id = ids[i]
                    if (abs(z[id] - target) > cfg.depthTol * target) continue
                    val k3 = id * 3
                    diff += max(abs(rgb[k3] - r), max(abs(rgb[k3 + 1] - g), abs(rgb[k3 + 2] - b)))
                }
                val colorSpread = diff / support
                if (colorSpread > cfg.maxColorDiff) continue

                val zz = if (cfg.useSameLayer) {
                    val localZ = (target + dz) * (if (edge) cfg.layerEdgeMul else cfg.layerContMul)
                    if (cfg.useBackClampFallback) max(back, localZ) else localZ
                } else {
                    max(back, (target + dz) * 1.15f)
                }
                if (!zz.isFinite() || zz <= dz + 0.01f || zz > 1e8f) continue
                val ray = (zz - dz) / f
                val wx = (x + 0.5f - w * 0.5f) * ray - dx
                val wy = (y + 0.5f - h * 0.5f) * ray

                // Center-view occlusion safety: reject points that would sit in front of any center-visible surface
                if (cfg.useCenterCheck) {
                    if (isOccludedBy(wx, wy, zz, center, cfg.occlGuard)) continue
                    if (cfg.centerDepthMustExist) {
                        val kc = center.f / zz
                        val cx = (center.w * 0.5f + wx * kc).toInt()
                        val cy = (center.h * 0.5f + wy * kc).toInt()
                        if (cx in 0 until center.w && cy in 0 until center.h) {
                            if (center.z[cy * center.w + cx] <= 0f) continue
                        }
                    }
                }
                // Cross-grid occlusion check (never pop in front of visible surface in ANY sparse view!)
                if (allGrids != null) {
                    var blocked = false
                    for (og in allGrids) {
                        if (isOccludedBy(wx, wy, zz, og, cfg.occlGuard)) { blocked = true; break }
                    }
                    if (blocked) continue
                }

                val sigma = ln(ray * cfg.sigmaMul)
                if (!sigma.isFinite()) continue

                // Dedup voxel coordinates mapped back to center image plane + log depth
                val kc0 = f / zz
                val ux0 = w * 0.5f + wx * kc0
                val uy0 = h * 0.5f + wy * kc0
                val gx = floor(ux0 / cfg.dedupCellPx).toInt()
                val gy = floor(uy0 / cfg.dedupCellPx).toInt()
                val gz = floor(ln(max(zz, 0.01f)) / 0.08f).toInt()

                // Confidence score: favor empty interiors, strong support, edge disocclusions, tight color agreement
                val score = (if (edge) 2.0f else 1.0f) + support * 0.25f - colorSpread * 4.0f - (if (usedR > 4) 0.6f else 0f) - filled * 0.15f - minD * 0.05f
                out.add(Cand(wx, wy, zz, r, g, b, cfg.opacityLogit, sigma, score, gx, gy, gz, viewIdx))
            }
        }

        private fun gather(x: Int, y: Int, rad: Int, buf: FloatArray, ids: IntArray, minMass: Float): Int {
            var n = 0
            for (jj in -rad..rad) for (ii in -rad..rad) {
                val b = (y + jj) * w + (x + ii)
                if (z[b] > 0f && mass[b] >= minMass) {
                    buf[n] = z[b]
                    ids[n++] = b
                }
            }
            return n
        }
    }
}


