package com.sharp.qnn.data

import java.io.Closeable
import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.Proxy
import java.net.ServerSocket
import java.net.Socket
import java.net.URL
import kotlin.concurrent.thread

/** Minimal loopback-only HTTP fixture. Allows a deliberate EOF in the middle of a fixed-size body. */
internal class LoopbackServer(private val serve: (Exchange) -> Unit) : Closeable {
    class Exchange(socket: Socket) {
        private val reader = socket.getInputStream().bufferedReader(Charsets.US_ASCII)
        val path = reader.readLine().split(' ')[1]
        val range = generateSequence { reader.readLine() }.takeWhile { it.isNotEmpty() }.toList()
            .firstOrNull { it.startsWith("Range:", true) }?.substringAfter(':')?.trim()
        val responseBody = socket.getOutputStream()
        val responseHeaders = mutableMapOf<String, String>()

        fun sendResponseHeaders(status: Int, bytes: Long) {
            val headers = buildString {
                append("HTTP/1.1 $status Test\r\nConnection: close\r\nContent-Length: ${bytes.coerceAtLeast(0)}\r\n")
                responseHeaders.forEach { (name, value) -> append("$name: $value\r\n") }
                append("\r\n")
            }
            responseBody.write(headers.toByteArray(Charsets.US_ASCII))
            responseBody.flush()
        }
    }

    private val server = ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"))
    private val runner = thread(isDaemon = true, name = "nrk-loopback") {
        while (!server.isClosed) {
            try {
                server.accept().use { socket ->
                    socket.soTimeout = 5000
                    serve(Exchange(socket))
                }
            } catch (_: IOException) {
                // The client can pause and close mid-body.
            }
        }
    }

    fun client(onResume: (ModelArtifact, Long) -> Unit = { _, _ -> }) = ModelDownloader(onResume) { url ->
        URL("http://127.0.0.1:${server.localPort}/${url.host}${url.path}")
            .openConnection(Proxy.NO_PROXY) as HttpURLConnection
    }

    override fun close() {
        server.close()
        runner.join(2000)
    }
}
