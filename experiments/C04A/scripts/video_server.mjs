// Local-only viewer for C-04A WebM evidence (no external network).
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(process.argv[2] || '.');
const port = Number(process.argv[3] || 52840);

function html() {
    const files = fs.readdirSync(root).filter((f) => f.endsWith('.webm')).sort();
    return `<!doctype html><meta charset="utf-8"><title>C04A videos</title>
<style>body{background:#111;color:#eee;font-family:Segoe UI,sans-serif;margin:20px}h2{font-size:16px}video{max-width:min(1264px,95vw);display:block;margin:8px 0 24px}</style>
<h1>C-04A 运动对照录像</h1>
${files.map((f) => `<h2>${f}</h2><video id="${f}" src="/${encodeURIComponent(f)}" controls muted preload="metadata"></video>`).join('\n')}`;
}

http.createServer((req, res) => {
    const u = new URL(req.url, 'http://127.0.0.1');
    if (u.pathname === '/') {
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
        res.end(html());
        return;
    }
    const name = decodeURIComponent(u.pathname.slice(1));
    if (name.includes('..') || name.includes('/') || name.includes('\\')) {
        res.writeHead(400); res.end('bad'); return;
    }
    const file = path.join(root, name);
    if (!fs.existsSync(file)) { res.writeHead(404); res.end('not found'); return; }
    const stat = fs.statSync(file);
    const range = req.headers.range;
    if (range) {
        const m = /^bytes=(\d*)-(\d*)$/.exec(range);
        let start = m && m[1] ? Number(m[1]) : 0;
        let end = m && m[2] ? Number(m[2]) : stat.size - 1;
        start = Math.max(0, Math.min(start, stat.size - 1));
        end = Math.max(start, Math.min(end, stat.size - 1));
        res.writeHead(206, {
            'Content-Type': 'video/webm', 'Accept-Ranges': 'bytes',
            'Content-Range': `bytes ${start}-${end}/${stat.size}`, 'Content-Length': end - start + 1
        });
        fs.createReadStream(file, { start, end }).pipe(res);
    } else {
        res.writeHead(200, { 'Content-Type': 'video/webm', 'Accept-Ranges': 'bytes', 'Content-Length': stat.size });
        fs.createReadStream(file).pipe(res);
    }
}).listen(port, '127.0.0.1', () => console.log(`video viewer http://127.0.0.1:${port}/ root=${root}`));
