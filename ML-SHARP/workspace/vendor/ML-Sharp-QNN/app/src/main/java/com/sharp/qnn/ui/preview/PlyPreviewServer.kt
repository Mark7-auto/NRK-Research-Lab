package com.sharp.qnn.ui.preview

import android.content.Context
import java.io.File
import java.io.FileInputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean

/**
 * 预览用的极简 HTTP 服务 (只监听 127.0.0.1)。
 *
 * WebView 不允许 page 直接读取 file:// 的内容 (跨域/权限限制), 因此这里用本地回环
 * 端口把 viewer 的静态资源与 PLY 文件暴露成 http://127.0.0.1:<port>/ 下的路径。
 *
 * Minimal loopback HTTP server for the PLY preview. WebView blocks file:// fetches, so the
 * viewer page and the PLY file are served over 127.0.0.1 instead.
 */
class PlyPreviewServer(
    private val context: Context,
    private val mode: FillMode = FillMode.COVER,
    private val benchmark: Boolean = false,
    private val onLayer: (FillMode) -> Unit = {}
) {

    private var serverSocket: ServerSocket? = null
    private var acceptThread: Thread? = null
    private val generating = java.util.concurrent.atomic.AtomicReference<Thread?>()
    private val running = AtomicBoolean(false)

    @Volatile
    private var settingsBody: ByteArray = buildSettings(50.0)
    var frameSuffix: String = ""
        private set

    /** Bound port, or 0 when the server is not running. */
    @Volatile
    var port: Int = 0
        private set

    /**
     * Starts the server for [plyFile] and returns the bound port, or 0 on failure.
     * Safe to call again: the previous socket is closed first.
     */
    fun start(plyFile: File): Int {
        stop()
        return try {
            val socket = ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"))
            serverSocket = socket
            port = socket.localPort
            running.set(true)
            frameSuffix = ""
            settingsBody = buildSettings(fovFromPly(plyFile) ?: 50.0)
            acceptThread = Thread({ acceptLoop(socket, plyFile) }, "ply-preview-server").apply {
                isDaemon = true
                start()
            }
            port
        } catch (e: IOException) {
            port = 0
            0
        }
    }

    fun stop() {
        running.set(false)
        generating.getAndSet(null)?.interrupt()
        runCatching { serverSocket?.close() }
        serverSocket = null
        acceptThread = null
        port = 0
    }

    private fun acceptLoop(socket: ServerSocket, plyFile: File) {
        // Both the renderer and calibration reader must see the same immutable vertex list.
        val layer = lazy {
            val worker = Thread.currentThread()
            if (!generating.compareAndSet(null, worker)) return@lazy null
            val result = try {
                if (socket.isClosed || !running.get()) return@lazy null
                when {
                    mode == FillMode.RAW -> null
                    context.packageName == "com.sharp.qnn.lab" || com.sharp.qnn.BuildConfig.DEVICE_FILL ->
                        SpatialLayer.generate(plyFile, benchmark, mode)
                    else -> SpatialLayer.load(plyFile)
                }
            } finally {
                generating.compareAndSet(worker, null)
            }
            android.os.Handler(context.mainLooper).post {
                if (running.get() && !socket.isClosed) onLayer(result?.effectiveMode ?: FillMode.RAW)
            }
            result
        }
        while (running.get()) {
            val client = try {
                socket.accept()
            } catch (e: IOException) {
                break
            }
            Thread({ serve(client, plyFile, layer) }, "ply-preview-client").apply {
                isDaemon = true
                start()
            }
        }
    }

    private fun serve(client: Socket, plyFile: File, layer: Lazy<SpatialLayer?>) {
        try {
            client.use { socket ->
                socket.soTimeout = 10_000
                val requestLine = readLine(socket) ?: return
                val parts = requestLine.split(' ')
                if (parts.size < 2) return
                val rawPath = parts[1]
                val path = rawPath.substringBefore('?').substringBefore('#')
                val headOnly = parts[0].equals("HEAD", ignoreCase = true)
                while (true) {
                    val header = readLine(socket) ?: break
                    if (header.isEmpty()) break
                }
                when (path) {
                    "/", "/index.html" -> {
                        val body = readAsset("viewer/index.html")
                            ?: return sendText(socket, 404, "not found")
                        sendBytes(socket, "text/html; charset=utf-8", body, headOnly)
                    }
                    "/index.css" -> {
                        val body = readAsset("viewer/index.css")
                            ?: return sendText(socket, 404, "not found")
                        sendBytes(socket, "text/css; charset=utf-8", body, headOnly)
                    }
                    "/index.js" -> {
                        val body = readAsset("viewer/index.js")
                            ?: return sendText(socket, 404, "not found")
                        sendBytes(socket, "application/javascript; charset=utf-8", body, headOnly)
                    }
                    "/controls.css" -> {
                        val body = readAsset("viewer/controls.css")
                            ?: return sendText(socket, 404, "not found")
                        sendBytes(socket, "text/css; charset=utf-8", body, headOnly)
                    }
                    "/controls.js" -> {
                        val body = readAsset("viewer/controls.js")
                            ?: return sendText(socket, 404, "not found")
                        sendBytes(socket, "application/javascript; charset=utf-8", body, headOnly)
                    }
                    "/virtual-camera.js" -> {
                        val body = readAsset("viewer/virtual-camera.js")
                            ?: return sendText(socket, 404, "not found")
                        sendBytes(socket, "application/javascript; charset=utf-8", body, headOnly)
                    }
                    "/settings.json" -> sendBytes(
                        socket, "application/json; charset=utf-8", settingsBody, headOnly
                    )
                    "/scene.ply" -> sendFile(socket, plyFile, headOnly, layer.value)
                    else -> sendText(socket, 404, "not found")
                }
            }
        } catch (e: IllegalStateException) {
            // Source changed during a read. Close this response instead of mixing snapshots.
            android.util.Log.w("SpatialLab", "Preview stream invalidated")
        } catch (e: IOException) {
            // Client went away; nothing to do.
        }
    }

    private fun readAsset(name: String): ByteArray? = runCatching {
        context.assets.open(name).use { it.readBytes() }
    }.getOrNull()

    private fun buildSettings(fov: Double): ByteArray {
        val fovText = String.format(Locale.US, "%.2f", fov)
        val json = """{"camera":{"fov":$fovText,"position":[0,0,0],"target":[0,0,5],"startAnim":"none","animTrack":""},"background":{"color":[11,11,16,255]},"animTracks":[]}"""
        return json.toByteArray(Charsets.UTF_8)
    }

    /** Vertical FOV matching the SHARP PLY's embedded pinhole intrinsics. */
    private fun fovFromPly(ply: File): Double? {
        return try {
            if (!ply.isFile) return null
            FileInputStream(ply).buffered().use { input ->
                val header = StringBuilder()
                while (true) {
                    val line = readAsciiLine(input) ?: return null
                    if (line == "end_header") break
                    header.append(line).append('\n')
                    if (header.length > 64 * 1024) return null
                }
                fovFromHeader(header.toString(), input)
            }
        } catch (e: IOException) {
            null
        }
    }

    private fun fovFromHeader(header: String, input: InputStream): Double? {
        val scalarSizes = mapOf(
            "char" to 1, "int8" to 1, "uchar" to 1, "uint8" to 1,
            "short" to 2, "int16" to 2, "ushort" to 2, "uint16" to 2,
            "int" to 4, "int32" to 4, "uint" to 4, "uint32" to 4,
            "float" to 4, "float32" to 4, "double" to 8, "float64" to 8
        )
        data class Element(val name: String, val count: Int, val stride: Int)
        val elements = mutableListOf<Element>()
        var elementName = ""
        var elementCount = 0
        var stride = 0
        for (raw in header.lineSequence()) {
            val parts = raw.trim().split(Regex("\\s+"))
            when (parts.firstOrNull()) {
                "element" -> {
                    if (elementName.isNotEmpty()) elements += Element(elementName, elementCount, stride)
                    elementName = parts.getOrNull(1) ?: return null
                    elementCount = parts.getOrNull(2)?.toIntOrNull() ?: return null
                    stride = 0
                }
                "property" -> {
                    if (parts.getOrNull(1) == "list") return null
                    stride += scalarSizes[parts.getOrNull(1)] ?: return null
                }
            }
        }
        if (elementName.isNotEmpty()) elements += Element(elementName, elementCount, stride)

        var width: Int? = null
        var fx: Float? = null
        var fy: Float? = null
        var height: Int? = null
        for (element in elements) {
            val byteCount = element.count.toLong() * element.stride
            when {
                element.name == "intrinsic" && byteCount >= 36 -> {
                    val bytes = readFully(input, 36) ?: return null
                    val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
                    val values = FloatArray(9) { buffer.getFloat() }
                    fx = values[0]
                    fy = values[4]
                    if (!skipFully(input, byteCount - 36)) return null
                }
                element.name == "image_size" && byteCount >= 8 -> {
                    val bytes = readFully(input, 8) ?: return null
                    val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
                    width = buffer.getInt(0)
                    height = buffer.getInt(4)
                    if (!skipFully(input, byteCount - 8)) return null
                }
                else -> if (!skipFully(input, byteCount)) return null
            }
        }
        PhotoFrame.wide(width,height,fx)?.let {
            frameSuffix = it.suffix
            return it.fov
        }
        val focal = fy ?: return null
        val imageHeight = height ?: return null
        if (focal <= 0f || imageHeight <= 0) return null
        val fov = Math.toDegrees(2.0 * Math.atan(imageHeight / (2.0 * focal)))
        return fov.takeIf { it in 5.0..120.0 }
    }

    private fun readFully(input: InputStream, size: Int): ByteArray? {
        val bytes = ByteArray(size)
        var offset = 0
        while (offset < size) {
            val read = input.read(bytes, offset, size - offset)
            if (read <= 0) return null
            offset += read
        }
        return bytes
    }

    private fun skipFully(input: InputStream, size: Long): Boolean {
        var remaining = size
        while (remaining > 0) {
            val skipped = input.skip(remaining)
            if (skipped > 0) {
                remaining -= skipped
            } else {
                if (input.read() < 0) return false
                remaining--
            }
        }
        return true
    }

    private fun readAsciiLine(input: InputStream): String? {
        val bytes = ArrayList<Byte>(64)
        while (true) {
            val b = input.read()
            if (b == -1) return if (bytes.isEmpty()) null else String(bytes.toByteArray(), Charsets.ISO_8859_1)
            if (b == '\n'.code) break
            if (b != '\r'.code) bytes.add(b.toByte())
        }
        return String(bytes.toByteArray(), Charsets.ISO_8859_1)
    }

    private fun readLine(socket: Socket): String? {
        val input = socket.getInputStream()
        val bytes = ArrayList<Byte>(128)
        while (true) {
            val b = input.read()
            if (b == -1) return if (bytes.isEmpty()) null else String(bytes.toByteArray(), Charsets.ISO_8859_1)
            if (b == '\n'.code) break
            if (b != '\r'.code) bytes.add(b.toByte())
        }
        return String(bytes.toByteArray(), Charsets.ISO_8859_1)
    }

    private fun sendText(socket: Socket, code: Int, text: String) {
        val body = text.toByteArray()
        sendBytes(socket, "text/plain; charset=utf-8", body, false, code)
    }

    private fun sendBytes(
        socket: Socket,
        contentType: String,
        body: ByteArray,
        headOnly: Boolean,
        code: Int = 200
    ) {
        val out = socket.getOutputStream()
        writeHeaders(out, code, contentType, body.size.toLong())
        if (!headOnly) out.write(body)
        out.flush()
    }

    private fun sendFile(socket: Socket, file: File, headOnly: Boolean, layer: SpatialLayer?) {
        if (!file.isFile) return sendText(socket, 404, "not found")
        val length = layer?.length ?: file.length()
        val out = socket.getOutputStream()
        writeHeaders(out, 200, "application/octet-stream", length, layer)
        if (!headOnly) {
            if (layer != null) layer.send(file, out) else FileInputStream(file).use { input ->
                val buffer = ByteArray(64 * 1024)
                while (true) {
                    val read = input.read(buffer)
                    if (read <= 0) break
                    out.write(buffer, 0, read)
                }
            }
        }
        out.flush()
    }

    private fun writeHeaders(out: OutputStream, code: Int, contentType: String, length: Long, layer: SpatialLayer? = null) {
        val status = if (code == 200) "200 OK" else "$code Not Found"
        val header = buildString {
            append("HTTP/1.1 ").append(status).append("\r\n")
            append("Content-Type: ").append(contentType).append("\r\n")
            append("Content-Length: ").append(length).append("\r\n")
            if (layer != null) append("X-Spatial-Push: ").append(layer.pushCap).append("\r\n")
            append("Cache-Control: no-store\r\n")
            append("Connection: close\r\n")
            append("\r\n")
        }
        out.write(header.toByteArray(Charsets.ISO_8859_1))
    }
}
