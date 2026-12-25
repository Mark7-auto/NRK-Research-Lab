package com.sharp.qnn.ui.preview

import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.max

import kotlin.math.sqrt

/**
 * B4-01, geometry-only detail pass. Allocate one instance per worker / fitted plane.
 * This instance owns two reusable 3x3 scratch arrays, do not share across threads.
 *
 * Call on the derived point after ray correction, before additive fill.
 * off is a FLOAT index in an unpacked [X,Y,Z,DC0,DC1,DC2,logit,logS0..2,qW,qX,qY,qZ].
 * oldZ is the corresponding raw depth. nx,ny,nz is the unit plane normal in the same
 * SHARP frame, focal768 is the pixel focal length at long-edge 768. No point allocation.
 * Invalid inputs and unchanged depth leave all fields untouched. Color and opacity are
 * never changed. Basis permutations and signs are immaterial, compare 3D covariance.
 */
internal class B4Detail(
    val nx: Double,
    val ny: Double,
    val nz: Double,
    val focal768: Double
) {
    private val matrix = DoubleArray(9)
    private val axes = DoubleArray(9)
    private val normalSquared = nx * nx + ny * ny + nz * nz
    private val validPlane = normalSquared.isFinite() && abs(normalSquared - 1.0) < .01 &&
        focal768 > 0.0 && focal768.isFinite()

    private fun smooth(a: Double): Double = when {
        a <= 0.0 -> 0.0
        a >= 1.0 -> 1.0
        else -> a * a * (3.0 - 2.0 * a)
    }

    fun correct(v: FloatArray, off: Int, oldZ: Float) {
        if (!validPlane || off < 0 || off > v.size - 14 || oldZ <= 0f || !oldZ.isFinite()) return
        val zf = v[off + 2]
        if (oldZ == zf || zf <= 0f || !zf.isFinite()) return
        val z = zf.toDouble()
        val rx = v[off].toDouble() / z
        val ry = v[off + 1].toDouble() / z
        if (!rx.isFinite() || !ry.isFinite() || abs(rx) > 100.0 || abs(ry) > 100.0) return
        if (!v[off+3].isFinite() || !v[off+4].isFinite() || !v[off+5].isFinite() || v[off+6].isNaN()) return
        val ls0 = v[off+7].toDouble()
        val ls1 = v[off+8].toDouble()
        val ls2 = v[off+9].toDouble()
        if (!(abs(ls0) < 18.0 && abs(ls1) < 18.0 && abs(ls2) < 18.0)) return
        val w = v[off+10].toDouble()
        val x = v[off+11].toDouble()
        val y = v[off+12].toDouble()
        val t = v[off+13].toDouble()
        val q2 = w*w + x*x + y*y + t*t
        if (q2 <= 1e-10 || !q2.isFinite()) return
        val motion = abs(ln((oldZ / zf).toDouble()))
        if (!motion.isFinite()) return
        val amount = .56 * smooth(motion / .02)
        val denom = nx*rx + ny*ry + nz
        val canShear = abs(denom) > .035 && amount > .001
        val s0 = exp(ls0)
        val s1 = exp(ls1)
        val s2 = exp(ls2)
        val k = 2.0 / q2
        // Columns are the learned three axes, A = R diag(exp(log_scale)).
        var a = (1.0 - k*(y*y+t*t))*s0
        var b = k*(x*y-t*w)*s1
        var c = k*(x*t+y*w)*s2
        var d = k*(x*y+t*w)*s0
        var e = (1.0 - k*(x*x+t*t))*s1
        var f = k*(y*t-x*w)*s2
        var g = k*(x*t-y*w)*s0
        var h = k*(y*t+x*w)*s1
        var i = (1.0 - k*(x*x+y*y))*s2

        // The perspective Jacobian cancels the ray scaling already applied to A.
        // Recover the geometric-mean footprint sigma without retaining the old matrix.
        var bias = 0.0
        if (v[off+6] > -3f) {
            val ax = a-rx*g
            val ay = b-rx*h
            val az = c-rx*i
            val bx = d-ry*g
            val by = e-ry*h
            val bz = f-ry*i
            val tx = ay*bz-az*by
            val ty = az*bx-ax*bz
            val tz = ax*by-ay*bx
            val sigma = (focal768/z)*sqrt(sqrt(tx*tx+ty*ty+tz*tz))
            bias = .027 * smooth((sigma-.9)/1.2) * smooth(motion/.006)
        }
        if (!canShear && bias == 0.0) return
        val gain = exp(bias)
        if (abs(v[off]*gain) > Float.MAX_VALUE || abs(v[off+1]*gain) > Float.MAX_VALUE ||
            z*gain > Float.MAX_VALUE) return

        if (canShear) {
            // A' = A - amount * r * n^T A / (n.r). Since J*r=0 at the source,
            // this steers the footprint without broadening it in the reference view.
            val q = -amount/denom
            var u = q*(nx*a+ny*d+nz*g)
            var l = q*(nx*b+ny*e+nz*h)
            var m = q*(nx*c+ny*f+nz*i)
            val delta2 = (rx*rx+ry*ry+1.0)*(u*u+l*l+m*m)
            val cap2 = 36.0*(s0*s0+s1*s1+s2*s2)
            if (delta2 > cap2) {
                val limiter = sqrt(cap2/delta2)
                u *= limiter
                l *= limiter
                m *= limiter
            }
            a += rx*u
            b += rx*l
            c += rx*m
            d += ry*u
            e += ry*l
            f += ry*m
            g += u
            h += l
            i += m
            val s = matrix
            s[0] = a*a+b*b+c*c
            s[1] = a*d+b*e+c*f
            s[2] = a*g+b*h+c*i
            s[3] = s[1]
            s[4] = d*d+e*e+f*f
            s[5] = d*g+e*h+f*i
            s[6] = s[2]
            s[7] = s[5]
            s[8] = g*g+h*h+i*i
            decompose(v,off)
        }
        if (bias > 0.0) {
            v[off] = (v[off]*gain).toFloat()
            v[off+1] = (v[off+1]*gain).toFloat()
            v[off+2] = (z*gain).toFloat()
            v[off+7] = (v[off+7]+bias).toFloat()
            v[off+8] = (v[off+8]+bias).toFloat()
            v[off+9] = (v[off+9]+bias).toFloat()
        }
    }

    /** Symmetric Jacobi plane rotation. No arctangent, no temporary vectors. */
    private fun rotate(p: Int, q: Int, r: Int, epsilon: Double) {
        val s = matrix
        val v = axes
        val pq = s[3*p+q]
        if (abs(pq) <= epsilon) return
        val tau = (s[4*q]-s[4*p])/(2.0*pq)
        val t = (if (tau < 0.0) -1.0 else 1.0)/(abs(tau)+sqrt(1.0+tau*tau))
        val c = 1.0/sqrt(1.0+t*t)
        val b = t*c
        s[4*p] -= t*pq
        s[4*q] += t*pq
        s[3*p+q] = 0.0
        s[3*q+p] = 0.0
        val rp = s[3*r+p]
        val rq = s[3*r+q]
        s[3*r+p] = c*rp - b*rq
        s[3*p+r] = s[3*r+p]
        s[3*r+q] = b*rp + c*rq
        s[3*q+r] = s[3*r+q]
        var j = 0
        while (j < 9) {
            val a = v[j+p]
            val d = v[j+q]
            v[j+p] = c*a - b*d
            v[j+q] = b*a + c*d
            j += 3
        }
    }

    private fun decompose(v: FloatArray, off: Int) {
        val s = matrix
        val r = axes
        r[0]=1.0; r[1]=0.0; r[2]=0.0
        r[3]=0.0; r[4]=1.0; r[5]=0.0
        r[6]=0.0; r[7]=0.0; r[8]=1.0
        val eps = (s[0]+s[4]+s[8])*1e-14
        var pass = 0
        while (pass++ < 8) {
            if (max(abs(s[1]),max(abs(s[2]),abs(s[5]))) <= eps) break
            rotate(0,1,2,eps)
            rotate(0,2,1,eps)
            rotate(1,2,0,eps)
        }
        var a=0
        var b=1
        var c=2
        if (s[0] > s[4]) { a=1; b=0 }
        if (s[4*b] > s[8]) { c=b; b=2 }
        if (s[4*a] > s[4*b]) { val tmp=a; a=b; b=tmp }
        val m00=r[a]; val m10=r[a+3]; val m20=r[a+6]
        val m01=r[b]; val m11=r[b+3]; val m21=r[b+6]
        // The third column is the right-handed cross, independent of sort parity.
        val m02=m10*m21-m20*m11
        val m12=m20*m01-m00*m21
        val m22=m00*m11-m10*m01
        val qw: Double
        val qx: Double
        val qy: Double
        val qz: Double
        val tr=m00+m11+m22
        if (tr > 0.0) {
            qw=1.0+tr; qx=m21-m12; qy=m02-m20; qz=m10-m01
        } else if (m00 >= m11 && m00 >= m22) {
            qw=m21-m12; qx=1.0+m00-m11-m22; qy=m01+m10; qz=m02+m20
        } else if (m11 >= m22) {
            qw=m02-m20; qx=m01+m10; qy=1.0-m00+m11-m22; qz=m12+m21
        } else {
            qw=m10-m01; qx=m02+m20; qy=m12+m21; qz=1.0-m00-m11+m22
        }
        val inv = (if (qw < 0.0) -1.0 else 1.0)/sqrt(qw*qw+qx*qx+qy*qy+qz*qz)
        v[off+7]=(.5*ln(max(1e-16,s[4*a]))).toFloat()
        v[off+8]=(.5*ln(max(1e-16,s[4*b]))).toFloat()
        v[off+9]=(.5*ln(max(1e-16,s[4*c]))).toFloat()
        v[off+10]=(qw*inv).toFloat()
        v[off+11]=(qx*inv).toFloat()
        v[off+12]=(qy*inv).toFloat()
        v[off+13]=(qz*inv).toFloat()
    }
}
