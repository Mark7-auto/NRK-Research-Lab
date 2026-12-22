// Step 5C: Live C04B continuous interaction test (touch, resume, recenter, frame timing)
// + deterministic side-by-side (T0 vs T4) WebGL frame capture for MP4 encoding via ffmpeg.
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

const interactionResults = {};
const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'c04b-vid-'));

function buildSweepPoses(sample, nFrames = 96) {
    // 96 frames @ 24fps = 4.0s:
    // 0..47: horizontal sin sweep 0 -> +peak -> 0 -> -peak -> 0
    // 48..95: vertical sin sweep 0 -> +peak -> 0 -> -peak -> 0
    const items = renderMasks.desktop_1264x805[sample].items;
    const findPose = (name) => items.find((x) => x.name === name)?.pose || items[0].pose;
    const base = findPose('base_F0');
    const t0H = findPose('T0_h_right_3pct');
    const t0V = findPose('T0_v_up_3pct');
    const t4H = findPose('T4safe_h_right_3pct');
    const t4V = findPose('T4safe_v_up_3pct');

    const interpSym = (b, peak, s) => {
        // linear symmetric displacement relative to base
        return {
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
        };
    };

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

try {
    for (const sample of Object.keys(auditData)) {
        const chrome = await launchCdpChrome(1264, 805);
        try {
            await chrome.setViewport(1264, 805, false);
            await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&mode=c04b&noanim`);
            await chrome.evaluate(harnessCode);
            const initInfo = await chrome.evaluate('window.__c04bApi.init({ keepControllerActive: true })');

            // 1. Live C04B continuous interaction, touch takeover, smooth resume, recenter, and perf
            const sim = await chrome.evaluate(`(async () => {
                const s = window.__c04b;
                const ctrl = s.api.controller;
                const info = s.api.sampleInfo();
                const dt = 1 / 60;
                let maxAutoStepDeg = 0;
                let maxResumeStepDeg = 0;
                const updateTimes = [];
                let prevYaw = ctrl.currentPose.angles.y;

                // Phase A: 3.0s auto motion
                for (let i = 0; i < 180; i++) {
                    const t0 = performance.now();
                    ctrl.update(dt);
                    updateTimes.push(performance.now() - t0);
                    const step = Math.abs(ctrl.currentPose.angles.y - prevYaw);
                    if (step > maxAutoStepDeg) maxAutoStepDeg = step;
                    prevYaw = ctrl.currentPose.angles.y;
                }
                const driftAfterAuto = ctrl.getState().drift;

                // Phase B: Manual touch drag
                ctrl.setTouchActive(true);
                ctrl.rotateByPixels(35, -10);
                for (let i = 0; i < 20; i++) ctrl.update(dt);
                const intensityDuringTouch = ctrl.autoIntensity;
                const yawAtRelease = ctrl.currentPose.angles.y;
                ctrl.setTouchActive(false);
                prevYaw = yawAtRelease;

                // Phase C: Smooth resume over 2.6s
                for (let i = 0; i < 156; i++) {
                    ctrl.update(dt);
                    const step = Math.abs(ctrl.currentPose.angles.y - prevYaw);
                    if (step > maxResumeStepDeg) maxResumeStepDeg = step;
                    prevYaw = ctrl.currentPose.angles.y;
                }
                const intensityResumed = ctrl.autoIntensity;

                // Phase D: Recenter
                ctrl.recenter();
                for (let i = 0; i < 45; i++) ctrl.update(dt);
                const afterRecenter = ctrl.getState();

                // Phase E: Sync GPU render timing (20 frames)
                s.cm.update = () => {};
                const syncMs = [];
                const px = new Uint8Array(4);
                s.app.autoRender = false;
                for (let i = 0; i < 22; i++) {
                    const t0 = performance.now();
                    s.app.render();
                    s.gl.finish();
                    s.gl.readPixels(0, 0, 1, 1, s.gl.RGBA, s.gl.UNSIGNED_BYTE, px);
                    const t1 = performance.now();
                    if (i >= 2) syncMs.push(t1 - t0);
                }
                syncMs.sort((a, b) => a - b);
                updateTimes.sort((a, b) => a - b);

                return {
                    calibrationMs: info.calibrationMs,
                    calibration: ctrl.calibration,
                    anchorDepth: ctrl.anchorDepthApplied,
                    updateP50Ms: updateTimes[Math.floor(updateTimes.length * 0.5)],
                    gpuSyncP50Ms: syncMs[Math.floor(syncMs.length * 0.5)],
                    gpuSyncP95Ms: syncMs[Math.floor(syncMs.length * 0.95)],
                    maxAutoStepDeg,
                    driftAfterAuto,
                    intensityDuringTouch,
                    maxResumeStepDeg,
                    intensityResumed,
                    recenterActive: afterRecenter.recenter.active,
                    driftAfterRecenter: afterRecenter.drift,
                };
            })()`);

            // 2. Capture deterministic side-by-side frames (96 frames @ 24fps)
            const frames = buildSweepPoses(sample, 96);
            const fDir = path.join(tmpRoot, sample);
            fs.mkdirSync(fDir, { recursive: true });
            const temporalStats = { t0Diffs: [], t4Diffs: [] };

            // Capture side-by-side composites directly in browser canvas and save PNGs
            const b64List = await chrome.evaluate(`(async () => {
                const s = window.__c04b;
                const frames = ${JSON.stringify(frames)};
                const comp = document.createElement('canvas');
                comp.width = 1280;
                comp.height = 460;
                const ctx = comp.getContext('2d');
                const out = [];
                const prevAuto = s.app.autoRender;
                s.app.autoRender = false;
                let prevT0 = null, prevT4 = null;
                const t0Diffs = [], t4Diffs = [];

                const snap = (pose) => {
                    window.__c04bApi.writePoseRaw(s.cam, pose);
                    s.app.render();
                    s.gl.finish();
                    return s.canvas;
                };

                // small downsample buffer for temporal diff check
                const tmpC = document.createElement('canvas');
                tmpC.width = 160; tmpC.height = 102;
                const tmpCtx = tmpC.getContext('2d', { willReadFrequently: true });
                const getSmall = () => {
                    tmpCtx.drawImage(s.canvas, 0, 0, 160, 102);
                    return tmpCtx.getImageData(0, 0, 160, 102).data;
                };
                const mad = (a, b) => {
                    let sum = 0;
                    for (let k = 0; k < a.length; k += 4) {
                        sum += Math.abs(a[k] - b[k]) + Math.abs(a[k+1] - b[k+1]) + Math.abs(a[k+2] - b[k+2]);
                    }
                    return sum / ((a.length / 4) * 3);
                };

                for (const fr of frames) {
                    ctx.fillStyle = '#0e1015';
                    ctx.fillRect(0, 0, 1280, 460);

                    snap(fr.t0);
                    ctx.drawImage(s.canvas, 0, 56, 636, 404);
                    const s0 = getSmall();
                    if (prevT0) t0Diffs.push(mad(s0, prevT0));
                    prevT0 = new Uint8ClampedArray(s0);

                    snap(fr.t4);
                    ctx.drawImage(s.canvas, 644, 56, 636, 404);
                    const s4 = getSmall();
                    if (prevT4) t4Diffs.push(mad(s4, prevT4));
                    prevT4 = new Uint8ClampedArray(s4);

                    ctx.fillStyle = '#ffffff';
                    ctx.font = '600 18px "Microsoft YaHei", sans-serif';
                    ctx.fillText('${sample} · ' + fr.phase + ' (Frame ' + fr.idx + '/96)', 16, 26);
                    ctx.fillStyle = '#ffcc80';
                    ctx.font = '500 15px "Microsoft YaHei", sans-serif';
                    ctx.fillText('原版 T0 (固定 z=5 锚点)', 16, 48);
                    ctx.fillStyle = '#90e0ef';
                    ctx.fillText('C-04B T4 (自适应前景锚点 A5 + 混合轨迹)', 660, 48);

                    out.push(comp.toDataURL('image/jpeg', 0.92).split(',')[1]);
                }
                s.app.autoRender = prevAuto;
                const p95 = (arr) => { const a = arr.slice().sort((x,y)=>x-y); return a[Math.floor(a.length*0.95)] || 0; };
                const mean = (arr) => arr.reduce((x,y)=>x+y, 0) / Math.max(1, arr.length);
                return {
                    framesB64: out,
                    t0TemporalMean: mean(t0Diffs), t0TemporalP95: p95(t0Diffs), t0TemporalMax: Math.max(...t0Diffs),
                    t4TemporalMean: mean(t4Diffs), t4TemporalP95: p95(t4Diffs), t4TemporalMax: Math.max(...t4Diffs),
                };
            })()`);

            b64List.framesB64.forEach((b64, idx) => {
                fs.writeFileSync(path.join(fDir, `frame_${String(idx).padStart(4, '0')}.jpg`), Buffer.from(b64, 'base64'));
            });
            const mp4Path = path.join(expDir, 'videos', `${sample}__T0_vs_T4_compare.mp4`);
            execFileSync(FFMPEG, [
                '-y', '-framerate', '24', '-i', path.join(fDir, 'frame_%04d.jpg'),
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', '-movflags', '+faststart',
                mp4Path,
            ], { stdio: 'ignore' });
            const mp4Bytes = fs.statSync(mp4Path).size;

            interactionResults[sample] = {
                ...sim,
                temporal: {
                    t0Mean: b64List.t0TemporalMean, t0P95: b64List.t0TemporalP95, t0Max: b64List.t0TemporalMax,
                    t4Mean: b64List.t4TemporalMean, t4P95: b64List.t4TemporalP95, t4Max: b64List.t4TemporalMax,
                },
                video: { path: mp4Path, bytes: mp4Bytes, durationSec: 4.0, fps: 24, frames: 96 },
            };
            console.log(
                `[C04B Live] ${sample}: cal=${sim.calibrationMs.toFixed(2)}ms gpuP50=${sim.gpuSyncP50Ms.toFixed(2)}ms ` +
                `tier=${sim.calibration.riskTier} A5=${sim.anchorDepth.toFixed(2)} ` +
                `resumeMaxStep=${sim.maxResumeStepDeg.toFixed(4)}° recenterDrift=${sim.driftAfterRecenter.basePosition.toExponential(1)} ` +
                `mp4=${(mp4Bytes/1024).toFixed(0)}KB`
            );
        } finally {
            await chrome.close();
        }
    }
    fs.writeFileSync(path.join(expDir, 'data', 'c04b_live_interaction_and_videos.json'), JSON.stringify(interactionResults, null, 2));
} finally {
    try { fs.rmSync(tmpRoot, { recursive: true, force: true }); } catch {}
    serverProc.kill();
}
process.exit(0);
