package com.sharp.qnn.ui.preview

import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

/** CPU-only sparse visibility estimate. One fixed, additive background layer per preview. */
internal object DeviceFill {
    const val COUNT = 1179648
    const val MAX = 12000
    private const val BLOCK = 8192
    private const val HEAD = 670
    private const val SIZE = 66061086L
    private val layout = ("x y z f_dc_0 f_dc_1 f_dc_2 opacity scale_0 scale_1 scale_2 rot_0 rot_1 rot_2 rot_3")
        .split(" ").joinToString("") { "property float $it\n" }
    class Result(val header: ByteArray, val extra: ByteArray, val cap: Float)
    fun generate(file: File, local: Boolean = false): Result? = RandomAccessFile(file, "r").use { input ->
        if (input.length()!=SIZE) return null
        val header = ByteArray(HEAD).also { input.readFully(it) }.toString(Charsets.US_ASCII)
        if (!header.startsWith("ply\nformat binary_little_endian 1.0\nelement vertex $COUNT\n"+layout) ||
            !header.endsWith("end_header\n")) return null
        input.seek(SIZE-128)
        val tail=ByteBuffer.wrap(ByteArray(128).also { input.readFully(it) }).order(ByteOrder.LITTLE_ENDIAN)
        val w=tail.getInt(100)
        val h=tail.getInt(104)
        if (w !in 64..65536 || h !in 64..65536) return null
        val scale=384f/max(w,h)
        val f=tail.getFloat(80)*scale
        if (f !in 60f..5000f || abs(tail.getFloat(64)*scale-f)>.01f) return null
        val bytes=ByteArray(BLOCK*56)
        val floats=ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        val p=FloatArray(BLOCK*14)
        val depths=FloatArray(9216)
        var n=0
        input.seek(HEAD.toLong())
        repeat(COUNT/2/BLOCK) {
            input.readFully(bytes)
            floats.position(0)
            floats.get(p)
            for(i in 0 until BLOCK step 64) {
                val z=p[i*14+2]
                if(z in .0001f..1e6f) depths[n++]=z
            }
        }
        if(n<8000) return null
        depths.sort(0,n)
        val near=depths[n/20]
        val center = if(local) Grid((w*scale).roundToInt(),(h*scale).roundToInt(),f,0f,0f) else null
        val grids=arrayOf(0f to .50f, -.038f to .42f, .038f to .42f).map {
            Grid((w*scale).roundToInt(),(h*scale).roundToInt(),f,it.first*near,it.second*near)
        }
        input.seek(HEAD.toLong())
        repeat(COUNT/BLOCK) {
            input.readFully(bytes)
            floats.position(0)
            floats.get(p)
            center?.project(p)
            for(g in grids) g.project(p)
        }
        val out=ByteBuffer.allocate(MAX*56).order(ByteOrder.LITTLE_ENDIAN)
        val back=depths[n*999/1000]*1.20f
        for(g in grids) g.fill(out,back,center)
        if (!back.isFinite() || back>1e8f) return null
        val count=out.position()/56
        if(count==0 || count>=MAX) return null
        val updated=header.replace("element vertex $COUNT\n","element vertex ${COUNT+count}\n")
        Result(updated.toByteArray(),out.array().copyOf(out.position()),near*.50f)
    }

    private class Grid(val w:Int,val h:Int,val f:Float,val dx:Float,val dz:Float) {
        val z=FloatArray(w*h)
        val rgb=FloatArray(w*h*3)
        val mass=FloatArray(w*h)
        fun project(p:FloatArray) {
            var j=0
            while(j<p.size) {
                val i=j
                j+=14
                val d=p[i+2]-dz
                if(d<=0f || !d.isFinite() || p[i+6] < -1.5f) continue
                val k=f/d
                val u=w*.5f+(p[i]+dx)*k
                val v=h*.5f+p[i+1]*k
                if(!(u>=0 && v>=0 && u<w && v<h)) continue
                val a=v.toInt()*w+u.toInt()
                mass[a]+=if(p[i+6]>0) 1f else .3f
                if(z[a]!=0f && z[a]<=d) continue
                if(p[i+3] !in -2f..2f || p[i+4] !in -2f..2f || p[i+5] !in -2f..2f) continue
                z[a]=d
                for(c in 0..2) rgb[3*a+c]=p[i+3+c]
            }
        }
        fun fill(out:ByteBuffer,back:Float,center:Grid?) {
            val buf=FloatArray(81)
            val ids=IntArray(81)
            for(y in 5 until h-5) for(x in 5 until w-5) {
                val a=y*w+x
                if(mass[a]>0f) continue
                var filled=0
                for(j in -1..1) for(i in -1..1) if(mass[a+j*w+i]>0) filled++
                if(filled>5) continue
                var n=0
                for(j in -4..4) for(i in -4..4) {
                    val b=a+j*w+i
                    if(z[b]>0 && mass[b]>=1f) { buf[n]=z[b];ids[n++]=b }
                }
                if(n<7) continue
                buf.sort(0,n)
                val depth=buf[3*n/4]
                val edge=depth>buf[n/4]*1.09f
                val target=if(edge) depth else buf[n/2]
                var r=0f;var g=0f;var b=0f;var total=0f;var diff=0f;var support=0
                for(i in 0 until n) {
                    val id=ids[i]
                    if(abs(z[id]-target)>.055f*target) continue
                    val weight=1f/(1+abs(id%w-x)+abs(id/w-y))
                    val k=id*3
                    r+=weight*rgb[k];g+=weight*rgb[k+1];b+=weight*rgb[k+2]
                    total+=weight
                    support++
                }
                if(support<5) continue
                r/=total;g/=total;b/=total
                for(i in 0 until n) {
                    val id=ids[i]
                    if(abs(z[id]-target)>.055f*target) continue
                    val k=id*3
                    diff+=max(abs(rgb[k]-r),max(abs(rgb[k+1]-g),abs(rgb[k+2]-b)))
                }
                if(diff/support>.45f) continue
                val zz=if(center==null) max(back,(target+dz)*1.15f) else min(back,(target+dz)*1.25f)
                val ray=(zz-dz)/f
                if (center != null) {
                    if (ray <= 1e-6f) continue
                    val u=(w*.5f+((x+.5f-w*.5f)*ray-dx)*f/zz).toInt()
                    val v=(h*.5f+(y+.5f-h*.5f)*ray*f/zz).toInt()
                    if (u in 0 until w && v in 0 until h) {
                        var front=Float.POSITIVE_INFINITY
                        for (yy in max(0,v-1)..min(h-1,v+1)) for (xx in max(0,u-1)..min(w-1,u+1)) {
                            val id=yy*w+xx
                            if (center.z[id]>0 && center.mass[id]>=.3f) front=min(front,center.z[id])
                        }
                        if (front.isFinite() && zz<front*1.12f) continue
                    }
                }
                val sigma=ln(ray*(if(center==null) .88f else .78f))
                if(!sigma.isFinite() || !zz.isFinite() || zz>1e8f) continue
                if(out.remaining()<56) return
                out.putFloat((x+.5f-w*.5f)*ray-dx).putFloat((y+.5f-h*.5f)*ray).putFloat(zz)
                out.putFloat(r).putFloat(g).putFloat(b).putFloat(.65f)
                repeat(3) { out.putFloat(sigma) }
                out.putFloat(1f).putFloat(0f).putFloat(0f).putFloat(0f)
            }
        }
    }
}
