package com.sharp.qnn.ui.preview

import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ExecutionException
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.Future
import kotlin.math.*

/**
 * C-04Z.6 (v2): HD-aware local visibility compensation with dark-foreground protection
 * and non-competing vertical/border budget reallocation.
 *
 * Preserves full compatibility with DeviceFillFast / JointLayer:
 *   - COUNT = 1179648, MAX = 12000, HEAD = 670, SIZE = 66061086L, 128-byte camera tail untouched
 *   - Consumes optional B4-01 GeometryPages overlay without modifying original PLY
 *   - Thread-count invariant (workers = 1, 2, 3 produce bitwise-identical output)
 *   - Supports clean interruption/cancellation and deterministic fallback when disabled or invalid
 *   - Zero filename branching, zero external masks/ground-truth/future frames
 *
 * Two independent, composable interventions over Z3/JF (DeviceFillFast):
 *   - Intervention A (layer ownership, mixed-boundary & dark protection):
 *       * Tracks relative depth jump, multi-view occlusion, and dark-foreground ownership
 *       * Rejects noisy mixed-boundary cross-layer spikes and tightens dark-neighbor splat radius/opacity
 *         (darkSigmaMulA=1.10, darkOpacityA=0.80) WITHOUT penalizing valid background-hole priority
 *       * Keeps AABB-tight far depth (backMul=1.12) to avoid 16-bit depth-sort bucket jitter
 *   - Intervention B (same-layer border/crack budget reallocation & dedicated rise/low strip views):
 *       * Preserves ALL 5 baseline horizontal/push views intact so mid-frame gains (dress/cat/branches) never regress
 *       * Removes pad=6 blind border (scans full frame pad=1 with clamped gather)
 *       * Adds dedicated rise (bottom-18% strip only, pitch down) and low (top-18% strip only, pitch up)
 *         views at small dz=0.20*near with inward-only r=10 clean-background extension for exposed bottom/top edges
 *       * Mild border/crack priority rebalance & sparse r=6 large-splat cap
 */
internal object DeviceFillZ6 {
    const val COUNT = 1179648
    const val MAX = 12000
    private const val BLOCK = 8192
    private const val HEAD = 670
    private const val SIZE = 66061086L
    private const val SH_C0 = 0.28209479f
    private val layout = ("x y z f_dc_0 f_dc_1 f_dc_2 opacity scale_0 scale_1 scale_2 rot_0 rot_1 rot_2 rot_3")
        .split(" ").joinToString("") { "property float $it\n" }

    const val SRC_NONE = 0
    const val SRC_X = 1
    const val SRC_Y2 = 2
    const val SRC_M3 = 3
    const val SRC_EDGE_B = 4  // Intervention B: border / rise-strip / low-strip same-layer fill

    data class Config(
        val enabled: Boolean = true,
        // Independent intervention switches (both false = exact Z3/JF baseline behavior)
        val enableA: Boolean = true,
        val enableB: Boolean = true,
        // Core sparse-grid parameters (inherited from Z3/JF)
        val longEdge: Float = 512f,
        val massSkipThresh: Float = 0.15f,
        val maxFilledNb: Int = 7,
        val donorMassMin: Float = 0.50f,
        val minDonors: Int = 6,
        val minSupport: Int = 4,
        val allowFallbackR6: Boolean = true,
        val depthTol: Float = 0.055f,
        val edgeRatio: Float = 1.08f,
        val maxColorDiff: Float = 0.38f,
        val softMassThreshold: Float = -1.6f,
        // Tight AABB-safe background depth (preserves 16-bit depth-sort stability)
        val backMul: Float = 1.12f,
        val farDepthMul: Float = 1.14f,
        // Multi-view foreground occlusion parameters
        val fgMassMin: Float = 0.30f,
        val farOcclGuard: Float = 1.04f,
        val localOcclGuard: Float = 1.72f,
        val localMinNearMul: Float = 2.40f,
        // Safe local layer (M3) strict gating
        val enableLocalM3: Boolean = true,
        val localDepthMul: Float = 1.35f,
        val localMaxBackRatio: Float = 0.85f,
        val localMaxFilled: Int = 2,
        val localMinSupport: Int = 8,
        val localMaxColorDiff: Float = 0.18f,
        val localSigmaMul: Float = 0.90f,
        val localOpacity: Float = 0.85f,
        // Fill splat appearance
        val xSigmaMul: Float = 1.46f,
        val xOpacity: Float = 1.40f,
        val y2SigmaMul: Float = 1.50f,
        val y2Opacity: Float = 1.45f,
        val edgeTightSigmaMul: Float = 1.22f,
        val edgeTightOpacity: Float = 1.10f,
        // Intervention A: dark-foreground & mixed-boundary protection
        val darkLumaThresh: Float = 0.24f,
        val darkContrastWarn: Float = 0.10f,
        val darkContrastReject: Float = 0.22f,
        val darkRejectMinFilled: Int = 5,
        val darkSigmaMul: Float = 1.15f,
        val darkOpacity: Float = 0.85f,
        val darkSigmaMulA: Float = 1.15f,     // A: preserves interior dark coverage (e.g. fur/hair)
        val darkOpacityA: Float = 0.85f,
        val darkBorderSigmaMulA: Float = 1.08f,
        val darkBorderOpacityA: Float = 0.78f,
        val mixedEdgeColorMaxA: Float = 0.30f,
        val mixedEdgeBorderColorMaxA: Float = 0.24f,
        val mixedEdgeSigmaA: Float = 1.12f,
        val mixedEdgeOpacityA: Float = 0.85f,
        val centerColorDiffWarn: Float = 0.36f,
        // Intervention B: focal-length-normalized strip views, inward edge extension & non-competing budget
        val borderBandFrac: Float = 0.12f,
        val stripFracB: Float = 0.20f,        // rise view scans bottom 20% only; low view scans top 20% only
        val borderBoostB: Float = 0.22f,
        val crackBoostB: Float = 0.14f,
        val r6MaxColorDiffB: Float = 0.34f,
        val r6SigmaCapB: Float = 1.38f,
        val edgeExtMaxColorB: Float = 0.26f,  // clean-background gate for r=10 inward border extension
        val riseDyNear: Float = 0.011f,
        val riseDzNear: Float = 0.16f,        // gentle push avoids near-foreground over-expansion hiding bottom holes
        val risePitchFracH: Float = 0.016f,   // focal-length-normalized pitch: +1.6% image height reveal on any lens
        val lowDyNear: Float = -0.011f,
        val lowDzNear: Float = 0.16f,
        val lowPitchFracH: Float = -0.016f,   // focal-length-normalized pitch: -1.6% image height reveal on any lens
        // Coarse-to-fine multi-view stratified deduplication
        val coarseDedupPx: Float = 2.05f,
        val fineDedupPx: Float = 1.45f,
        val interiorEmptyBoost: Float = 0.45f,
        // Ablation switches (both false in frozen candidate)
        val disableFgReject: Boolean = false,
        val disableColorProtect: Boolean = false,
    )

    val baselineJF = Config(enableA = false, enableB = false)
    val onlyA = Config(enableA = true, enableB = false)
    val onlyB = Config(enableA = false, enableB = true)
    val frozenAB = Config(enableA = true, enableB = true)
    val ablationNoDark = Config(enableA = true, enableB = true, disableColorProtect = true)
    val ablationNoFg = Config(enableA = true, enableB = true, disableFgReject = true)

    class Result(
        val header: ByteArray,
        val extra: ByteArray,
        val cap: Float,
        val projectMs: Double = 0.0,
        val collectMs: Double = 0.0,
        val packMs: Double = 0.0,
    )

    class Diag {
        var gw: Int = 0
        var gh: Int = 0
        var near: Float = 0f
        var back: Float = 0f
        var candTotal: Int = 0
        var chosenTotal: Int = 0
        val sourceCand = IntArray(5)    // NONE, X, Y2, M3, EDGE_B
        val sourceChosen = IntArray(5)
        var rejLowDonor: Int = 0
        var rejLowSupport: Int = 0
        var rejColorSpread: Int = 0
        var rejMixedEdge: Int = 0
        var rejFgOccl: Int = 0
        var rejDarkProtect: Int = 0
        var rejDepthBounds: Int = 0
        var rejDedupOrBudget: Int = 0
        var m3FallbackToFar: Int = 0
        var darkFallbackToLightX: Int = 0
        var borderChosen: Int = 0
        var partitionMap: ByteArray = ByteArray(0)
        var chosenDepths: FloatArray = FloatArray(0)
        var chosenSources: ByteArray = ByteArray(0)
    }

    private class Cand(
        val x: Float, val y: Float, val z: Float,
        val r: Float, val g: Float, val b: Float,
        val opacity: Float, val sigma: Float,
        val score: Float,
        val cgx: Int, val cgy: Int,
        val fgx: Int, val fgy: Int,
        val gz: Int,
        val viewIdx: Int, val src: Int,
        val px: Int, val py: Int,
        val isBorder: Boolean,
    )

    private fun dcToLuma(r: Float, g: Float, b: Float): Float {
        val sr = (0.5f + SH_C0 * r).coerceIn(0f, 1f)
        val sg = (0.5f + SH_C0 * g).coerceIn(0f, 1f)
        val sb = (0.5f + SH_C0 * b).coerceIn(0f, 1f)
        return 0.299f * sr + 0.587f * sg + 0.114f * sb
    }

    private fun checkCancelled() {
        if (Thread.currentThread().isInterrupted) throw InterruptedException("DeviceFillZ6 cancelled")
    }

    fun generate(file: File): Result? = generate(file, frozenAB, null, 1, null)

    private fun runLanes(workers: Int, pool: ExecutorService?, task: (lane: Int) -> Unit) {
        if (pool == null) {
            task(0)
            return
        }
        val pending = Array<Future<*>>(workers - 1) { idx ->
            pool.submit { task(idx + 1) }
        }
        try {
            task(0)
            for (f in pending) f.get()
        } catch (e: ExecutionException) {
            for (f in pending) f.cancel(true)
            val cause = e.cause
            if (cause is InterruptedException) {
                Thread.currentThread().interrupt()
                throw cause
            }
            if (cause is RuntimeException) throw cause
            throw RuntimeException(cause)
        } catch (e: InterruptedException) {
            for (f in pending) f.cancel(true)
            Thread.currentThread().interrupt()
            throw e
        }
    }

    fun generate(
        file: File,
        cfg: Config = frozenAB,
        diag: Diag? = null,
        workers: Int = 1,
        overlay: GeometryPages? = null,
    ): Result? {
        require(workers in 1..3)
        if (!cfg.enabled) {
            if (overlay == null) {
                val fb = DeviceFill.generate(file, local = false) ?: return null
                return Result(fb.header, fb.extra, fb.cap)
            }
            return null
        }
        checkCancelled()
        val pool = if (workers <= 1) null else Executors.newFixedThreadPool(workers - 1)
        return try {
            generateImpl(file, cfg, diag, workers, pool, overlay)
        } finally {
            pool?.shutdownNow()
        }
    }

    private fun generateImpl(
        file: File, cfg: Config, diag: Diag?, workers: Int,
        pool: ExecutorService?, overlay: GeometryPages?,
    ): Result? = RandomAccessFile(file, "r").use { input ->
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
        if (cfg.longEdge !in 16f..512f) return null
        val scale = cfg.longEdge / max(w, h)
        val f = tail.getFloat(80) * scale
        val fx = tail.getFloat(64) * scale
        if (!fx.isFinite() || !f.isFinite() || f !in 40f..10000f || abs(fx - f) > 0.05f) return null

        val gw = (w * scale).roundToInt()
        val gh = (h * scale).roundToInt()
        if (gw < 16 || gh < 16) return null

        val bytes = ByteArray(BLOCK * 56)
        val floats = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        val p = FloatArray(BLOCK * 14)
        val depths = FloatArray(9216)
        var n = 0
        input.seek(HEAD.toLong())
        repeat(COUNT / 2 / BLOCK) {
            checkCancelled()
            input.readFully(bytes)
            overlay?.patch(it, bytes)
            floats.position(0)
            floats.get(p)
            for (i in 0 until BLOCK step 64) {
                val z = p[i * 14 + 2]
                if (z.isFinite() && z in .0001f..1e6f) depths[n++] = z
            }
        }
        if (n < 8000) return null
        depths.sort(0, n)
        val near = depths[n / 20]
        val back = depths[n * 999 / 1000] * cfg.backMul
        if (!near.isFinite() || !back.isFinite() || near <= 0f || back <= 0f || back > 1e8f) return null

        // Build camera grids:
        //   Baseline (enableB=false): 6 grids (center + 5 Z3 views)
        //   Intervention B (enableB=true): preserves ALL 5 Z3 views intact + appends 2 strip-only vertical views (v5=rise bottom, v6=low top)
        val risePitchRad = (cfg.risePitchFracH * gh / f).coerceIn(-0.04f, 0.04f)
        val lowPitchRad = (cfg.lowPitchFracH * gh / f).coerceIn(-0.04f, 0.04f)
        val grids = if (!cfg.enableB) {
            arrayOf(
                Grid(gw, gh, f, 0f, 0f, 0f, 0f),
                Grid(gw, gh, f, 0f, 0f, 0.58f * near, 0f),
                Grid(gw, gh, f, 0f, 0f, 0.46f * near, 0f),
                Grid(gw, gh, f, 0f, 0f, 0.30f * near, 0f),
                Grid(gw, gh, f, -0.038f * near, 0f, 0.46f * near, 0f),
                Grid(gw, gh, f, 0.038f * near, 0f, 0.46f * near, 0f),
            )
        } else {
            arrayOf(
                Grid(gw, gh, f, 0f, 0f, 0f, 0f),                                                 // 0: center
                Grid(gw, gh, f, 0f, 0f, 0.58f * near, 0f),                                       // v0: strong push (preserved)
                Grid(gw, gh, f, 0f, 0f, 0.46f * near, 0f),                                       // v1: mid push (preserved)
                Grid(gw, gh, f, 0f, 0f, 0.30f * near, 0f),                                       // v2: light push (preserved)
                Grid(gw, gh, f, -0.038f * near, 0f, 0.46f * near, 0f),                           // v3: left slide (preserved)
                Grid(gw, gh, f, 0.038f * near, 0f, 0.46f * near, 0f),                            // v4: right slide (preserved)
                Grid(gw, gh, f, 0f, cfg.riseDyNear * near, cfg.riseDzNear * near, risePitchRad), // v5: rise bottom-20% strip
                Grid(gw, gh, f, 0f, cfg.lowDyNear * near, cfg.lowDzNear * near, lowPitchRad),    // v6: low top-20% strip
            )
        }
        val nGrids = grids.size
        val nViews = nGrids - 1

        val tProj0 = System.nanoTime()
        input.seek(HEAD.toLong())
        repeat(COUNT / BLOCK) {
            checkCancelled()
            input.readFully(bytes)
            overlay?.patch(it, bytes)
            floats.position(0)
            floats.get(p)
            runLanes(workers, pool) { lane ->
                for (idx in lane until nGrids step workers) {
                    checkCancelled()
                    grids[idx].project(p, cfg.softMassThreshold)
                }
            }
        }
        val projMs = (System.nanoTime() - tProj0) * 1e-6

        val tCol0 = System.nanoTime()
        val center = grids[0]
        val targetGrids = Array(nViews) { grids[it + 1] }
        val perView = Array(nViews) { ArrayList<Cand>(4096) }
        if (diag != null) {
            diag.gw = gw; diag.gh = gh; diag.near = near; diag.back = back
            diag.partitionMap = ByteArray(gw * gh)
        }

        val collectWorkers = if (diag == null) workers else 1
        runLanes(collectWorkers, if (diag == null) pool else null) { lane ->
            for (vi in lane until nViews step collectWorkers) {
                checkCancelled()
                targetGrids[vi].collect(perView[vi], vi, near, back, center, grids, cfg, diag)
                perView[vi].sortWith(order)
            }
        }
        val collectMs = (System.nanoTime() - tCol0) * 1e-6

        val totalCands = perView.sumOf { it.size }
        if (totalCands == 0 || totalCands > 262144) return null

        val tPack0 = System.nanoTime()
        val chosen = selectCoarseToFineBudget(perView, MAX - 1, cfg.enableB)
        if (chosen.isEmpty()) return null

        if (diag != null) {
            diag.candTotal = totalCands
            diag.chosenTotal = chosen.size
            diag.rejDedupOrBudget = totalCands - chosen.size
            diag.chosenDepths = FloatArray(chosen.size)
            diag.chosenSources = ByteArray(chosen.size)
            for (i in chosen.indices) {
                val c = chosen[i]
                diag.sourceChosen[c.src]++
                if (c.isBorder) diag.borderChosen++
                diag.chosenDepths[i] = c.z
                diag.chosenSources[i] = c.src.toByte()
                if (c.viewIdx == 0 && c.py in 0 until gh && c.px in 0 until gw) {
                    diag.partitionMap[c.py * gw + c.px] = c.src.toByte()
                }
            }
        }

        val out = ByteBuffer.allocate(chosen.size * 56).order(ByteOrder.LITTLE_ENDIAN)
        for (c in chosen) {
            out.putFloat(c.x).putFloat(c.y).putFloat(c.z)
            out.putFloat(c.r).putFloat(c.g).putFloat(c.b).putFloat(c.opacity)
            repeat(3) { out.putFloat(c.sigma) }
            out.putFloat(1f).putFloat(0f).putFloat(0f).putFloat(0f)
        }
        val packMs = (System.nanoTime() - tPack0) * 1e-6

        val count = out.position() / 56
        if (count == 0 || count >= MAX) return null
        val updated = header.replace("element vertex $COUNT\n", "element vertex ${COUNT + count}\n")
        return Result(updated.toByteArray(), out.array(), near * 0.50f, projMs, collectMs, packMs)
    }

    private val order = Comparator<Cand> { a, b ->
        var cmp = b.score.compareTo(a.score)
        if (cmp == 0) cmp = a.fgy.compareTo(b.fgy)
        if (cmp == 0) cmp = a.fgx.compareTo(b.fgx)
        if (cmp == 0) cmp = a.gz.compareTo(b.gz)
        cmp
    }

    private fun packCellKey(gx: Int, gy: Int, gz: Int): Long {
        val ox = ((gx + 4096) and 0xFFFF).toLong()
        val oy = ((gy + 4096) and 0xFFFF).toLong()
        val oz = ((gz + 4096) and 0xFFFF).toLong()
        return (ox shl 32) or (oy shl 16) or oz
    }

    private fun selectCoarseToFineBudget(
        perView: Array<ArrayList<Cand>>,
        limit: Int,
        enableB: Boolean,
    ): List<Cand> {
        // Baseline (5 views): [0, 3, 4, 1, 3, 4, 2]
        // Intervention B (7 views): preserves primary 5-view priority first, then appends v5 (rise) & v6 (low) strip slots
        val roundOrder = if (!enableB) {
            intArrayOf(0, 3, 4, 1, 3, 4, 2)
        } else {
            intArrayOf(0, 3, 4, 1, 3, 4, 2, 5, 6)
        }
        val seenCoarse = SeenCells()
        val seenFine = SeenCells()
        val out = ArrayList<Cand>(limit)

        // Pass 1: coarse uniform global coverage across all views
        val ptr1 = IntArray(perView.size)
        var progressed = true
        while (out.size < limit && progressed) {
            progressed = false
            for (vi in roundOrder) {
                if (out.size >= limit) break
                val list = perView[vi]
                var idx = ptr1[vi]
                while (idx < list.size) {
                    val c = list[idx++]
                    val cKey = packCellKey(c.cgx, c.cgy, c.gz)
                    if (seenCoarse.add(cKey)) {
                        seenFine.add(packCellKey(c.fgx, c.fgy, c.gz))
                        out.add(c)
                        progressed = true
                        break
                    }
                }
                ptr1[vi] = idx
            }
        }

        // Pass 2: fine densification with remaining budget
        if (out.size < limit) {
            val ptr2 = IntArray(perView.size)
            progressed = true
            while (out.size < limit && progressed) {
                progressed = false
                for (vi in roundOrder) {
                    if (out.size >= limit) break
                    val list = perView[vi]
                    var idx = ptr2[vi]
                    while (idx < list.size) {
                        val c = list[idx++]
                        val fKey = packCellKey(c.fgx, c.fgy, c.gz)
                        if (seenFine.add(fKey)) {
                            out.add(c)
                            progressed = true
                            break
                        }
                    }
                    ptr2[vi] = idx
                }
            }
        }
        return out
    }

    private class SeenCells {
        private val slots = LongArray(32768) { -1L }
        fun add(key: Long): Boolean {
            var pos = ((key * -7046029254386353131L) ushr 49).toInt()
            while (true) {
                val previous = slots[pos]
                if (previous == key) return false
                if (previous == -1L) {
                    slots[pos] = key
                    return true
                }
                pos = (pos + 1) and 32767
            }
        }
    }

    private class Grid(
        val w: Int, val h: Int, val f: Float,
        val dx: Float, val dy: Float, val dz: Float,
        val pitchRad: Float,
    ) {
        val z = FloatArray(w * h)
        val rgb = FloatArray(w * h * 3)
        val mass = FloatArray(w * h)
        val cosP = cos(pitchRad)
        val sinP = sin(pitchRad)
        val hasPitch = pitchRad != 0f

        fun project(p: FloatArray, softMin: Float) {
            val hw = 0.5f * w
            val hh = 0.5f * h
            var j = 0
            if (!hasPitch && dy == 0f) {
                while (j < p.size) {
                    val i = j
                    j += 14
                    val op = p[i + 6]
                    val d = p[i + 2] - dz
                    if (!(op >= softMin && d > 0f && d.isFinite())) continue
                    val k = f / d
                    val u = hw + (p[i] + dx) * k
                    val v = hh + p[i + 1] * k
                    if (!(u >= 0f && u < w && v >= 0f && v < h)) continue
                    val a = v.toInt() * w + u.toInt()
                    mass[a] += if (op > 0f) 1f else 0.3f
                    if (z[a] != 0f && d >= z[a]) continue
                    val r = p[i + 3]; val g = p[i + 4]; val b = p[i + 5]
                    if (r !in -2f..2f || g !in -2f..2f || b !in -2f..2f) continue
                    z[a] = d
                    val c = 3 * a
                    rgb[c] = r; rgb[c + 1] = g; rgb[c + 2] = b
                }
            } else {
                while (j < p.size) {
                    val i = j
                    j += 14
                    val op = p[i + 6]
                    val pz = p[i + 2]
                    if (!(op >= softMin && pz.isFinite())) continue
                    val tx = p[i] + dx
                    val ty = p[i + 1] + dy
                    val tz = pz - dz
                    val d = ty * sinP + tz * cosP
                    if (!(d > 0f && d.isFinite())) continue
                    val ry = ty * cosP - tz * sinP
                    val k = f / d
                    val u = hw + tx * k
                    val v = hh + ry * k
                    if (!(u >= 0f && u < w && v >= 0f && v < h)) continue
                    val a = v.toInt() * w + u.toInt()
                    mass[a] += if (op > 0f) 1f else 0.3f
                    if (z[a] != 0f && d >= z[a]) continue
                    val r = p[i + 3]; val g = p[i + 4]; val b = p[i + 5]
                    if (r !in -2f..2f || g !in -2f..2f || b !in -2f..2f) continue
                    z[a] = d
                    val c = 3 * a
                    rgb[c] = r; rgb[c + 1] = g; rgb[c + 2] = b
                }
            }
        }

        private class DarkProbe {
            var nearest = Float.POSITIVE_INFINITY
            var darkest = 1f
            fun sample(grid: Grid, cx: Int, cy: Int, cfg: Config) {
                var minZ = Float.POSITIVE_INFINITY
                var minL = 1f
                for (y in max(0, cy - 1)..min(grid.h - 1, cy + 1)) {
                    var a = y * grid.w + max(0, cx - 1)
                    val last = y * grid.w + min(grid.w - 1, cx + 1)
                    while (a <= last) {
                        val d = grid.z[a]
                        if (d > 0f && grid.mass[a] >= cfg.fgMassMin) {
                            val c = a * 3
                            val l = dcToLuma(grid.rgb[c], grid.rgb[c + 1], grid.rgb[c + 2])
                            if (l < cfg.darkLumaThresh) {
                                if (d < minZ) minZ = d
                                if (l < minL) minL = l
                            }
                        }
                        a++
                    }
                }
                nearest = minZ
                darkest = minL
            }
        }

        private fun isBlocked5x5(wx: Float, wy: Float, wz: Float, g: Grid, guard: Float, fgMassMin: Float): Boolean {
            val tx = wx + g.dx
            val ty = wy + g.dy
            val tz = wz - g.dz
            val d = if (g.hasPitch) ty * g.sinP + tz * g.cosP else tz
            if (d <= 0.01f) return true
            val ry = if (g.hasPitch) ty * g.cosP - tz * g.sinP else ty
            val k = g.f / d
            val ux = (g.w * 0.5f + tx * k).toInt()
            val uy = (g.h * 0.5f + ry * k).toInt()
            if (ux !in 0 until g.w || uy !in 0 until g.h) return false
            var front = Float.POSITIVE_INFINITY
            for (y in max(0, uy - 2)..min(g.h - 1, uy + 2)) {
                var a = y * g.w + max(0, ux - 2)
                val last = y * g.w + min(g.w - 1, ux + 2)
                while (a <= last) {
                    val depth = g.z[a]
                    if (depth > 0f && depth < front && g.mass[a] >= fgMassMin) front = depth
                    a++
                }
            }
            return front.isFinite() && d < front * guard
        }

        private fun isBlocked1x1(wx: Float, wy: Float, wz: Float, g: Grid, guard: Float): Boolean {
            val tx = wx + g.dx
            val ty = wy + g.dy
            val tz = wz - g.dz
            val d = if (g.hasPitch) ty * g.sinP + tz * g.cosP else tz
            if (d <= 0.01f) return true
            val ry = if (g.hasPitch) ty * g.cosP - tz * g.sinP else ty
            val k = g.f / d
            val ux = (g.w * 0.5f + tx * k).toInt()
            val uy = (g.h * 0.5f + ry * k).toInt()
            if (ux !in 0 until g.w || uy !in 0 until g.h) return false
            val idx = uy * g.w + ux
            val gz = g.z[idx]
            return gz > 0f && g.mass[idx] >= 0.6f && d <= gz * guard
        }

        private fun unprojectToWorld(x: Int, y: Int, depthView: Float, hw: Float, hh: Float, out3: FloatArray): Float {
            val ray = depthView / f
            val rx = (x + 0.5f - hw) * ray
            val ry = (y + 0.5f - hh) * ray
            if (!hasPitch && dy == 0f) {
                out3[0] = rx - dx
                out3[1] = ry
                out3[2] = depthView + dz
            } else {
                val ty = ry * cosP + depthView * sinP
                val tz = -ry * sinP + depthView * cosP
                out3[0] = rx - dx
                out3[1] = ty - dy
                out3[2] = tz + dz
            }
            return ray
        }

        fun collect(
            out: MutableList<Cand>, viewIdx: Int, near: Float, back: Float,
            center: Grid, allGrids: Array<Grid>, cfg: Config, diag: Diag?,
        ) {
            val buf = FloatArray(441) // up to r=10 inward border extension
            val ids = IntArray(441)
            val wptFar = FloatArray(3)
            val wptLoc = FloatArray(3)
            val localDark = DarkProbe()
            val centerDark = DarkProbe()

            val pad = if (cfg.enableB) 1 else (if (cfg.allowFallbackR6) 6 else 5)
            val hw = w * 0.5f
            val hh = h * 0.5f
            val borderYLo = (h * cfg.borderBandFrac).toInt()
            val borderYHi = h - borderYLo
            val borderXLo = (w * 0.08f).toInt()
            val borderXHi = w - borderXLo

            // Dedicated strip-only scanning for vertical views (v5=rise bottom 18%, v6=low top 18%)
            val isRiseStrip = cfg.enableB && (viewIdx == 5)
            val isLowStrip = cfg.enableB && (viewIdx == 6)
            val isVertStrip = isRiseStrip || isLowStrip
            val yStart = if (isRiseStrip) max(pad, (h * (1f - cfg.stripFracB)).toInt()) else pad
            val yEnd = if (isLowStrip) min(h - pad, (h * cfg.stripFracB).toInt()) else (h - pad)

            for (y in yStart until yEnd) {
                if ((y and 31) == 0) checkCancelled()
                for (x in pad until w - pad) {
                    val a = y * w + x
                    if (mass[a] > cfg.massSkipThresh) continue
                    var filled = 0
                    for (jj in -1..1) {
                        val row = (y + jj) * w + x
                        if (mass[row - 1] > cfg.massSkipThresh) filled++
                        if (mass[row] > cfg.massSkipThresh) filled++
                        if (mass[row + 1] > cfg.massSkipThresh) filled++
                    }
                    if (filled > cfg.maxFilledNb) continue

                    val inBorderBand = (y < borderYLo || y >= borderYHi || x < borderXLo || x >= borderXHi)
                    val isExtremeBorder = (y < 6 || y >= h - 6 || x < 6 || x >= w - 6)

                    var usedR = 4
                    var n = gatherClamped(x, y, 4, buf, ids, cfg.donorMassMin)
                    if (n < cfg.minDonors && cfg.allowFallbackR6) {
                        usedR = 6
                        n = gatherClamped(x, y, 6, buf, ids, cfg.donorMassMin)
                    }
                    // Intervention B: inward clean-background extension (r=10) ONLY on exposed bottom/top strip borders
                    if (n < cfg.minDonors && isVertStrip && (y >= h - 24 || y < 24)) {
                        usedR = 10
                        n = gatherInwardBorder(x, y, isRiseStrip, buf, ids, cfg.donorMassMin)
                    }
                    if (n < cfg.minDonors) {
                        if (diag != null) { diag.rejLowDonor++; diag.sourceCand[SRC_NONE]++ }
                        continue
                    }

                    buf.sort(0, n)
                    val depthQ3 = buf[3 * n / 4]
                    val depthQ1 = buf[n / 4]
                    val edge = depthQ3 > depthQ1 * cfg.edgeRatio
                    val target = if (edge) depthQ3 else buf[n / 2]

                    var r = 0f; var g = 0f; var b = 0f; var total = 0f; var support = 0
                    var minD = 999f
                    val tol = cfg.depthTol * target
                    for (i in 0 until n) {
                        val id = ids[i]
                        if (abs(z[id] - target) > tol) continue
                        val distM = abs(id % w - x) + abs(id / w - y)
                        if (distM.toFloat() < minD) minD = distM.toFloat()
                        val weight = 1f / (1f + distM)
                        val k3 = id * 3
                        r += weight * rgb[k3]; g += weight * rgb[k3 + 1]; b += weight * rgb[k3 + 2]
                        total += weight
                        ids[support++] = id
                    }
                    val reqSup = if (usedR >= 10) 5 else (if (isVertStrip || isExtremeBorder) 5 else cfg.minSupport)
                    if (support < reqSup || total <= 0f) {
                        if (diag != null) { diag.rejLowSupport++; diag.sourceCand[SRC_NONE]++ }
                        continue
                    }
                    r /= total; g /= total; b /= total
                    if (r !in -2f..2f || g !in -2f..2f || b !in -2f..2f) {
                        if (diag != null) { diag.rejColorSpread++; diag.sourceCand[SRC_NONE]++ }
                        continue
                    }

                    var diff = 0f
                    for (i in 0 until support) {
                        val id = ids[i]
                        val k3 = id * 3
                        diff += max(abs(rgb[k3] - r), max(abs(rgb[k3 + 1] - g), abs(rgb[k3 + 2] - b)))
                    }
                    val colorSpread = diff / support
                    val maxCol = when {
                        usedR >= 10 -> cfg.edgeExtMaxColorB
                        cfg.enableB && usedR > 4 -> cfg.r6MaxColorDiffB
                        cfg.enableB && (isExtremeBorder || isVertStrip) -> 0.32f
                        else -> cfg.maxColorDiff
                    }
                    if (colorSpread > maxCol) {
                        if (diag != null) { diag.rejColorSpread++; diag.sourceCand[SRC_NONE]++ }
                        continue
                    }

                    val zFarWorldTarget = max(back, (target + dz) * cfg.farDepthMul)
                    val dFarView = zFarWorldTarget - dz
                    val zLocalWorldTarget = min(back, (target + dz) * cfg.localDepthMul)
                    val dLocalView = zLocalWorldTarget - dz
                    if (!dFarView.isFinite() || dFarView <= 0.01f || zFarWorldTarget > 1e8f) {
                        if (diag != null) { diag.rejDepthBounds++; diag.sourceCand[SRC_NONE]++ }
                        continue
                    }

                    val rayFar = unprojectToWorld(x, y, dFarView, hw, hh, wptFar)
                    val wxFar = wptFar[0]; val wyFar = wptFar[1]; val zzFar = wptFar[2]
                    if (!zzFar.isFinite() || zzFar <= 0.01f || zzFar > 1e8f) {
                        if (diag != null) { diag.rejDepthBounds++; diag.sourceCand[SRC_NONE]++ }
                        continue
                    }

                    val candLuma = dcToLuma(r, g, b)

                    // Dark-foreground & mixed-boundary ownership check
                    var nearDark = false
                    var nearFgEdge = false
                    var mixedBoundaryFallback = false
                    if (!cfg.disableColorProtect || cfg.enableLocalM3) localDark.sample(this, x, y, cfg)
                    if (!cfg.disableColorProtect) {
                        val locDarkZ = localDark.nearest
                        val locDarkL = localDark.darkest
                        val localHasDarkFg = locDarkZ.isFinite() && locDarkZ < target * 0.98f

                        val kc = center.f / zzFar
                        val cx = (center.w * 0.5f + wxFar * kc).toInt()
                        val cy = (center.h * 0.5f + wyFar * kc).toInt()
                        var centerHasDarkFg = false
                        var centerDarkL = 1f
                        var centerOwnsSolid = false
                        if (cx in 0 until center.w && cy in 0 until center.h) {
                            val cid = cy * center.w + cx
                            centerDark.sample(center, cx, cy, cfg)
                            val cdz = centerDark.nearest
                            if (cdz.isFinite() && cdz < zzFar * 0.96f) {
                                centerHasDarkFg = true
                                centerDarkL = centerDark.darkest
                            }
                            if (center.z[cid] > 0f && center.mass[cid] >= 0.8f) {
                                centerOwnsSolid = true
                                val c3 = cid * 3
                                val cDiff = max(
                                    abs(center.rgb[c3] - r),
                                    max(abs(center.rgb[c3 + 1] - g), abs(center.rgb[c3 + 2] - b))
                                )
                                if (cDiff > cfg.centerColorDiffWarn) nearFgEdge = true
                            }
                        }

                        // Intervention A: on mixed depth-jump boundary with solid foreground conflict:
                        //   - reject if color variance is noisy (prevents cross-layer color bleed on branches/hair)
                        //   - otherwise locally downgrade to safe lightweight splat
                        if (cfg.enableA && edge && centerOwnsSolid && nearFgEdge && filled >= 5) {
                            val lim = if (isExtremeBorder || isVertStrip) cfg.mixedEdgeBorderColorMaxA else cfg.mixedEdgeColorMaxA
                            if (colorSpread > lim) {
                                if (diag != null) {
                                    diag.rejMixedEdge++
                                    diag.sourceCand[SRC_NONE]++
                                    if (viewIdx == 0) diag.partitionMap[a] = 5
                                }
                                continue
                            }
                            mixedBoundaryFallback = true
                        }

                        if (localHasDarkFg || centerHasDarkFg) {
                            val minDarkL = min(if (localHasDarkFg) locDarkL else 1f, if (centerHasDarkFg) centerDarkL else 1f)
                            val contrast = candLuma - minDarkL
                            val rejThr = if (cfg.enableA && (isVertStrip || isExtremeBorder)) 0.16f else cfg.darkContrastReject
                            val rejFill = if (cfg.enableA && (isVertStrip || isExtremeBorder)) 3 else cfg.darkRejectMinFilled
                            if (contrast > rejThr && filled >= rejFill) {
                                if (diag != null) {
                                    diag.rejDarkProtect++
                                    diag.sourceCand[SRC_NONE]++
                                    if (viewIdx == 0) diag.partitionMap[a] = 5
                                }
                                continue
                            }
                            if (contrast > cfg.darkContrastWarn) {
                                nearDark = true
                            }
                        }
                    }

                    // 4-way deterministic local selector: M3 -> X (light/dark-safe fallback) -> EDGE_B -> Y2
                    var chosenSrc = SRC_Y2
                    var zz = zzFar
                    var wx = wxFar
                    var wy = wyFar
                    var ray = rayFar
                    var sigmaMul = cfg.y2SigmaMul
                    var opacity = cfg.y2Opacity

                    val localDarkNearby = localDark.nearest.isFinite() && localDark.nearest < dLocalView * 1.05f
                    if (cfg.enableLocalM3 && !nearDark && !nearFgEdge && !localDarkNearby &&
                        !isExtremeBorder && !isVertStrip &&
                        usedR == 4 && filled <= cfg.localMaxFilled &&
                        support >= cfg.localMinSupport && colorSpread <= cfg.localMaxColorDiff &&
                        dLocalView.isFinite() && dLocalView > 0.01f &&
                        zLocalWorldTarget >= near * cfg.localMinNearMul && zLocalWorldTarget < back * cfg.localMaxBackRatio
                    ) {
                        val rayLoc = unprojectToWorld(x, y, dLocalView, hw, hh, wptLoc)
                        val wxLoc = wptLoc[0]; val wyLoc = wptLoc[1]; val zzLoc = wptLoc[2]
                        var localSafe = zzLoc.isFinite() && zzLoc > 0.01f
                        if (localSafe && !cfg.disableFgReject) {
                            for (gi in 0 until allGrids.size) {
                                if (isBlocked5x5(wxLoc, wyLoc, zzLoc, allGrids[gi], cfg.localOcclGuard, cfg.fgMassMin)) {
                                    localSafe = false
                                    break
                                }
                            }
                        }
                        if (localSafe) {
                            chosenSrc = SRC_M3
                            zz = zzLoc; wx = wxLoc; wy = wyLoc; ray = rayLoc
                            sigmaMul = cfg.localSigmaMul
                            opacity = cfg.localOpacity
                        } else if (diag != null) {
                            diag.m3FallbackToFar++
                        }
                    }

                    if (chosenSrc != SRC_M3) {
                        if (!cfg.disableFgReject) {
                            var blocked = false
                            for (gi in 0 until allGrids.size) {
                                if (isBlocked1x1(wxFar, wyFar, zzFar, allGrids[gi], cfg.farOcclGuard)) {
                                    blocked = true
                                    break
                                }
                            }
                            if (blocked) {
                                if (diag != null) {
                                    diag.rejFgOccl++
                                    diag.sourceCand[SRC_NONE]++
                                    if (viewIdx == 0) diag.partitionMap[a] = 4
                                }
                                continue
                            }
                        }

                        val isSmoothInterior = (!edge && usedR == 4 && filled <= 2 && colorSpread <= 0.30f)
                        if (nearDark) {
                            chosenSrc = SRC_X
                            val tightenBorder = cfg.enableA && (isExtremeBorder || isVertStrip)
                            sigmaMul = when {
                                tightenBorder -> cfg.darkBorderSigmaMulA
                                cfg.enableA -> cfg.darkSigmaMulA
                                else -> cfg.darkSigmaMul
                            }
                            opacity = when {
                                tightenBorder -> cfg.darkBorderOpacityA
                                cfg.enableA -> cfg.darkOpacityA
                                else -> cfg.darkOpacity
                            }
                            if (cfg.enableA && diag != null) diag.darkFallbackToLightX++
                        } else if (mixedBoundaryFallback) {
                            chosenSrc = SRC_X
                            sigmaMul = cfg.mixedEdgeSigmaA
                            opacity = cfg.mixedEdgeOpacityA
                            if (diag != null) diag.darkFallbackToLightX++
                        } else if (isSmoothInterior) {
                            chosenSrc = SRC_X
                            sigmaMul = cfg.xSigmaMul
                            opacity = cfg.xOpacity
                        } else if (cfg.enableB && (isExtremeBorder || isVertStrip)) {
                            chosenSrc = SRC_EDGE_B
                            sigmaMul = if (nearFgEdge) cfg.edgeTightSigmaMul else cfg.xSigmaMul
                            opacity = if (nearFgEdge) cfg.edgeTightOpacity else cfg.xOpacity
                        } else {
                            chosenSrc = SRC_Y2
                            sigmaMul = if (nearFgEdge) cfg.edgeTightSigmaMul else cfg.y2SigmaMul
                            opacity = if (nearFgEdge) cfg.edgeTightOpacity else cfg.y2Opacity
                        }
                    }

                    if (cfg.enableB && usedR > 4 && usedR < 10 && sigmaMul > cfg.r6SigmaCapB) {
                        sigmaMul = cfg.r6SigmaCapB
                    }

                    val sigma = ln(ray * sigmaMul)
                    if (!sigma.isFinite() || !zz.isFinite() || zz > 1e8f) {
                        if (diag != null) { diag.rejDepthBounds++; diag.sourceCand[SRC_NONE]++ }
                        continue
                    }

                    val kc0 = f / zz
                    val ux0 = hw + wx * kc0
                    val uy0 = hh + wy * kc0
                    val cgx = floor(ux0 / cfg.coarseDedupPx).toInt()
                    val cgy = floor(uy0 / cfg.coarseDedupPx).toInt()
                    val fgx = floor(ux0 / cfg.fineDedupPx).toInt()
                    val fgy = floor(uy0 / cfg.fineDedupPx).toInt()
                    val gz = floor(ln(max(zz, 0.01f)) / 0.08f).toInt()

                    val emptyScore = (7 - filled) * cfg.interiorEmptyBoost
                    val supScore = min(support, 12) * 0.18f
                    val modeBonus = when (chosenSrc) {
                        SRC_M3 -> 0.50f
                        SRC_X -> if (!nearDark) 0.35f else -0.15f
                        SRC_EDGE_B -> 0.45f
                        else -> if (edge) 0.90f else 0.20f
                    }
                    var bBoost = 0f
                    if (cfg.enableB) {
                        if (inBorderBand) bBoost += cfg.borderBoostB
                        if (filled in 1..4 && edge) bBoost += cfg.crackBoostB
                    }
                    val rPen = when {
                        usedR >= 10 -> 0.45f
                        usedR > 4 -> 0.60f
                        else -> 0f
                    }
                    val score = emptyScore + supScore + modeBonus + bBoost - colorSpread * 3.8f - rPen - minD * 0.05f

                    if (diag != null) diag.sourceCand[chosenSrc]++
                    if (out.size > 262144) return
                    out.add(Cand(wx, wy, zz, r, g, b, opacity, sigma, score, cgx, cgy, fgx, fgy, gz, viewIdx, chosenSrc, x, y, inBorderBand))
                }
            }
        }

        private fun gatherClamped(x: Int, y: Int, rad: Int, buf: FloatArray, ids: IntArray, minMass: Float): Int {
            var n = 0
            val y0 = max(0, y - rad)
            val y1 = min(h - 1, y + rad)
            val x0 = max(0, x - rad)
            val x1 = min(w - 1, x + rad)
            for (yy in y0..y1) {
                val row = yy * w
                for (xx in x0..x1) {
                    val b = row + xx
                    if (z[b] > 0f && mass[b] >= minMass) {
                        buf[n] = z[b]
                        ids[n++] = b
                    }
                }
            }
            return n
        }

        /** Inward-directed r=10 search strictly for exposed bottom/top strip borders. */
        private fun gatherInwardBorder(
            x: Int, y: Int, isBottom: Boolean,
            buf: FloatArray, ids: IntArray, minMass: Float,
        ): Int {
            var n = 0
            val y0 = if (isBottom) max(0, y - 16) else max(0, y - 4)
            val y1 = if (isBottom) min(h - 1, y + 4) else min(h - 1, y + 16)
            val x0 = max(0, x - 6)
            val x1 = min(w - 1, x + 6)
            for (yy in y0..y1) {
                val row = yy * w
                for (xx in x0..x1) {
                    val b = row + xx
                    if (z[b] > 0f && mass[b] >= minMass && n < buf.size) {
                        buf[n] = z[b]
                        ids[n++] = b
                    }
                }
            }
            return n
        }
    }
}
