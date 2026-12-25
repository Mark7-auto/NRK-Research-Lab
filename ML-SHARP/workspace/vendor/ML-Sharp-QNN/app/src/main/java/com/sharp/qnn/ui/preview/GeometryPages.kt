package com.sharp.qnn.ui.preview

import java.io.OutputStream

/** A bounded, read-only-after-finish overlay, aligned to both DeviceFill scan passes.
 * Only changed vertex rows are copied. File layout is checked by SurfaceB2 first.
 * A layer is per preview, not a cache keyed by filename. */
internal class GeometryPages : OutputStream() {
    companion object {
        const val ROW = 56
        const val BLOCK = 8192
        const val PAGE = ROW * BLOCK
        const val PAGES = 1179648 / BLOCK
        const val LIMIT = 16 * 1024 * 1024
    }
    private class Page(val indices: ShortArray, val values: ByteArray)
    private val pages = arrayOfNulls<Page>(PAGES)
    private val positions = ShortArray(BLOCK)
    private var used = 0
    private var block = -1
    private var done = false
    var bytes = 0
        private set
    var count = 0
        private set
    fun mark(index: Int) {
        check(!done && block in 0 until PAGES && index in 0 until BLOCK)
        check(used == 0 || positions[used - 1].toInt() < index)
        positions[used++] = index.toShort()
    }
    override fun write(b: Int) = error("Only a checked SHARP block stream is accepted")
    override fun write(b: ByteArray, off: Int, len: Int) {
        check(!done && off == 0 && len == b.size)
        when (block) {
            -1 -> { check(len == 670); block++ }
            PAGES -> { check(len == 128 && used == 0); done = true }
            else -> {
                check(len == PAGE)
                if (used != 0) {
                    bytes += used * (ROW + 2)
                    check(bytes <= LIMIT) { "Geometry overlay exceeded memory budget" }
                    val data = ByteArray(used * ROW)
                    for (i in 0 until used)
                        System.arraycopy(b, positions[i] * ROW, data, i * ROW, ROW)
                    pages[block] = Page(positions.copyOf(used), data)
                    count += used
                    used = 0
                }
                block++
            }
        }
    }
    fun verify(expected: Int) {
        check(count == expected && (expected == 0 || done))
    }
    fun patch(block: Int, buf: ByteArray) {
        check(done && buf.size == PAGE)
        val p = pages[block] ?: return
        for (i in p.indices.indices)
            System.arraycopy(p.values, i * ROW, buf, p.indices[i] * ROW, ROW)
    }
}
