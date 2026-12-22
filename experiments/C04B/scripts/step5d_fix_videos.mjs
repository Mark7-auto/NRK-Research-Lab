// Re-capture side-by-side T0 vs T4 MP4 videos inside PlayCanvas frameend callback
// so non-preserveDrawingBuffer WebGL2 frames are captured with full real motion.
import { spawn, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchCdpChrome } from './c04b_cdp.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const expDir = path.resolve(here, '..');
const harnessCode = fs.readFileSync(path.join(here, 'c04b_harness.js'), 'utf8');
const FFMPEG = 'G:\\NRK-Spatial\\tools\\ffmpeg-win-x86_64-v7.1.exe';
const auditData = JSON.parse(fs.readFileSync(path.join(expDir, 'data', 'c04b_inputs_audit.json'), 'utf8'));
const renderMasks = JSON.parse(fs.readFileSync(path.join(expDir, 'data', 'c04b_render_masks.json'), 'utf8'));

const serverProc = spawn(process.execPath, [path.join(here, 'c04b_server.mjs'), '0', '--c04b'], {
    stdio: ['ignore', 'pipe', 'pipe'],
});
const port = await new Promise((resolve, reject) => {
    let out = '';
    serverProc.stdout.on('data', (c) => {
        out += c.toString();
        const m = out.match(/C04B_SERVER_PORT=(\d+)/);
        if (m) resolve(Number(m[1]));
    });
    setTimeout(() => reject(new Error('server timeout')), 10000);
});

function buildSweepPoses(sample, nFrames = 96) {
    const items = renderMasks.desktop_1264x805[sample].items;
    const findPose = (name) => items.find((x) => x.name === name)?.pose || items[0].pose;
    const base = findPose('base_F0');
    const t0H = findPose('T0_h_right_3pct');
    const t0V = findPose('T0_v_up_3pct');
    const t4H = findPose('T4safe_h_right_3pct');
    const t4V = findPose('T4safe_v_up_3pct');
    const interpSym = (b, peak, s) => ({
        position: {
            x: b.position.x + (peak.position.x - b.position.x) * s,
            y: b.position.y + (peak.position.y - b.position.y) * s,
            z: b.position.z + (peak.position.z - b.position.z) * s,
        },
        angles: {
            x: b.angles.x + (peak.angles.x - b.angles.x) * s,
            y: b.angles.y + (peak.angles.y - b.angles.y) * s,
            z: b.angles.z + (peak.angles.z - b.angles.z) * s,
        },
        distance: b.distance,
        fov: b.fov,
    });
    const frames = [];
    for (let i = 0; i < nFrames; i++) {
        if (i < 48) {
            const s = Math.sin((2 * Math.PI * i) / 48);
            frames.push({ idx: i, phase: 'Horizontal 3%', t0: interpSym(base, t0H, s), t4: interpSym(base, t4H, s) });
        } else {
            const s = Math.sin((2 * Math.PI * (i - 48)) / 48);
            frames.push({ idx: i, phase: 'Vertical 3%', t0: interpSym(base, t0V, s), t4: interpSym(base, t4V, s) });
        }
    }
    return frames;
}

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'c04b-vid2-'));
try {
    for (const sample of Object.keys(auditData)) {
        const chrome = await launchCdpChrome(1264, 805);
        try {
            await chrome.setViewport(1264, 805, false);
            await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&mode=c04b&noanim`);
            await chrome.evaluate(harnessCode);
            await chrome.evaluate('window.__c04bApi.init()');
            const frames = buildSweepPoses(sample, 96);
            const fDir = path.join(tmpRoot, sample);
            fs.mkdirSync(fDir, { recursive: true });

            const b64List = await chrome.evaluate(`(async () => {
                const s = window.__c04b;
                const frames = ${JSON.stringify(frames)};
                const comp = document.createElement('canvas');
                comp.width = 1280; comp.height = 460;
                const ctx = comp.getContext('2d');
                const drawPoseToRect = (pose, x, y, w, h) => new Promise((resolve) => {
                    window.__c04bApi.writePoseRaw(s.cam, pose);
                    s.app.once('frameend', () => {
                        ctx.drawImage(s.canvas, x, y, w, h);
                        resolve();
                    });
                    s.app.renderNextFrame = true;
                });
                const out = [];
                for (const fr of frames) {
                    ctx.fillStyle = '#0e1015';
                    ctx.fillRect(0, 0, 1280, 460);
                    await drawPoseToRect(fr.t0, 0, 56, 636, 404);
                    await drawPoseToRect(fr.t4, 644, 56, 636, 404);
                    ctx.fillStyle = '#ffffff';
                    ctx.font = '600 18px "Microsoft YaHei", sans-serif';
                    ctx.fillText('${sample} · ' + fr.phase + ' (Frame ' + (fr.idx + 1) + '/96)', 16, 26);
                    ctx.fillStyle = '#ffcc80';
                    ctx.font = '500 15px "Microsoft YaHei", sans-serif';
                    ctx.fillText('原版 T0 (固定 z=5 锚点)', 16, 48);
                    ctx.fillStyle = '#90e0ef';
                    ctx.fillText('C-04B T4 (自适应前景锚点 A5 + 混合轨迹)', 660, 48);
                    out.push(comp.toDataURL('image/jpeg', 0.92).split(',')[1]);
                }
                return out;
            })()`);
            b64List.forEach((b64, idx) => {
                fs.writeFileSync(path.join(fDir, `frame_${String(idx).padStart(4, '0')}.jpg`), Buffer.from(b64, 'base64'));
            });
            const mp4Path = path.join(expDir, 'videos', `${sample}__T0_vs_T4_compare.mp4`);
            execFileSync(FFMPEG, [
                '-y', '-framerate', '24', '-i', path.join(fDir, 'frame_%04d.jpg'),
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', '-movflags', '+faststart',
                mp4Path,
            ], { stdio: 'ignore' });
            console.log(`Encoded ${sample} MP4: ${fs.statSync(mp4Path).size} bytes`);
        } finally {
            await chrome.close();
        }
    }
} finally {
    try { fs.rmSync(tmpRoot, { recursive: true, force: true }); } catch {}
    serverProc.kill();
}
process.exit(0);
