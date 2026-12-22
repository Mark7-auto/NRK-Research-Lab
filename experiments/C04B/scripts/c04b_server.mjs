// C-04B local HTTP server for WebGL rendering & verification.
// Serves unmodified production viewer assets OR C04B experimental src/ assets,
// plus the 5 authorized PLY files by key. Does NOT scan backup directories.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, '..', '..', '..');
const expDir = path.resolve(here, '..');
const prodViewerDir = path.join(repoRoot, 'ML-SHARP', 'workspace', 'vendor', 'ML-Sharp-QNN', 'app', 'src', 'main', 'assets', 'viewer');
const c04bSrcDir = path.join(expDir, 'src');

const PLYS = {
    test_10_portrait: path.join(repoRoot, 'ML-SHARP', 'outputs', 'dimensity', 'test_10_portrait.ply'),
    test_02_macro: path.join(repoRoot, 'ML-SHARP', 'outputs', 'dimensity', 'test_02_macro.ply'),
    '06_architecture_blue_sky': path.join(repoRoot, 'ML-SHARP', 'outputs', 'quality-compare', 'windows-fp32', '06_architecture_blue_sky', '06_architecture_blue_sky.ply'),
    heic_landscape: 'G:\\NRK-Backups\\HEIC-OPPO-20261217\\landscape.ply',
    heic_portrait: 'G:\\NRK-Backups\\HEIC-OPPO-20261217\\portrait.ply',
};

const scalarSizes = {
    char: 1, int8: 1, uchar: 1, uint8: 1,
    short: 2, int16: 2, ushort: 2, uint16: 2,
    int: 4, int32: 4, uint: 4, uint32: 4,
    float: 4, float32: 4, double: 8, float64: 8,
};

function readPlyCamera(file) {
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
        const fovY = 2 * Math.atan(height / (2 * fy)) * 180 / Math.PI;
        const fovX = 2 * Math.atan(width / (2 * fx)) * 180 / Math.PI;
        return { fovY, fovX, fx, fy, cx, cy, width, height, headerEnd };
    } finally {
        fs.closeSync(fd);
    }
}

const portArg = Number(process.argv[2] || 0);
const forceC04b = process.argv.includes('--c04b');
const staticTypes = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.mjs': 'application/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
};
const safetyHeaders = {
    'Cross-Origin-Opener-Policy': 'same-origin',
    'Cross-Origin-Embedder-Policy': 'require-corp',
    'Cross-Origin-Resource-Policy': 'same-origin',
};

const camCache = new Map();
function getCam(sample) {
    if (!camCache.has(sample)) {
        const p = PLYS[sample];
        if (!p || !fs.existsSync(p)) return null;
        camCache.set(sample, { path: p, cam: readPlyCamera(p) });
    }
    return camCache.get(sample);
}

const server = http.createServer((req, res) => {
    const url = new URL(req.url || '/', 'http://127.0.0.1');
    const urlPath = url.pathname;
    const headOnly = req.method === 'HEAD';

    const send = (status, type, body) => {
        res.writeHead(status, {
            'Content-Type': type,
            'Content-Length': body.length,
            'Cache-Control': 'no-store',
            'Connection': 'close',
            ...safetyHeaders,
        });
        res.end(headOnly ? undefined : body);
    };

    if (req.method === 'POST' && urlPath === '/c04b/save') {
        const dir = url.searchParams.get('dir') || 'renders';
        const name = url.searchParams.get('name') || '';
        const allowed = new Set(['renders', 'crops', 'videos', 'data', 'logs']);
        if (!allowed.has(dir) || !/^[A-Za-z0-9_][A-Za-z0-9._-]{0,127}$/.test(name) || name.includes('..')) {
            send(400, 'application/json; charset=utf-8', Buffer.from(JSON.stringify({ ok: false })));
            return;
        }
        const targetDir = path.join(expDir, dir);
        fs.mkdirSync(targetDir, { recursive: true });
        const target = path.join(targetDir, name);
        const chunks = [];
        req.on('data', (c) => chunks.push(c));
        req.on('end', () => {
            const buf = Buffer.concat(chunks);
            fs.writeFileSync(target, buf);
            send(200, 'application/json; charset=utf-8', Buffer.from(JSON.stringify({ ok: true, bytes: buf.length, path: target })));
        });
        return;
    }

    let refSample = '';
    try {
        if (req.headers.referer) refSample = new URL(req.headers.referer).searchParams.get('sample') || '';
    } catch {}
    const sample = url.searchParams.get('sample') || refSample || 'test_10_portrait';
    const refMode = (req.headers.referer || '').includes('mode=c04b') ? 'c04b' : '';
    const mode = forceC04b ? 'c04b' : (url.searchParams.get('mode') || refMode || 'prod');
    const fovOverride = Number(url.searchParams.get('fov'));
    const bgParam = url.searchParams.get('bg') || 'default';

    if (urlPath === '/settings.json') {
        const info = getCam(sample);
        if (!info || !info.cam) { send(404, 'text/plain', Buffer.from('sample not found')); return; }
        const fov = Number.isFinite(fovOverride) && fovOverride > 0 ? fovOverride : Number(info.cam.fovY.toFixed(2));
        const bgColor = bgParam === 'black' ? [0, 0, 0, 255]
            : bgParam === 'white' ? [255, 255, 255, 255]
            : bgParam === 'magenta' ? [255, 0, 255, 255]
            : [11, 11, 16, 255];
        const body = Buffer.from(JSON.stringify({
            camera: { fov, position: [0, 0, 0], target: [0, 0, 5], startAnim: 'none', animTrack: '' },
            background: { color: bgColor },
            animTracks: [],
        }));
        send(200, 'application/json; charset=utf-8', body);
        return;
    }

    if (urlPath === '/scene.ply') {
        const info = getCam(sample);
        if (!info) { send(404, 'text/plain', Buffer.from('sample not found')); return; }
        const stat = fs.statSync(info.path);
        res.writeHead(200, {
            'Content-Type': 'application/octet-stream',
            'Content-Length': stat.size,
            'Cache-Control': 'no-store',
            'Connection': 'close',
            ...safetyHeaders,
        });
        if (headOnly) { res.end(); return; }
        const st = fs.createReadStream(info.path);
        st.pipe(res);
        res.on('close', () => st.destroy());
        return;
    }

    if (urlPath === '/c04b-harness.js') {
        const file = path.join(here, 'c04b_harness.js');
        send(200, 'application/javascript; charset=utf-8', fs.readFileSync(file));
        return;
    }

    if (urlPath.startsWith('/c04b/data/')) {
        const name = urlPath.slice('/c04b/data/'.length);
        if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(name) || name.includes('..')) {
            send(400, 'text/plain', Buffer.from('bad name')); return;
        }
        const file = path.join(expDir, 'data', name);
        if (!fs.existsSync(file)) { send(404, 'text/plain', Buffer.from('not found')); return; }
        send(200, name.endsWith('.json') ? 'application/json; charset=utf-8' : 'application/octet-stream', fs.readFileSync(file));
        return;
    }

    // Viewer files: mode=c04b prefers C04B/src/ for controls.js / virtual-camera.js / controls.css
    const rel = urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, '');
    if (rel.includes('..')) { send(400, 'text/plain', Buffer.from('bad path')); return; }
    let filePath = null;
    if (mode === 'c04b' && ['controls.js', 'virtual-camera.js', 'controls.css'].includes(rel)) {
        const cand = path.join(c04bSrcDir, rel);
        if (fs.existsSync(cand)) filePath = cand;
    }
    if (!filePath && ['index.html', 'index.css', 'index.js', 'controls.css', 'controls.js', 'virtual-camera.js'].includes(rel)) {
        filePath = path.join(prodViewerDir, rel);
    }
    if (!filePath || !fs.existsSync(filePath)) {
        send(404, 'text/plain', Buffer.from('not found'));
        return;
    }
    const ext = path.extname(filePath);
    send(200, staticTypes[ext] || 'application/octet-stream', fs.readFileSync(filePath));
});

server.listen(portArg, '127.0.0.1', () => {
    const addr = server.address();
    console.log(`C04B_SERVER_PORT=${addr.port}`);
});
