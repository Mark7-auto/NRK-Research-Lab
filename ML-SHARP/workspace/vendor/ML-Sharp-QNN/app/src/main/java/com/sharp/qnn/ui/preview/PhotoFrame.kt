package com.sharp.qnn.ui.preview
/** Distinguish PlayCanvas' horizontal FOV on a landscape surface from the legacy full window. */
internal class PhotoFrame private constructor(val suffix: String, val fov: Double) {
    companion object {
        fun wide(w: Int?, h: Int?, fx: Float?): PhotoFrame? {
            if (w == null || h == null || fx == null || w !in 64..65536 || h !in 64..65536 ||
                w <= h || !fx.isFinite() || fx <= 0f) return null
            val fov = Math.toDegrees(2.0 * Math.atan(w / (2.0 * fx)))
            return if (fov in 5.0..120.0) PhotoFrame("&photoSize="+w+"x"+h, fov) else null
        }
    }
}
