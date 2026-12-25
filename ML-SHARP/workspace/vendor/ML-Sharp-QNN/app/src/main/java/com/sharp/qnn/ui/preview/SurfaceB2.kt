package com.sharp.qnn.ui.preview

import java.io.File
import java.io.OutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

/**
 * Optional post-projection correction. Called inline after the B2 ray and scale
 * update. The scratch block is reused, so the callback must not retain it.
 */
internal fun interface SurfaceDetail {
    fun correct(v: FloatArray, off: Int, oldZ: Float)
}

/**
 * C-04Z.4 / B2-01. A geometry-only pass on fixed-layout SHARP PLYs.
 *
 * Detect on the first half (visible layer), apply a common continuous field
 * to both halves. Keep color, alpha, orientation and camera metadata intact.
 * The caller owns the output stream. The source is always opened read-only.
 * Requires no model, masks, Android classes or native dependencies.
 */
internal object SurfaceB2 {
    private const val N = 1_179_648
    private const val HEAD = 670
    private const val STRIDE = 56
    private const val TAIL = 128
    private const val BYTES = HEAD + N * STRIDE + TAIL
    private const val BATCH = 8192
    private val fields = "x y z f_dc_0 f_dc_1 f_dc_2 opacity scale_0 scale_1 scale_2 rot_0 rot_1 rot_2 rot_3"
        .split(" ").joinToString("") { "property float $it\n" }
    private val prefix = "ply\nformat binary_little_endian 1.0\nelement vertex $N\n" + fields

    data class Config(
        val gridLongEdge: Int = 192,
        val maxTilt: Double = 12.0,
        val minSupport: Double = .45,
        val minTrough: Double = 1.18,
        val minPeak: Double = 1.32,
        val minBright: Double = .055,
        val minAreaFraction: Double = .0016,
        val edgeFeather: Double = 6.0,
        val sideFeather: Double = 14.0,
        val expand: Double = 8.0,
        val sigma: Double = 1.45,
        val residualGain: Double = .82,
        val residualPx: Double = 2.0,
        val strength: Double = 1.0
    ) {
        init {
            require(gridLongEdge in 32..384 && maxTilt in 0.0..90.0 && minSupport in 0.0..1.0)
            require(minTrough in 1.0..3.0 && minPeak in 1.0..3.0 && minBright in 0.0..1.0)
            require(minAreaFraction in 0.0..1.0 && expand in 0.0..384.0)
            require(edgeFeather in .01..384.0 && sideFeather in .01..384.0)
            require(sigma in .01..12.0 && residualGain in 0.0..5.0 && residualPx in 0.0..256.0)
            require(strength in 0.0..1.0)
        }
    }

    class Result {
        var reason = "sparse"
        var tiltDeg = Double.NaN
        var inlierFraction = Double.NaN
        var seeds = 0
        var acceptedCells = 0
        var components = 0
        var modified = 0
        var detailCalls = 0
        var fit: DoubleArray? = null
        var gridCount = 0
        var detectionMs = 0.0
        var outputMs = 0.0
    }

    // Seed 42 state and stream reproduce the reference PCG64 triplet sequence.
    // The exact sample order matters for RANSAC tie resolution.
    private class Triplets {
        private var hi = 0xcea44f6798798f2auL.toLong()
        private var lo = 0xacbc7c9d68860ac8uL.toLong()
        private var cached = -1L
        private fun highProduct(x: Long, y: Long): Long {
            val mask = 0xffffffffL
            val a = x ushr 32; val b = x and mask
            val c = y ushr 32; val d = y and mask
            val t = a * d + ((b * d) ushr 32)
            val q = b * c + (t and mask)
            return a * c + (t ushr 32) + (q ushr 32)
        }
        private fun nextWord(): Long {
            if (cached >= 0L) {
                val word = cached
                cached = -1
                return word
            }
            val ml = 0x4385df649fccf645L
            val mh = 0x2360ed051fc65da4L
            val prod = lo * ml
            val next = prod + 0x66caf2e28d25abffL
            val carry = if (next.toULong() < prod.toULong()) 1 else 0
            hi = highProduct(lo, ml) + hi * ml + lo * mh + 0xfa505436c9a8416euL.toLong() + carry
            lo = next
            val raw = java.lang.Long.rotateRight(hi xor lo, (hi ushr 58).toInt())
            cached = raw ushr 32
            return raw and 0xffffffffL
        }
        private fun bounded(n: Int): Int {
            val threshold = 0x100000000L % n
            while (true) {
                val prod = nextWord() * n
                if ((prod and 0xffffffffL) >= threshold) return (prod ushr 32).toInt()
            }
        }
        fun draw(n: Int, ids: IntArray) {
            for (i in 0..2) {
                val k = n - 3 + i
                var pick = bounded(k + 1)
                for (j in 0 until i) if (ids[j] == pick) pick = k
                ids[i] = pick
            }
            for (i in 2 downTo 1) {
                val j = bounded(i + 1)
                val v = ids[i]; ids[i] = ids[j]; ids[j] = v
            }
        }
    }

    private class Plane(val a: Double, val b: Double, val c: Double) {
        fun at(x: Double, y: Double) = a*x + b*y + c
    }

    // Normal equations in centered coordinates. Fall back on singular support.
    private fun refine(x: DoubleArray, y: DoubleArray, z: DoubleArray, count: Int,
                       plane: Plane): Plane? {
        var n = 0
        var sx = 0.0; var sy = 0.0; var sz = 0.0
        var xx = 0.0; var xy = 0.0; var yy = 0.0
        var xz = 0.0; var yz = 0.0
        for (i in 0 until count) {
            val u = x[i]; val v = y[i]; val d = z[i]
            val t = plane.at(u, v)
            if (t <= 1e-6 || abs(d - t) >= .08 * t) continue
            n++; sx += u; sy += v; sz += d
            xx += u*u; xy += u*v; yy += v*v
            xz += u*d; yz += v*d
        }
        if (n < 50) return null
        xx -= sx*sx/n; yy -= sy*sy/n; xy -= sx*sy/n
        xz -= sx*sz/n; yz -= sy*sz/n
        val det = xx*yy - xy*xy
        if (abs(det) < 1e-8) return null
        val a = (xz*yy - yz*xy)/det
        val b = (yz*xx - xz*xy)/det
        return Plane(a,b,(sz - sx*a - sy*b)/n)
    }

    private fun support(x: DoubleArray, y: DoubleArray, rho: DoubleArray, count: Int, plane: Plane): Int {
        var n = 0
        for (i in 0 until count) {
            val t = plane.at(x[i],y[i])
            if (t > 1e-6 && abs(rho[i] - t) < .08 * t) n++
        }
        return n
    }

    private class Grid(val w: Int, val h: Int, val scale: Double, val fg: Double, val cfg: Config) {
        val cx = (w - 1)*.5
        val cy = (h - 1)*.5
        val z = FloatArray(w*h) { Float.POSITIVE_INFINITY }
        val light = DoubleArray(w*h)
        val samples = IntArray(w*h)
        var weight = FloatArray(0)
        var low = FloatArray(0)

        fun fit(out: Result): Plane? {
            val start = (h*.55).toInt()*w
            val x = DoubleArray(z.size-start)
            val y = DoubleArray(x.size)
            val rho = DoubleArray(x.size)
            var n = 0
            for (i in start until z.size) {
                if (!z[i].isFinite()) continue
                x[n] = i % w - cx
                y[n] = i / w - cy
                rho[n++] = (1f/z[i]).toDouble()
            }
            out.gridCount = n
            if (n < max(50.0, z.size*.15)) return null
            val rng = Triplets()
            val ids = IntArray(3)
            var best: Plane? = null
            var high = -1
            repeat(400) {
                rng.draw(n,ids)
                val i = ids[0]; val j = ids[1]; val k = ids[2]
                val dx = x[j]-x[i]; val dy = y[j]-y[i]
                val ex = x[k]-x[i]; val ey = y[k]-y[i]
                val det = dx*ey - ex*dy
                if (abs(det) < 1e-6) return@repeat
                val a = ((rho[j]-rho[i])*ey - (rho[k]-rho[i])*dy)/det
                val b = ((rho[k]-rho[i])*dx - (rho[j]-rho[i])*ex)/det
                if (b <= 0) return@repeat
                val c = rho[i] - a*x[i] - b*y[i]
                if (b*fg < .94*sqrt((a*a + b*b)*fg*fg + c*c)) return@repeat
                val p = Plane(a,b,c)
                val score = support(x,y,rho,n,p)
                if (score > high) { high = score; best = p }
            }
            out.reason = "no_plane"
            var p = best ?: return null
            out.reason = "sparse_support"
            repeat(3) { p = refine(x,y,rho,n,p) ?: return null }
            val norm = sqrt((p.a*p.a + p.b*p.b)*fg*fg + p.c*p.c)
            if (norm < 1e-7) { out.reason = "degenerate_plane"; return null }
            out.tiltDeg = Math.toDegrees(acos((p.b*fg/norm).coerceIn(-1.0,1.0)))
            out.inlierFraction = support(x,y,rho,n,p).toDouble()/n
            out.fit = doubleArrayOf(p.a,p.b,p.c)
            if (out.tiltDeg > cfg.maxTilt || out.inlierFraction < cfg.minSupport) {
                out.reason = "weak_plane"
                return null
            }
            return p
        }

        fun detect(p: Plane, out: Result): Boolean {
            val n = z.size
            val ratio = FloatArray(n) { Float.NaN }
            val valid = BooleanArray(n)
            val occ = BooleanArray(n)
            val allow = BooleanArray(n)
            val inlier = BooleanArray(n)
            val seeds = BooleanArray(n)
            for (i in 0 until n) {
                if (!z[i].isFinite()) continue
                val x = i%w; val y = i/w
                val rho = p.at(x-cx, y-cy)
                if (rho <= 1e-6) continue
                val r = (rho*z[i]).toFloat()
                ratio[i] = r
                if (y < h/2) continue
                valid[i] = true
                if (r < .90f) {
                    for (yy in max(0,y-2)..min(h-1,y+2))
                        for (xx in max(0,x-2)..min(w-1,x+2))
                            occ[yy*w+xx] = true
                }
            }
            // Bilateral support is required on the same row, even for slanted boundaries.
            for (y in h/2 until h) {
                var total = 0
                for (x in 0 until w) {
                    val i = y*w + x
                    val r = ratio[i]
                    allow[i] = valid[i] && !occ[i] && r >= .90f && r < 2.35f
                    inlier[i] = allow[i] && abs(r - 1f) < .11f
                    if (inlier[i]) total++
                }
                var left = 0
                for (x in 0 until w) {
                    val i = y*w+x
                    if (inlier[i]) left++
                    if (allow[i] && ratio[i] > cfg.minTrough.toFloat() && left >= 5 &&
                        total - left + (if (inlier[i]) 1 else 0) >= 5) {
                        seeds[i] = true
                        out.seeds++
                    }
                }
            }
            out.reason = "no_supported_bright_trough"
            if (out.seeds < max(24.0,n*cfg.minAreaFraction)) return false
            for (i in 0 until n) if (samples[i] > 0) light[i] = light[i] / samples[i]
            val accepted = BooleanArray(n)
            val queue = IntArray(n)
            val flank = DoubleArray(n)
            val core = DoubleArray(n)
            val peak = FloatArray(n)
            for (start in 0 until n) {
                if (!seeds[start]) continue
                var left = start%w; var right = left
                var top = start/w; var bottom = top
                var cursor = 0; var area = 1
                queue[0] = start
                seeds[start] = false
                while (cursor < area) {
                    val idx = queue[cursor++]
                    val x = idx%w; val y = idx/w
                    left = min(x,left); right = max(x,right)
                    top = min(y,top); bottom = max(y,bottom)
                    for (yy in max(0,y-1)..min(h-1,y+1)) {
                        for (xx in max(0,x-1)..min(w-1,x+1)) {
                            val j = yy*w+xx
                            if (seeds[j]) {
                                seeds[j] = false
                                queue[area++] = j
                            }
                        }
                    }
                }
                if (area < max(24.0,n*cfg.minAreaFraction) || min(right-left,bottom-top)<3) continue
                var nf = 0
                for (y in top..bottom) for (x in 0 until w) {
                    val i = y*w+x
                    if (inlier[i] && x >= left-w*.45 && x < right+1+w*.45) flank[nf++] = light[i]
                }
                if (nf < 30) continue
                out.components++
                for (k in 0 until area) {
                    core[k] = light[queue[k]]
                    peak[k] = ratio[queue[k]]
                }
                peak.sort(0,area)
                val q = .9*(area-1)
                val offset = q.toInt()
                val p90 = peak[offset] + (q-offset)*(peak[offset+1]-peak[offset])
                if (p90 < cfg.minPeak || median(core,area)-median(flank,nf)<cfg.minBright) continue
                for (k in 0 until area) accepted[queue[k]] = true
                out.acceptedCells += area
            }
            if (out.acceptedCells == 0) return false
            val edge = distance(allow, false)
            val dist = distance(accepted, true)
            weight = FloatArray(n)
            val numer = FloatArray(n)
            val denom = FloatArray(n)
            for (i in 0 until n) {
                weight[i] = smooth((edge[i]-.5f)/cfg.edgeFeather.toFloat()) *
                    (1f-smooth((dist[i]-cfg.expand.toFloat())/cfg.sideFeather.toFloat()))
                if (ratio[i]>.88f && ratio[i]<2.6f) {
                    numer[i] = ln(ratio[i])
                    denom[i] = 1f
                }
            }
            blur(numer); blur(denom)
            low = numer
            for (i in 0 until n) low[i] = low[i] / max(1e-6f,denom[i])
            out.reason = "supported_bright_trough"
            return true
        }

        private fun median(a: DoubleArray, n: Int): Double {
            a.sort(0,n)
            return (a[n/2] + a[(n-1)/2])*.5
        }

        // Bidirectional five-cell chamfer stencil with Euclidean cost weights.
        private fun distance(mask: BooleanArray, zero: Boolean): FloatArray {
            val a = FloatArray(z.size) { if (mask[it] == zero) 0f else 1e6f }
            val dx = intArrayOf(-1,-1,0,1,-2,2,-1,1)
            val dy = intArrayOf(0,-1,-1,-1,-1,-1,-2,-2)
            val cost = floatArrayOf(1f,1.4f,1f,1.4f,2.1969f,2.1969f,2.1969f,2.1969f)
            for (sign in intArrayOf(1,-1)) for (step in a.indices) {
                val i = if (sign == 1) step else a.size-1-step
                if (a[i] == 0f) continue
                val x = i%w; val y = i/w
                var d = a[i]
                for (j in dx.indices) {
                    val xx = x + sign*dx[j]; val yy = y + sign*dy[j]
                    if (xx in 0 until w && yy in 0 until h) d = min(d,a[yy*w+xx]+cost[j])
                }
                a[i] = d
            }
            return a
        }

        private fun reflect(x: Int, size: Int): Int {
            val period = 2*size-2
            val i = ((x%period)+period)%period
            return if (i < size) i else period-i
        }

        private fun blur(a: FloatArray) {
            val radius = (round(cfg.sigma*8 + 1).toInt() or 1)/2
            val g = DoubleArray(2*radius+1) { exp(-.5*((it-radius)/cfg.sigma).pow(2)) }
            val sum = g.sum()
            val k = FloatArray(g.size) { (g[it]/sum).toFloat() }
            val tmp = FloatArray(a.size)
            for (y in 0 until h) for (x in 0 until w) {
                var v = 0f
                for (i in k.indices) v += k[i]*a[y*w+reflect(x+i-radius,w)]
                tmp[y*w+x] = v
            }
            for (y in 0 until h) for (x in 0 until w) {
                var v = 0f
                for (i in k.indices) v += k[i]*tmp[reflect(y+i-radius,h)*w+x]
                a[y*w+x] = v
            }
        }

        private fun sample(a: FloatArray, x: Float, y: Float): Float {
            val u = x.coerceIn(0f,(w-1).toFloat())
            val v = y.coerceIn(0f,(h-1).toFloat())
            val i = min(u.toInt(),w-2); val j = min(v.toInt(),h-2)
            val fx = u-i; val fy = v-j
            val off = j*w+i
            return (a[off]*(1-fx)+a[off+1]*fx)*(1-fy) +
                   (a[off+w]*(1-fx)+a[off+w+1]*fx)*fy
        }

        fun apply(p: FloatArray, j: Int, u: Float, v: Float, plane: Plane): Boolean {
            if (v < cy) return false
            var factor = sample(weight,u,v)
            if (factor <= .0001f) return false
            val x = u-cx.toFloat(); val y = v-cy.toFloat()
            val rho = plane.at(x.toDouble(),y.toDouble())
            if (rho <= 1e-6 || rho >= 2.0) return false
            val ratio = rho*p[j+2]
            factor = (factor*smooth((ratio-.915)/.055)*smooth((2.4-ratio)/.24)*cfg.strength).toFloat()
            if (factor <= .0001f) return false
            val residual = ln(ratio)-sample(low,u,v)
            val b = max(abs(x/cx.toFloat()),abs(y/cy.toFloat()))
            val radial = hypot(x/scale.toFloat(),y/scale.toFloat())
            val limit = (cfg.residualPx.toFloat()*b*b/max(radial*(1-b),.001f)).coerceIn(.001f,.035f)
            val hp = limit*tanh(residual*cfg.residualGain/limit)
            val logScale = factor*(hp-ln(ratio))
            val k = exp(logScale).toFloat()
            if (!k.isFinite() || k<=0f) return false
            for (a in 0..2) {
                p[j+a] *= k
                p[j+7+a] += logScale.toFloat()
            }
            return true
        }
    }

    private fun smooth(t: Float): Float {
        val a = t.coerceIn(0f,1f)
        return a*a*(3-2*a)
    }
    private fun smooth(t: Double): Double {
        val a = t.coerceIn(0.0,1.0)
        return a*a*(3-2*a)
    }

    private class Reader(val src: RandomAccessFile, val grid: Grid) {
        private val bytes = ByteArray(BATCH * STRIDE)
        private val fb = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        private val p = FloatArray(BATCH * 14)
        private fun finitePoint(j: Int): Boolean {
            if (!(p[j+2]>.3f)) return false
            for (i in 0..5) if (!p[j+i].isFinite()) return false
            for (i in 7..13) if (!p[j+i].isFinite()) return false
            return true
        }

        // Operation 0: depth, 1: near-layer brightness, 2: both-layer geometry.
        fun scan(operation: Int, plane: Plane? = null, out: OutputStream? = null,
                 detail: SurfaceDetail? = null, result: Result? = null): Int {
            src.seek(HEAD.toLong())
            val g = grid
            val fg = g.fg.toFloat()
            var changed = 0
            val count = if (operation == 2) N else N/2
            repeat(count/BATCH) {
                src.readFully(bytes)
                fb.position(0)
                fb.get(p)
                val previous = changed
                var j = -14
                while (j+14 < p.size) {
                    j += 14
                    val depth = p[j+2]
                    if (operation < 2 && !(depth>.5f && p[j+6]>-.6190392f)) continue
                    if (!finitePoint(j)) continue
                    val u = g.cx.toFloat()+p[j]*fg/depth
                    val v = g.cy.toFloat()+p[j+1]*fg/depth
                    if (!(u>-.5f && v>-.5f && u<g.w-.5f && v<g.h-.5f)) continue
                    if (operation == 2) {
                        if (g.apply(p,j,u,v,plane!!)) {
                            changed++
                            if (out is GeometryPages) out.mark(j / 14)
                            if (detail != null && p[j+2] != depth) {
                                detail.correct(p,j,depth)
                                result!!.detailCalls++
                            }
                        }
                        continue
                    }
                    val i = round(v).toInt()*g.w+round(u).toInt()
                    if (operation == 0) {
                        if (depth < g.z[i]) g.z[i] = depth
                    } else if (depth <= 1.04f*g.z[i]) {
                        val luma = .5f + (.2126f*p[j+3] + .7152f*p[j+4] + .0722f*p[j+5])*.28209479f
                        g.light[i] = g.light[i] + luma.coerceIn(0f,1f)
                        g.samples[i]++
                    }
                }
                if (operation == 2) {
                    if (previous != changed) { fb.position(0); fb.put(p) }
                    out!!.write(bytes)
                }
            }
            return changed
        }
    }

    /**
     * A null output performs detection only. A valid, rejected PLY is copied unchanged.
     * The factory receives (nx, ny, nz, focal768) exactly once after the surface gate.
     * The normal points toward camera convention -coef*(fg, fg, 1)/norm.
     */
    fun process(src: File, out: OutputStream?, cfg: Config = Config(),
                createDetail: ((Double, Double, Double, Double) -> SurfaceDetail)? = null): Result =
        run(src, out, cfg, true, createDetail)

    /** Avoid a 66 MB passthrough on rejected scenes. On modified == 0 discard the
     * temporary output, which is either empty or an unchanged PLY after vertex guard.
     * Any output belongs to the caller and must be closed before handing it to fill.
     */
    fun processIfAccepted(src: File, out: OutputStream, cfg: Config = Config(),
                          createDetail: ((Double, Double, Double, Double) -> SurfaceDetail)? = null): Result =
        run(src, out, cfg, false, createDetail)

    private fun run(src: File, out: OutputStream?, cfg: Config, passthrough: Boolean,
                    createDetail: ((Double, Double, Double, Double) -> SurfaceDetail)?): Result {
        val t0 = System.nanoTime()
        val s = Result()
        RandomAccessFile(src,"r").use { f ->
            require(f.length() == BYTES.toLong()) { "Expected fixed-layout SHARP PLY" }
            val head = ByteArray(HEAD).also { f.readFully(it) }
            val header = head.toString(Charsets.US_ASCII)
            require(header.startsWith(prefix) && header.endsWith("end_header\n"))
            f.seek((BYTES-TAIL).toLong())
            val tail = ByteArray(TAIL).also { f.readFully(it) }
            val meta = ByteBuffer.wrap(tail).order(ByteOrder.LITTLE_ENDIAN)
            val w = meta.getInt(100); val h = meta.getInt(104)
            val focal = meta.getFloat(80)
            val fx = meta.getFloat(64)
            require(w in 64..65536 && h in 64..65536 && focal.isFinite() && focal>0f &&
                fx.isFinite() && abs(focal-fx)*512/max(w,h)<=.05f) { "Invalid dimensions or intrinsics" }
            val viewW = 2 * round(384.0*w/max(w,h)).toInt()
            val viewH = 2 * round(384.0*h/max(w,h)).toInt()
            val scale = cfg.gridLongEdge.toDouble()/max(viewW,viewH)
            val gw = round(viewW*scale).toInt(); val gh = round(viewH*scale).toInt()
            require(min(gw,gh)>=8) { "Extreme aspect ratio" }
            val grid = Grid(gw,gh,scale, focal.toDouble()*viewH/h*scale,cfg)
            val io = Reader(f,grid)
            io.scan(0)
            val plane = grid.fit(s)
            val approved = if (plane != null) {
                io.scan(1)
                grid.detect(plane,s)
            } else false
            val t1 = System.nanoTime()
            s.detectionMs = (t1-t0)*1e-6
            if (out != null) {
                if (approved) {
                    out.write(head)
                    val detail = if (createDetail == null) null else {
                        val nx = -plane!!.a * grid.fg
                        val ny = -plane.b * grid.fg
                        val nz = -plane.c
                        val norm = sqrt(nx*nx + ny*ny + nz*nz)
                        createDetail(nx/norm, ny/norm, nz/norm, focal.toDouble()*viewH/h)
                    }
                    s.modified = io.scan(2,plane,out,detail,s)
                    if (s.modified == 0) s.reason = "vertex_guard"
                    out.write(tail)
                } else if (passthrough) {
                    f.seek(0)
                    val buf = ByteArray(256*1024)
                    while (true) {
                        val n = f.read(buf)
                        if (n < 0) break
                        out.write(buf,0,n)
                    }
                }
                s.outputMs = (System.nanoTime()-t1)*1e-6
            }
        }
        return s
    }
}
