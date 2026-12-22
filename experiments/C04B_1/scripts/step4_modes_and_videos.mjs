/**
 * Step 4: Interactive verification in headless Chrome WebGL2 (360x792 primary + 800x360 pan/screenAngle)
 * covering ALL 4 motion paths separately:
 *   A. Auto swing (clamped by solver)
 *   B. Simulated diagonal gyro input (orbit 8-dir polar clamped vs rotate unclamped)
 *   C. Manual drag / pan / pinch-zoom (unclamped default vs opt-in manualSoftGuard)
 *   D. Fixed transparent joystick (expanded & html.nrk-collapsed, preference preservation, takeover/recenter)
 * Plus encodes 3 short H.264 MP4 comparison/interactive verification videos via ffmpeg.
 */
import { execFileSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchCdpChrome } from './c04b1_cdp.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const expDir = path.resolve(here, '..');
const harnessCode = fs.readFileSync(path.join(here, 'c04b1_harness.js'), 'utf8');
const FFMPEG = 'G:\\NRK-Spatial\\tools\\ffmpeg-win-x86_64-v7.1.exe';
const renderMasks = JSON.parse(fs.readFileSync(path.join(expDir, 'data', 'c04b1_render_masks.json'), 'utf8'));

const serverProc = spawn(process.execPath, [path.join(here, 'c04b1_server.mjs'), '0', '--c04b1'], {
    stdio: ['ignore', 'pipe', 'pipe'],
});
const port = await new Promise((resolve, reject) => {
    let out = '';
    serverProc.stdout.on('data', (c) => {
        out += c.toString();
        const m = out.match(/C04B1_SERVER_PORT=(\d+)/);
        if (m) resolve(Number(m[1]));
    });
    setTimeout(() => reject(new Error('server timeout')), 10000);
});

const tmpCache = path.join(expDir, 'tmp_cache', 'vid_frames');
fs.mkdirSync(tmpCache, { recursive: true });

function encodeMp4(frameDir, outMp4, fps = 24) {
    fs.mkdirSync(path.dirname(outMp4), { recursive: true });
    execFileSync(FFMPEG, [
        '-y', '-framerate', String(fps), '-i', path.join(frameDir, 'frame_%04d.jpg'),
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', '-movflags', '+faststart',
        outMp4,
    ], { stdio: 'ignore' });
    return fs.statSync(outMp4).size;
}

function build8DirSweepPoses(sample, nFrames = 120) {
    const items = renderMasks.oppo_360x792[sample].items;
    const findPose = (name) => items.find((x) => x.name === name)?.pose || items[0].pose;
    const base = findPose('base_zero');
    const segs = [
        { label: 'Horizontal 3% (L/R)', t0p: findPose('T0_h_right_3pct'), t0n: findPose('T0_h_left_3pct'), t4p: findPose('T4safe_h_right_3pct'), t4n: findPose('T4safe_h_left_3pct') },
        { label: 'Vertical 3% (U/D)', t0p: findPose('T0_v_up_3pct'), t0n: findPose('T0_v_down_3pct'), t4p: findPose('T4safe_v_up_3pct'), t4n: findPose('T4safe_v_down_3pct') },
        { label: 'Diagonal UR/DL 3%', t0p: findPose('T0_diag_ur_3pct'), t0n: findPose('T0_diag_dl_3pct'), t4p: findPose('T4safe_diag_ur_3pct'), t4n: findPose('T4safe_diag_dl_3pct') },
    ];
    const interp = (b, target, s) => ({
        position: {
            x: b.position.x + (target.position.x - b.position.x) * s,
            y: b.position.y + (target.position.y - b.position.y) * s,
            z: b.position.z + (target.position.z - b.position.z) * s,
        },
        angles: {
            x: b.angles.x + (target.angles.x - b.angles.x) * s,
            y: b.angles.y + (target.angles.y - b.angles.y) * s,
            z: b.angles.z + (target.angles.z - b.angles.z) * s,
        },
        distance: b.distance,
        fov: b.fov,
    });
    const frames = [];
    const perSeg = Math.floor(nFrames / segs.length);
    for (let i = 0; i < nFrames; i++) {
        const si = Math.min(segs.length - 1, Math.floor(i / perSeg));
        const local = (i - si * perSeg) / perSeg;
        const w = Math.sin(local * 2 * Math.PI);
        const seg = segs[si];
        const t0 = w >= 0 ? interp(base, seg.t0p, w) : interp(base, seg.t0n, -w);
        const t4 = w >= 0 ? interp(base, seg.t4p, w) : interp(base, seg.t4n, -w);
        frames.push({ idx: i, phase: seg.label, t0, t4 });
    }
    return frames;
}

const report = {
    viewportPrimary: '360x792',
    simulationBoundaries: [
        'Chrome CDP headless WebGL2 (D3D11 ANGLE) on Windows desktop emulating 360x792 and 800x360 viewports.',
        'DeviceOrientationEvent angles injected deterministically via __nrkControls.simulateOrientation(beta, gamma, screenAngle); physical IMU sensor noise & Android WebView thermal throttling were NOT tested on device.',
        'Pointer/touch/joystick interactions triggered via real DOM PointerEvent dispatch on canvas and #nrk-joystick-base in Chromium.',
    ],
    modeAudit: {},
    videos: {},
};

try {
    // 1. Live mode verification across all 5 samples at 360x792 (and pan/screenAngle check at 800x360 on heic_landscape)
    for (const sample of Object.keys(renderMasks.oppo_360x792)) {
        const chrome = await launchCdpChrome(360, 792);
        try {
            await chrome.setViewport(360, 792, true);
            await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&mode=c04b1&noanim`);
            await chrome.evaluate(harnessCode);
            const initInfo = await chrome.evaluate('window.__c04b1Api.init({ keepControllerActive: true, keepUI: true })');

            const sim = await chrome.evaluate(`(async () => {
                const api = window.__nrkControls;
                const ctrl = api.controller;
                const dt = 1 / 60;
                const stepN = (n) => {
                    let maxYawStep = 0, maxPitchStep = 0;
                    let py = ctrl.currentPose.angles.y, px = ctrl.currentPose.angles.x;
                    for (let i = 0; i < n; i++) {
                        ctrl.update(dt);
                        maxYawStep = Math.max(maxYawStep, Math.abs(ctrl.currentPose.angles.y - py));
                        maxPitchStep = Math.max(maxPitchStep, Math.abs(ctrl.currentPose.angles.x - px));
                        py = ctrl.currentPose.angles.y; px = ctrl.currentPose.angles.x;
                    }
                    return { maxYawStep, maxPitchStep };
                };

                // A. AUTO SWING (clamped by solver)
                stepN(150);
                const autoSt = ctrl.getState();

                // B. GYRO DIAGONAL INPUT (orbit mode -> 8-dir polar clamped)
                api.disableGyro();
                ctrl.setGyroEnabled(true);
                ctrl.setSensorAvailability(true, '');
                ctrl.sensorOrientation(0, 0, 0);
                stepN(12);
                const diagTilts = [
                    ['ur', 22, 22], ['ul', 22, -22], ['dr', -22, 22], ['dl', -22, -22],
                ];
                const gyroDiag = {};
                for (const [q, b, g] of diagTilts) {
                    ctrl.sensorOrientation(b, g, 0);
                    stepN(36);
                    const gst = ctrl.getState();
                    gyroDiag[q] = {
                        yawDeg: gst.gyro.out.yaw,
                        pitchDeg: gst.gyro.out.pitch,
                        totalDeflDeg: Math.hypot(gst.gyro.out.yaw, gst.gyro.out.pitch),
                        posDeltaM: gst.gyro.positionDelta,
                        calBoundDeg: gst.gyro.calibration.diagonals ? gst.gyro.calibration.diagonals[q] : null,
                    };
                }
                // Continuous gyro reversal UR -> DL
                const revSteps = [];
                for (let k = 0; k <= 30; k++) {
                    const u = 1 - (2 * k) / 30;
                    ctrl.sensorOrientation(20 * u, 20 * u, 0);
                    const stp = stepN(2);
                    revSteps.push(stp.maxYawStep);
                }

                // Gyro touch takeover & release re-zero
                ctrl.setTouchActive(true);
                ctrl.rotateByPixels(30, -10);
                stepN(12);
                const gyroIntensityDuringTouch = ctrl.gyroIntensity;
                ctrl.setTouchActive(false);
                ctrl.sensorOrientation(5, 5, 0); // new phone baseline after release
                const resumeG = stepN(24);
                const zeroPendingAfterRelease = ctrl.gyroZeroPending;

                // C. MANUAL FREE DRAG / PAN / PINCH ZOOM & PREF CHECK
                ctrl.setGyroEnabled(false);
                ctrl.setAutoEnabled(false);
                ctrl.recenter();
                stepN(45);
                const canvasEl = api.canvas;
                const dispatchCanvasDrag = (dx, dy) => {
                    canvasEl.dispatchEvent(new PointerEvent('pointerdown', { pointerId: 1, pointerType: 'touch', clientX: 180, clientY: 400, bubbles: true, cancelable: true }));
                    canvasEl.dispatchEvent(new PointerEvent('pointermove', { pointerId: 1, pointerType: 'touch', clientX: 180 + dx, clientY: 400 + dy, bubbles: true, cancelable: true }));
                    canvasEl.dispatchEvent(new PointerEvent('pointerup', { pointerId: 1, pointerType: 'touch', clientX: 180 + dx, clientY: 400 + dy, bubbles: true, cancelable: true }));
                };
                // Save preference check: toggle single mode to pan and back to rotate
                document.getElementById('nrk-mode-toggle').click();
                const prefAfterClick = localStorage.getItem('nrk_single_mode');
                dispatchCanvasDrag(120, -60);
                const manualPanPosDrift = ctrl.getState().drift.basePosition;
                document.getElementById('nrk-mode-toggle').click(); // restore rotate
                // Large 300px drag -> proves default manual is UNCLAMPED
                dispatchCanvasDrag(300, 0);
                const manualUnclampedYawDeg = Math.abs(ctrl.basePose.angles.y - ctrl.initialPose.angles.y);
                // Opt-in soft-guard prototype test on same extreme drag
                ctrl.recenter(); stepN(45);
                ctrl.setManualSoftGuard(true);
                dispatchCanvasDrag(300, 0);
                const manualSoftGuardedYawDeg = Math.abs(ctrl.basePose.angles.y - ctrl.initialPose.angles.y);
                ctrl.setManualSoftGuard(false);

                // D. FIXED JOYSTICK IN NORMAL AND COLLAPSED TOOLBAR MODES
                ctrl.recenter(); stepN(45);
                const joyBase = document.getElementById('nrk-joystick-base');
                // Toggle collapsed mode (simulate toolbar collapsed on OPPO app)
                api.setCollapsed(true);
                await new Promise((r) => setTimeout(r, 30));
                const rect = joyBase.getBoundingClientRect();
                const toolsDispCollapsed = getComputedStyle(document.getElementById('nrk-tools')).display;
                const joyOpacityCollapsed = getComputedStyle(joyBase).opacity;
                const cx = rect.left + rect.width / 2;
                const cy = rect.top + rect.height / 2;
                joyBase.dispatchEvent(new PointerEvent('pointerdown', { pointerId: 2, pointerType: 'touch', clientX: cx, clientY: cy, bubbles: true, cancelable: true }));
                joyBase.dispatchEvent(new PointerEvent('pointermove', { pointerId: 2, pointerType: 'touch', clientX: cx + 24, clientY: cy - 24, bubbles: true, cancelable: true }));
                stepN(30);
                const joyMoveCollapsedDist = ctrl.getState().drift.basePosition;
                // Continuous reversal on joystick
                joyBase.dispatchEvent(new PointerEvent('pointermove', { pointerId: 2, pointerType: 'touch', clientX: cx - 24, clientY: cy + 24, bubbles: true, cancelable: true }));
                stepN(30);
                joyBase.dispatchEvent(new PointerEvent('pointerup', { pointerId: 2, pointerType: 'touch', clientX: cx - 24, clientY: cy + 24, bubbles: true, cancelable: true }));
                const joyActiveAfterUp = ctrl.joystickActive;
                api.setCollapsed(false);

                // Final recenter to zero
                ctrl.recenter(); stepN(45);
                const finalDrift = ctrl.getState().drift;

                return {
                    pathLimits: ctrl.getState().pathLimits,
                    auto: {
                        riskTier: autoSt.auto.calibration.riskTier,
                        ampDeg: autoSt.auto.amplitudeDeg,
                        clamped: autoSt.auto.calibration.clamped,
                        maxCap: autoSt.auto.calibration.cappedTarget,
                    },
                    gyro: {
                        diag: gyroDiag,
                        maxReversalYawStep: Math.max(...revSteps),
                        intensityDuringTouch: gyroIntensityDuringTouch,
                        zeroPendingAfterRelease,
                        resumeMaxYawStep: resumeG.maxYawStep,
                    },
                    manual: {
                        prefModePanObserved: prefAfterClick === 'pan',
                        manualPanPosDrift,
                        unclamped300pxYawDeg: manualUnclampedYawDeg,
                        softGuarded300pxYawDeg: manualSoftGuardedYawDeg,
                    },
                    joystick: {
                        collapsedToolsDisplay: toolsDispCollapsed,
                        collapsedJoyOpacity: joyOpacityCollapsed,
                        collapsedRectW: rect.width,
                        collapsedMoveDrift: joyMoveCollapsedDist,
                        activeAfterRelease: joyActiveAfterUp,
                    },
                    recenterZeroDrift: finalDrift.basePosition < 1e-7 && finalDrift.baseAngles < 1e-7,
                };
            })()`);

            report.modeAudit[sample] = { initInfo: { calibrationMs: initInfo.jsCalibration ? undefined : 0, riskTier: initInfo.jsRiskTier, anchorDepth: initInfo.jsAnchorDepth }, ...sim };
            console.log(`[Modes 360x792] ${sample}: tier=${sim.auto.riskTier} autoAmp=${sim.auto.ampDeg.toFixed(3)}° gyroUR=${sim.gyro.diag.ur.totalDeflDeg.toFixed(3)}°/(cap=${sim.gyro.diag.ur.calBoundDeg.toFixed(3)}°) manualUnclamped=${sim.manual.unclamped300pxYawDeg.toFixed(1)}° collapsedJoy=${sim.joystick.collapsedMoveDrift.toFixed(3)}m recenter=${sim.recenterZeroDrift}`);
        } finally {
            await chrome.close();
        }
    }

    // 2. Landscape 800x360 spot-check: panByPixels accuracy + screenAngle 90/270 re-zero
    {
        const chrome = await launchCdpChrome(800, 360);
        try {
            await chrome.setViewport(800, 360, true);
            await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=heic_landscape&settings=/settings.json?sample=heic_landscape&mode=c04b1&noanim`);
            await chrome.evaluate(harnessCode);
            await chrome.evaluate('window.__c04b1Api.init({ keepControllerActive: true, keepUI: true })');
            const lsCheck = await chrome.evaluate(`(async () => {
                const ctrl = window.__nrkControls.controller;
                ctrl.setAutoEnabled(false);
                ctrl.setGyroEnabled(true);
                ctrl.setSensorAvailability(true, '');
                ctrl.sensorOrientation(10, 15, 0);
                for (let i = 0; i < 20; i++) ctrl.update(1 / 60);
                const angle0Zero = ctrl.gyroZeroPending;
                ctrl.setScreenAngle(90);
                const zeroPendingAfterScreenRot = ctrl.gyroZeroPending;
                ctrl.sensorOrientation(10, 15, 90);
                ctrl.update(1 / 60);
                return {
                    horizontalFov: ctrl.horizontalFov,
                    aspect: ctrl.aspect,
                    angle0Zero,
                    zeroPendingAfterScreenRot,
                    screenAngleNow: ctrl.screenAngle,
                };
            })()`);
            report.landscape800x360Check = lsCheck;
        } finally {
            await chrome.close();
        }
    }

    // 3. Encode 2 T0 vs T4 8-dir (H + V + Diag UR/DL) comparison MP4s at 360x792
    for (const sample of ['heic_portrait', 'test_02_macro']) {
        const chrome = await launchCdpChrome(360, 792);
        try {
            await chrome.setViewport(360, 792, true);
            await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&mode=c04b1&noanim`);
            await chrome.evaluate(harnessCode);
            await chrome.evaluate('window.__c04b1Api.init()');
            const frames = build8DirSweepPoses(sample, 120);
            const fDir = path.join(tmpCache, sample);
            fs.mkdirSync(fDir, { recursive: true });
            const b64s = await chrome.evaluate(`(async () => {
                const s = window.__c04b1;
                const frames = ${JSON.stringify(frames)};
                const comp = document.createElement('canvas');
                comp.width = 760; comp.height = 844;
                const ctx = comp.getContext('2d');
                const drawRect = (pose, x, y, w, h) => new Promise((resolve) => {
                    window.__c04b1Api.writePoseRaw(s.cam, pose);
                    s.app.once('frameend', () => { ctx.drawImage(s.canvas, x, y, w, h); resolve(); });
                    s.app.renderNextFrame = true;
                });
                const out = [];
                for (const fr of frames) {
                    ctx.fillStyle = '#0e1015';
                    ctx.fillRect(0, 0, 760, 844);
                    await drawRect(fr.t0, 12, 52, 360, 792);
                    await drawRect(fr.t4, 388, 52, 360, 792);
                    ctx.fillStyle = '#ffffff';
                    ctx.font = '600 17px "Microsoft YaHei", sans-serif';
                    ctx.fillText('360x792 | ${sample} | ' + fr.phase + ' (' + (fr.idx + 1) + '/120)', 14, 24);
                    ctx.fillStyle = '#ffcc80';
                    ctx.font = '500 14px "Microsoft YaHei", sans-serif';
                    ctx.fillText('T0 原版 (固定 z=5)', 14, 44);
                    ctx.fillStyle = '#90e0ef';
                    ctx.fillText('C-04B.1 修正版 T4 (8向+斜向限幅)', 390, 44);
                    out.push(comp.toDataURL('image/jpeg', 0.90).split(',')[1]);
                }
                return out;
            })()`);
            b64s.forEach((b64, i) => fs.writeFileSync(path.join(fDir, `frame_${String(i).padStart(4, '0')}.jpg`), Buffer.from(b64, 'base64')));
            const mp4 = path.join(expDir, 'videos', `oppo_360x792__T0_vs_T4_8dir_${sample}.mp4`);
            const bytes = encodeMp4(fDir, mp4, 24);
            report.videos[sample] = { path: mp4, bytes, frames: 120, fps: 24, viewport: '360x792' };
            console.log(`Encoded MP4: ${path.basename(mp4)} (${(bytes / 1024).toFixed(0)} KB)`);
        } finally {
            await chrome.close();
        }
    }

    // 4. Encode Interactive Modes Demo MP4 at 360x792 on test_10_portrait (Auto -> Gyro Diag -> Touch Takeover -> Collapsed Joystick -> Recenter)
    {
        const chrome = await launchCdpChrome(360, 792);
        try {
            await chrome.setViewport(360, 792, true);
            await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=test_10_portrait&settings=/settings.json?sample=test_10_portrait&mode=c04b1&noanim`);
            await chrome.evaluate(harnessCode);
            await chrome.evaluate('window.__c04b1Api.init({ keepControllerActive: true, keepUI: true })');
            const fDir = path.join(tmpCache, 'modes_demo');
            fs.mkdirSync(fDir, { recursive: true });
            const b64s = await chrome.evaluate(`(async () => {
                const s = window.__c04b1;
                const ctrl = s.api.controller;
                const dt = 1 / 24;
                const comp = document.createElement('canvas');
                comp.width = 400; comp.height = 844;
                const ctx = comp.getContext('2d');
                const out = [];
                // Pre-warm auto
                for (let k = 0; k < 48; k++) ctrl.update(1 / 60);
                for (let i = 0; i < 120; i++) {
                    let phaseLabel = '';
                    if (i < 30) {
                        phaseLabel = '1. Auto Swing (Solver Clamped)';
                    } else if (i === 30) {
                        ctrl.setAutoEnabled(false); ctrl.setGyroEnabled(true); ctrl.setSensorAvailability(true, ''); ctrl.sensorOrientation(0, 0, 0);
                    } else if (i < 60) {
                        const t = (i - 30) / 30;
                        const ang = t * Math.PI * 2;
                        ctrl.sensorOrientation(20 * Math.sin(ang), 20 * Math.cos(ang), 0);
                        phaseLabel = '2. Gyro Diagonal Sweep (Polar Clamped)';
                    } else if (i === 60) {
                        ctrl.setGyroEnabled(false); ctrl.setTouchActive(true);
                    } else if (i < 80) {
                        ctrl.rotateByPixels(i < 70 ? 2.5 : -2.5, -0.5);
                        phaseLabel = '3. Manual Touch Drag (Unclamped Path)';
                    } else if (i === 80) {
                        ctrl.setTouchActive(false); s.api.setCollapsed(true); ctrl.setJoystick(0.75, -0.5, true);
                    } else if (i < 100) {
                        if (i === 90) ctrl.setJoystick(-0.75, 0.5, true);
                        phaseLabel = '4. Collapsed Toolbar + Fixed Joystick';
                    } else if (i === 100) {
                        ctrl.setJoystick(0, 0, false); s.api.setCollapsed(false); ctrl.recenter();
                    } else {
                        phaseLabel = '5. Recenter -> Zero Drift';
                    }
                    if (!phaseLabel && i >= 30 && i < 60) phaseLabel = '2. Gyro Diagonal Sweep (Polar Clamped)';
                    if (!phaseLabel && i >= 60 && i < 80) phaseLabel = '3. Manual Touch Drag (Unclamped Path)';
                    if (!phaseLabel && i >= 80 && i < 100) phaseLabel = '4. Collapsed Toolbar + Fixed Joystick';

                    ctrl.update(dt);
                    ctrl.writeToCamera(s.cam);
                    await new Promise((resolve) => {
                        s.app.once('frameend', () => {
                            ctx.fillStyle = '#0e1015';
                            ctx.fillRect(0, 0, 400, 844);
                            ctx.drawImage(s.canvas, 20, 52, 360, 792);
                            ctx.fillStyle = '#ffffff';
                            ctx.font = '600 15px "Microsoft YaHei", sans-serif';
                            ctx.fillText(phaseLabel, 14, 24);
                            ctx.fillStyle = '#90e0ef';
                            ctx.font = '500 13px "Microsoft YaHei", sans-serif';
                            ctx.fillText('360x792 | yaw=' + ctrl.currentPose.angles.y.toFixed(2) + '° pit=' + ctrl.currentPose.angles.x.toFixed(2) + '°', 14, 44);
                            out.push(comp.toDataURL('image/jpeg', 0.90).split(',')[1]);
                            resolve();
                        });
                        s.app.renderNextFrame = true;
                    });
                }
                return out;
            })()`);
            b64s.forEach((b64, i) => fs.writeFileSync(path.join(fDir, `frame_${String(i).padStart(4, '0')}.jpg`), Buffer.from(b64, 'base64')));
            const mp4 = path.join(expDir, 'videos', 'oppo_360x792__modes_gyro_drag_joystick_recenter.mp4');
            const bytes = encodeMp4(fDir, mp4, 24);
            report.videos.modesDemo = { path: mp4, bytes, frames: 120, fps: 24, viewport: '360x792' };
            console.log(`Encoded MP4: ${path.basename(mp4)} (${(bytes / 1024).toFixed(0)} KB)`);
        } finally {
            await chrome.close();
        }
    }

    fs.writeFileSync(path.join(expDir, 'data', 'c04b1_modes_validation.json'), JSON.stringify(report, null, 2));
} finally {
    try { fs.rmSync(path.join(expDir, 'tmp_cache', 'vid_frames'), { recursive: true, force: true }); } catch {}
    serverProc.kill();
}
process.exit(0);
