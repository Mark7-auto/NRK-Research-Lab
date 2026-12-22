// C-04C local HTTP server bound strictly to 127.0.0.1 on independent ephemeral port.
// Serves read-only production viewer HTML/CSS/JS + C04B_1 experimental virtual-camera/controls (read-only reference)
// + 5 authorized PLY inputs. Writes ONLY to experiments/C04C/{renders,masks,data,logs,videos}.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, '..', '..', '..');
const expDir = path.resolve(here, '..');
const prodViewerDir = path.join(repoRoot, 'ML-SHARP', 'workspace', 'vendor', 'ML-Sharp-QNN', 'app', 'src', 'main', 'assets', 'viewer');
const c04b1SrcDir = path.join(repoRoot, 'experiments', 'C04B_1', 'src');

const PLYS = {"10raw": "G:\\NRK-Spatial\\ML-SHARP\\outputs\\dimensity\\test_10_portrait.ply", "10auto": "G:\\NRK-Spatial\\experiments\\C04F\\data\\10.ply", "15raw": "G:\\NRK-Spatial\\ML-SHARP\\outputs\\dimensity\\test_15_studio.ply", "15auto": "G:\\NRK-Spatial\\experiments\\C04F\\data\\15.ply", "02raw": "G:\\NRK-Spatial\\ML-SHARP\\outputs\\dimensity\\test_02_macro.ply", "02auto": "G:\\NRK-Spatial\\experiments\\C04F\\data\\02.ply", "06raw": "G:\\NRK-Spatial\\ML-SHARP\\outputs\\quality-compare\\windows-fp32\\06_architecture_blue_sky\\06_architecture_blue_sky.ply", "06auto": "G:\\NRK-Spatial\\experiments\\C04F\\data\\06.ply"};
const scalarSizes = { char: 1, int8: 1, uchar: 1, uint8: 1, short: 2, int16: 2, ushort: 2, uint16: 2, int: 4, int32: 4, uint: 4, uint32: 4, float: 4, float32: 4, double: 8, float64: 8 };
for (const k of ['10','15','02','06']) PLYS[k+'safe']=path.join(expDir,'data',k+'safe.ply');
function readPlyCamera(file) {
    const fd = fs.openSync(file, 'r');
    try {
        const hb = Buffer.alloc(16 * 1024);
        const n = fs.readSync(fd, hb, 0, hb.length, 0);
        const text = hb.subarray(0, n).toString('latin1');
        const endIdx = text.indexOf('end_header');
        const headerEnd = text.indexOf('\n', endIdx) + 1;
        const elements = []; let cur = null;
        for (const raw of text.slice(0, headerEnd).split(/\r?\n/)) {
            const p = raw.trim().split(/\s+/);
            if (!p[0]) continue;
            if (p[0] === 'element') { cur = { name: p[1], count: parseInt(p[2], 10), stride: 0 }; elements.push(cur); }
            else if (p[0] === 'property' && cur) cur.stride += scalarSizes[p[1]] || 0;
        }
        let off = headerEnd, fx = null, fy = null, width = null, height = null;
        const buf = Buffer.alloc(64);
        for (const el of elements) {
            if (el.name === 'intrinsic' && el.count * el.stride >= 36) { fs.readSync(fd, buf, 0, 36, off); fx = buf.readFloatLE(0); fy = buf.readFloatLE(16); }
            else if (el.name === 'image_size' && el.count * el.stride >= 8) { fs.readSync(fd, buf, 0, 8, off); width = buf.readInt32LE(0); height = buf.readInt32LE(4); }
            off += el.count * el.stride;
        }
        return { fovY: 2 * Math.atan(height / (2 * fy)) * 180 / Math.PI, fovX: 2 * Math.atan(width / (2 * fx)) * 180 / Math.PI, fx, fy, width, height };
    } finally { fs.closeSync(fd); }
}

const portArg = Number(process.argv[2] || 0);
const staticTypes = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'application/javascript; charset=utf-8', '.json': 'application/json; charset=utf-8' };
const headers = { 'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Embedder-Policy': 'require-corp', 'Cross-Origin-Resource-Policy': 'same-origin' };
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
    const send = (status, type, body) => {
        res.writeHead(status, { 'Content-Type': type, 'Content-Length': body.length, 'Cache-Control': 'no-store', 'Connection': 'close', ...headers });
        res.end(req.method === 'HEAD' ? undefined : body);
    };
    if (req.method === 'POST' && urlPath === '/c04c/save') {
        const dir = url.searchParams.get('dir') || 'renders';
        const name = url.searchParams.get('name') || '';
        const allowed = new Set(['renders', 'masks', 'data', 'logs', 'videos']);
        if (!allowed.has(dir) || !/^[A-Za-z0-9_][A-Za-z0-9._-]{0,180}$/.test(name) || name.includes('..')) {
            send(400, 'application/json; charset=utf-8', Buffer.from('{"ok":false}')); return;
        }
        const td = path.join(expDir, dir);
        fs.mkdirSync(td, { recursive: true });
        const target = path.join(td, name);
        const chunks = [];
        req.on('data', (c) => chunks.push(c));
        req.on('end', () => {
            const buf = Buffer.concat(chunks);
            fs.writeFileSync(target, buf);
            send(200, 'application/json; charset=utf-8', Buffer.from(JSON.stringify({ ok: true, bytes: buf.length })));
        });
        return;
    }

    let refSample = '', refMode = '';
    try {
        if (req.headers.referer) {
            const ru = new URL(req.headers.referer);
            refSample = ru.searchParams.get('sample') || '';
            refMode = ru.searchParams.get('mode') || '';
        }
    } catch {}
    const sample = url.searchParams.get('sample') || refSample || 'test_10_portrait';
    const mode = url.searchParams.get('mode') || refMode || 't4';

    if (urlPath === '/settings.json') {
        const info = getCam(sample);
        if (!info) { send(404, 'text/plain', Buffer.from('not found')); return; }
        const fov = Number(info.cam.fovY.toFixed(2));
        send(200, 'application/json; charset=utf-8', Buffer.from(JSON.stringify({
            camera: { fov, position: [0, 0, 0], target: [0, 0, 5], startAnim: 'none', animTrack: '' },
            background: { color: [11, 11, 16, 255] },
            animTracks: [],
        })));
        return;
    }
    if (urlPath === '/scene.ply') {
        const info = getCam(sample);
        if (!info) { send(404, 'text/plain', Buffer.from('not found')); return; }
        const st = fs.statSync(info.path);
        res.writeHead(200, { 'Content-Type': 'application/octet-stream', 'Content-Length': st.size, 'Cache-Control': 'no-store', 'Connection': 'close', ...headers });
        if (req.method === 'HEAD') { res.end(); return; }
        const rs = fs.createReadStream(info.path);
        rs.pipe(res);
        res.on('close', () => rs.destroy());
        return;
    }

    const rel = urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, '');
    if (rel.includes('..')) { send(400, 'text/plain', Buffer.from('bad path')); return; }
    let filePath = null;
    if (mode === 't4' && ['controls.js', 'virtual-camera.js', 'controls.css'].includes(rel)) {
        const cand = path.join(c04b1SrcDir, rel);
        if (fs.existsSync(cand)) filePath = cand;
    }
    if (!filePath && ['index.html', 'index.css', 'index.js', 'controls.css', 'controls.js', 'virtual-camera.js'].includes(rel)) {
        filePath = path.join(prodViewerDir, rel);
    }
    if (!filePath || !fs.existsSync(filePath)) { send(404, 'text/plain', Buffer.from('not found')); return; }
    send(200, staticTypes[path.extname(filePath)] || 'application/octet-stream', fs.readFileSync(filePath));
});

server.listen(portArg, '127.0.0.1', () => {
    console.log(`C04C_SERVER_PORT=${server.address().port}`);
});

