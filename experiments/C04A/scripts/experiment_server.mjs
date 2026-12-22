// C-04A read-only experiment server: serves the production viewer assets unchanged,
// plus an experiment harness module and local-only artifact upload endpoint.
// Usage: node experiment_server.mjs <plyPath> <port> <harnessDir> <experimentDir>
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, '..', '..', '..');
const viewerDir = path.join(repoRoot, 'ML-SHARP', 'workspace', 'vendor', 'ML-Sharp-QNN', 'app', 'src', 'main', 'assets', 'viewer');

const plyPath = path.resolve(process.argv[2] || '');
const requestedPort = Number(process.argv[3] || 0);
const scriptDir = path.resolve(process.argv[4] || here);
const experimentDir = path.resolve(process.argv[5] || path.join(here, '..'));
const harnessName = 'c04a_harness.js';

if (!fs.existsSync(plyPath)) {
    console.error('usage: node experiment_server.mjs <plyPath> <port> <scriptDir> <experimentDir>');
    process.exit(2);
}

const scalarSizes = {
    char: 1, int8: 1, uchar: 1, uint8: 1,
    short: 2, int16: 2, ushort: 2, uint16: 2,
    int: 4, int32: 4, uint: 4, uint32: 4,
    float: 4, float32: 4, double: 8, float64: 8
};

function readPlyCamera(file) {
    try {
        const fd = fs.openSync(file, 'r');
        try {
            const headerBuf = Buffer.alloc(16 * 1024);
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
            let fx = null, fy = null, cx = null, cy = null, width = null, height = null;
            const buf = Buffer.alloc(64);
            for (const el of elements) {
                if (el.name === 'intrinsic' && el.count * el.stride >= 36) {
                    fs.readSync(fd, buf, 0, 36, offset);
                    fx = buf.readFloatLE(0);
                    fy = buf.readFloatLE(16);
                    cx = buf.readFloatLE(8);
                    cy = buf.readFloatLE(20);
                } else if (el.name === 'image_size' && el.count * el.stride >= 8) {
                    fs.readSync(fd, buf, 0, 8, offset);
                    width = buf.readInt32LE(0);
                    height = buf.readInt32LE(4);
                }
                offset += el.count * el.stride;
            }
            if (!(fy > 0) || !(height > 0)) return null;
            const fov = 2 * Math.atan(height / (2 * fy)) * 180 / Math.PI;
            return { fov, fx, fy, cx, cy, width, height, headerEnd };
        } finally {
            fs.closeSync(fd);
        }
    } catch (e) {
        return null;
    }
}

const camera = readPlyCamera(plyPath);
if (!camera || !(camera.fov >= 5 && camera.fov <= 120)) {
    console.error('Unable to determine FOV from PLY intrinsic/image_size');
    process.exit(2);
}
const fov = Number(camera.fov.toFixed(2));
const settings = Buffer.from(JSON.stringify({
    camera: { fov, position: [0, 0, 0], target: [0, 0, 5], startAnim: 'none', animTrack: '' },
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

const allowedDirs = new Set(['renders', 'crops', 'videos', 'data', 'logs']);
const safetyHeaders = {
    'Cross-Origin-Opener-Policy': 'same-origin',
    'Cross-Origin-Embedder-Policy': 'require-corp',
    'Cross-Origin-Resource-Policy': 'same-origin'
};

const server = http.createServer((req, res) => {
    const url = new URL(req.url || '/', 'http://127.0.0.1');
    const urlPath = url.pathname;
    const headOnly = req.method === 'HEAD';

    if (req.method === 'POST' && urlPath === '/c04a/save') {
        const dir = url.searchParams.get('dir') || 'renders';
        const name = url.searchParams.get('name') || '';
        if (!allowedDirs.has(dir) || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(name) || name.includes('..')) {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
            res.end(JSON.stringify({ ok: false, error: 'invalid target' }));
            return;
        }
        const targetDir = path.join(experimentDir, dir);
        fs.mkdirSync(targetDir, { recursive: true });
        const target = path.join(targetDir, name);
        const out = fs.createWriteStream(target);
        let total = 0;
        let failed = false;
        req.on('data', (chunk) => {
            total += chunk.length;
            if (total > 400 * 1024 * 1024) {
                failed = true;
                out.destroy();
                res.writeHead(413, { 'Content-Type': 'application/json; charset=utf-8' });
                res.end(JSON.stringify({ ok: false, error: 'body too large' }));
                req.destroy();
            }
        });
        req.pipe(out);
        out.on('finish', () => {
            if (failed) return;
            res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
            res.end(JSON.stringify({ ok: true, path: target, bytes: total }));
        });
        out.on('error', (err) => {
            if (!failed) {
                res.writeHead(500, { 'Content-Type': 'application/json; charset=utf-8' });
                res.end(JSON.stringify({ ok: false, error: String(err) }));
            }
        });
        return;
    }

    const send = (status, type, body, extra = {}) => {
        res.writeHead(status, {
            'Content-Type': type,
            'Content-Length': body.length,
            'Cache-Control': 'no-store',
            'Connection': 'close',
            ...safetyHeaders,
            ...extra
        });
        res.end(headOnly ? undefined : body);
    };

    if (urlPath === '/c04a-harness.js') {
        const file = path.join(scriptDir, harnessName);
        if (!fs.existsSync(file)) {
            send(404, 'text/plain; charset=utf-8', Buffer.from('harness not found'));
            return;
        }
        send(200, 'application/javascript; charset=utf-8', fs.readFileSync(file));
        return;
    }
    if (assets[urlPath]) {
        const [name, type] = assets[urlPath];
        send(200, type, fs.readFileSync(path.join(viewerDir, name)));
        return;
    }
    if (urlPath === '/settings.json') {
        send(200, 'application/json; charset=utf-8', settings);
        return;
    }
    if (urlPath === '/scene.ply') {
        const stat = fs.statSync(plyPath);
        res.writeHead(200, {
            'Content-Type': 'application/octet-stream',
            'Content-Length': stat.size,
            'Cache-Control': 'no-store',
            'Connection': 'close',
            ...safetyHeaders
        });
        if (headOnly) { res.end(); return; }
        const stream = fs.createReadStream(plyPath);
        stream.pipe(res);
        res.on('close', () => stream.destroy());
        return;
    }
    if (urlPath.startsWith('/c04a/data/')) {
        const name = urlPath.slice('/c04a/data/'.length);
        if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(name) || name.includes('..')) {
            send(400, 'text/plain; charset=utf-8', Buffer.from('invalid data path'));
            return;
        }
        const file = path.join(experimentDir, 'data', name);
        if (!fs.existsSync(file)) {
            send(404, 'text/plain; charset=utf-8', Buffer.from('data not found'));
            return;
        }
        send(200, name.endsWith('.json') ? 'application/json; charset=utf-8' : 'application/octet-stream', fs.readFileSync(file));
        return;
    }
    if (urlPath === '/c04a/meta') {
        const body = Buffer.from(JSON.stringify({
            ply: plyPath,
            fov,
            intrinsic: { fx: camera.fx, fy: camera.fy, cx: camera.cx, cy: camera.cy },
            imageSize: [camera.width, camera.height],
            headerEnd: camera.headerEnd
        }));
        send(200, 'application/json; charset=utf-8', body);
        return;
    }
    send(404, 'text/plain; charset=utf-8', Buffer.from('not found'));
});

server.listen(requestedPort, '127.0.0.1', () => {
    const addr = server.address();
    console.log(`PORT=${addr.port}`);
    console.log(`FOV=${fov}`);
    console.log(`PLY=${plyPath}`);
    console.log(`EXPERIMENT_DIR=${experimentDir}`);
});
