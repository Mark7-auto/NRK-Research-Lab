// Desktop replica of PlyPreviewServer.kt for browser-side verification (does not run in Android).
// Usage: node desktop_server.mjs <path-to-ply> [port]
// Prints "PORT=<port>" once listening and serves the same asset whitelist as the Kotlin server.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, '..', '..');
const viewerDir = path.join(repoRoot, 'ML-SHARP', 'workspace', 'vendor', 'ML-Sharp-QNN', 'app', 'src', 'main', 'assets', 'viewer');

const plyPath = process.argv[2];
if (!plyPath || !fs.existsSync(plyPath)) {
    console.error('usage: node desktop_server.mjs <path-to-ply> [port]');
    process.exit(2);
}
const requestedPort = Number(process.argv[3] || 0);

const scalarSizes = {
    char: 1, int8: 1, uchar: 1, uint8: 1,
    short: 2, int16: 2, ushort: 2, uint16: 2,
    int: 4, int32: 4, uint: 4, uint32: 4,
    float: 4, float32: 4, double: 8, float64: 8
};

function fovFromPly(file) {
    try {
        const fd = fs.openSync(file, 'r');
        try {
            const headerBuf = Buffer.alloc(64 * 1024);
            const n = fs.readSync(fd, headerBuf, 0, headerBuf.length, 0);
            const text = headerBuf.subarray(0, n).toString('latin1');
            const endIdx = text.indexOf('end_header');
            if (endIdx < 0) return null;
            let headerEnd = text.indexOf('\n', endIdx);
            if (headerEnd < 0) return null;
            headerEnd += 1;
            const lines = text.slice(0, headerEnd).split(/\r?\n/);
            const elements = [];
            let cur = null;
            for (const raw of lines) {
                const parts = raw.trim().split(/\s+/);
                if (!parts[0]) continue;
                if (parts[0] === 'element') {
                    cur = { name: parts[1], count: parseInt(parts[2], 10), stride: 0 };
                    elements.push(cur);
                } else if (parts[0] === 'property' && cur) {
                    if (parts[1] === 'list') return null;
                    cur.stride += scalarSizes[parts[1]] || 0;
                }
            }
            let offset = headerEnd;
            let fy = null;
            let height = null;
            const buf = Buffer.alloc(64);
            for (const el of elements) {
                if (el.name === 'intrinsic' && el.count * el.stride >= 36) {
                    fs.readSync(fd, buf, 0, 36, offset);
                    fy = buf.readFloatLE(4);
                } else if (el.name === 'image_size' && el.count * el.stride >= 8) {
                    fs.readSync(fd, buf, 0, 8, offset);
                    height = buf.readInt32LE(4);
                }
                offset += el.count * el.stride;
            }
            if (!(fy > 0) || !(height > 0)) return null;
            const fov = 2 * Math.atan(height / (2 * fy)) * 180 / Math.PI;
            return fov >= 5 && fov <= 120 ? fov : null;
        } finally {
            fs.closeSync(fd);
        }
    } catch (e) {
        return null;
    }
}

const fov = fovFromPly(plyPath) ?? 50;
const settings = Buffer.from(JSON.stringify({
    camera: { fov: Number(fov.toFixed(2)), position: [0, 0, 0], target: [0, 0, 5], startAnim: 'none', animTrack: '' },
    background: { color: [11, 11, 16, 255] },
    animTracks: []
}));

const assets = {
    '/': ['index.html', 'text/html; charset=utf-8'],
    '/index.html': ['index.html', 'text/html; charset=utf-8'],
    '/index.css': ['index.css', 'text/css; charset=utf-8'],
    '/index.js': ['index.js', 'application/javascript; charset=utf-8'],
    '/controls.css': ['controls.css', 'text/css; charset=utf-8'],
    '/controls.js': ['controls.js', 'application/javascript; charset=utf-8'],
    '/virtual-camera.js': ['virtual-camera.js', 'application/javascript; charset=utf-8']
};

const server = http.createServer((req, res) => {
    const urlPath = (req.url || '/').split('?')[0].split('#')[0];
    const headOnly = req.method === 'HEAD';
    if (assets[urlPath]) {
        const [name, type] = assets[urlPath];
        const body = fs.readFileSync(path.join(viewerDir, name));
        res.writeHead(200, { 'Content-Type': type, 'Content-Length': body.length, 'Cache-Control': 'no-store', 'Connection': 'close' });
        res.end(headOnly ? undefined : body);
        return;
    }
    if (urlPath === '/settings.json') {
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': settings.length, 'Cache-Control': 'no-store', 'Connection': 'close' });
        res.end(headOnly ? undefined : settings);
        return;
    }
    if (urlPath === '/scene.ply') {
        const stat = fs.statSync(plyPath);
        res.writeHead(200, { 'Content-Type': 'application/octet-stream', 'Content-Length': stat.size, 'Cache-Control': 'no-store', 'Connection': 'close' });
        if (headOnly) { res.end(); return; }
        const stream = fs.createReadStream(plyPath);
        stream.pipe(res);
        res.on('close', () => stream.destroy());
        return;
    }
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('not found');
});

server.listen(requestedPort, '127.0.0.1', () => {
    const addr = server.address();
    console.log(`PORT=${addr.port}`);
    console.log(`FOV=${fov.toFixed(3)}`);
    console.log(`PLY=${plyPath}`);
});
