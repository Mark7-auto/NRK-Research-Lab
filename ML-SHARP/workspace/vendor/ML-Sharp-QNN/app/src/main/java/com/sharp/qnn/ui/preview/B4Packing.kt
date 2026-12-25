package com.sharp.qnn.ui.preview

import kotlin.math.abs

/**
 * Optional lossless encoding step for a newly oriented SHARP Gaussian.
 * Call only for rows changed by B4Detail. Input off is a FLOAT index.
 * Supersplat stores half precision xyz and reconstructs w from the unit norm.
 * q*i, q*j and q*k reverse two local basis axes, leaving R diag(s²) Rᵀ
 * identical. Choose the equivalent with maximum |w| to avoid cancellation.
 */
internal object B4Packing {
    fun canonicalize(v: FloatArray, off: Int) {
        if (off < 0 || off > v.size - 14) return
        val at = off + 10
        val w = v[at]
        val x = v[at+1]
        val y = v[at+2]
        val z = v[at+3]
        if (!w.isFinite() || !x.isFinite() || !y.isFinite() || !z.isFinite()) return
        val aw = abs(w)
        val ax = abs(x)
        val ay = abs(y)
        val az = abs(z)
        if (aw >= ax && aw >= ay && aw >= az) {
            if (w >= 0f) return
            v[at] = -w; v[at+1] = -x; v[at+2] = -y; v[at+3] = -z
        } else if (ax >= ay && ax >= az) {
            val s = if (x > 0f) -1f else 1f
            v[at] = ax; v[at+1] = s*w; v[at+2] = s*z; v[at+3] = -s*y
        } else if (ay >= az) {
            val s = if (y > 0f) -1f else 1f
            v[at] = ay; v[at+1] = -s*z; v[at+2] = s*w; v[at+3] = s*x
        } else {
            val s = if (z > 0f) -1f else 1f
            v[at] = az; v[at+1] = s*y; v[at+2] = -s*x; v[at+3] = s*w
        }
    }
}
