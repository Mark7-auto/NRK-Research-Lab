import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import {
    VirtualCamera,
    AUTO_PERIOD_SEC,
    computeF1ExactFov,
    estimateAdaptiveAnchor,
    measureParallax,
    orbitPoseAroundPoint,
    projectPoint,
    solveAutoAmplitude,
    solveTrajectoryParallax,
    viewTans,
} from '../src/virtual-camera.js';

function makeBasePose(overrides = {}) {
    return {
        position: { x: 0, y: 0, z: 0, ...(overrides.position || {}) },
        angles: { x: 0, y: -180, z: 0, ...(overrides.angles || {}) },
        distance: overrides.distance === undefined ? 5 : overrides.distance,
        fov: overrides.fov === undefined ? 25 : overrides.fov,
    };
}

function step(cam, sec, dt = 1 / 60) {
    const n = Math.round(sec / dt);
    for (let i = 0; i < n; i++) cam.update(dt);
}

// Synthetic 2-layer scene at arbitrary depth (foreground + background)
function twoLayerScene(zFg = 30, zBg = 120, nFg = 300, nBg = 600, tanH = 0.25, tanV = 0.16) {
    const total = nFg + nBg;
    const pts = new Float32Array(total * 3);
    const alpha = new Float32Array(total);
    const ratio = new Float32Array(total);
    let idx = 0;
    const addLayer = (n, z, uSpan, vSpan, a = 0.95) => {
        for (let i = 0; i < n; i++) {
            const u = ((i % 20) / 19 - 0.5) * 2 * uSpan;
            const v = (Math.floor(i / 20) / Math.max(1, Math.ceil(n / 20) - 1) - 0.5) * 2 * vSpan;
            pts[idx * 3] = -u * z * tanH;
            pts[idx * 3 + 1] = v * z * tanV;
            pts[idx * 3 + 2] = z;
            alpha[idx] = a;
            ratio[idx] = 1.5;
            idx++;
        }
    };
    addLayer(nFg, zFg, 0.55, 0.65, 0.95);
    addLayer(nBg, zBg, 0.85, 0.85, 0.90);
    return { pts, alpha, ratio };
}

test('1. Zero-pose consistency at init and t=0', () => {
    const sc = twoLayerScene(30, 120);
    const pose = makeBasePose();
    const cam = new VirtualCamera({ pose, aspect: 1264 / 805, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
    const st = cam.getState();
    assert.deepEqual(st.currentPose, st.initialPose);
    assert.deepEqual(st.basePose, st.initialPose);
    cam.update(0);
    assert.deepEqual(cam.currentPose, pose);
});

test('2. Landscape/portrait FOV geometry and panByPixels axis consistency', () => {
    const photo = { width: 8192, height: 6144, fx: 16567.04, fy: 16567.04 };
    const fLand = computeF1ExactFov(photo, 1264 / 805, true);
    const fPort = computeF1ExactFov(photo, 360 / 792, false);
    assert.ok(Math.abs(fLand - 27.774) < 0.05);
    assert.ok(Math.abs(fPort - 21.01) < 0.05);

    // panByPixels should move an anchor at distance=5 by exact pixel dx/dy on both landscape and portrait
    for (const [w, h, hf] of [[1264, 805, true], [360, 792, false], [412, 915, false], [800, 360, true]]) {
        const pose = makeBasePose({ distance: 5, fov: 25 });
        const cam = new VirtualCamera({ pose, aspect: w / h, horizontalFov: hf, autoEnabled: false });
        const anchor = { x: 0, y: 0, z: 5 };
        const p0 = projectPoint(cam.basePose, cam.view, anchor.x, anchor.y, anchor.z);
        cam.panByPixels(40, -25, h);
        const p1 = projectPoint(cam.basePose, cam.view, anchor.x, anchor.y, anchor.z);
        const dxPx = (p1.u - p0.u) * 0.5 * w;
        const dyPx = -(p1.v - p0.v) * 0.5 * h;
        assert.ok(Math.abs(dxPx - 40) < 0.5, `dx mismatch on ${w}x${h}: ${dxPx}`);
        assert.ok(Math.abs(dyPx - (-25)) < 0.5, `dy mismatch on ${w}x${h}: ${dyPx}`);
    }
});

test('3. Adaptive anchor & interaction distance decoupling (sparse macro FG over bokeh BG)', () => {
    // 12% sparse foreground at z=3.6, 88% bokeh background at z=16.5 (macro gap!)
    const sc = twoLayerScene(3.6, 16.5, 180, 1320, 0.075, 0.048);
    const pose = makeBasePose({ distance: 5, fov: 8.61 });
    const cam = new VirtualCamera({ pose, aspect: 1264 / 805, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
    const st = cam.getState();
    assert.ok(st.anchorDepthApplied >= 3.2 && st.anchorDepthApplied <= 4.5, `Expected macro FG anchor ~3.6, got ${st.anchorDepthApplied}`);
    assert.equal(st.auto.calibration.riskTier, 'high_macro_fragile');
    assert.ok(st.auto.calibration.amplitudeDeg <= 1.0, `Macro must cap <= 1.0 deg, got ${st.auto.calibration.amplitudeDeg}`);

    // User zooms: basePose.distance changes, while world-space adaptiveAnchor stays locked on foreground z~3.6
    cam.zoomByScale(1.5);
    step(cam, 0.2);
    assert.ok(Math.abs(cam.basePose.distance - 5 / 1.5) < 1e-6);
    const stZoom = cam.getState();
    assert.ok(stZoom.adaptiveAnchor.z >= 3.2 && stZoom.adaptiveAnchor.z <= 4.5, `World anchor z=${stZoom.adaptiveAnchor.z}`);
});

test('4. Continuous low-angle branch & non-monotonic / visibility guard', () => {
    const sc = twoLayerScene(35, 320, 400, 600, 0.62, 0.39);
    const pose = makeBasePose({ distance: 5, fov: 63.43 });
    const view = { aspect: 1264 / 805, horizontalFov: true };
    const sol = solveTrajectoryParallax(pose, view, sc.pts, 0.03, { trajectory: 'T4', extras: { alpha: sc.alpha, ratio: sc.ratio } });
    assert.ok(sol.amplitudeDeg > 0 && sol.amplitudeDeg < 5.5, `Expected continuous low angle <5.5°, got ${sol.amplitudeDeg}`);
    assert.ok(sol.achievedParallax >= 0.0285 && sol.achievedParallax <= 0.0315);

    // Non-monotonic / visibility guard: scene with narrow FOV where large angle pushes all points out of frame
    const narrow = twoLayerScene(10, 50, 200, 200, 0.08, 0.05);
    const narrowPose = makeBasePose({ distance: 5, fov: 9.0 });
    const narrowView = { aspect: 1264 / 805, horizontalFov: true };
    const guarded = solveTrajectoryParallax(narrowPose, narrowView, narrow.pts, 0.50, {
        trajectory: 'T0',
        maxAngleDeg: 30,
        minKeptPct: 85,
        maxCropPct: 15,
        maxParallaxCap: 0.50,
    });
    assert.equal(guarded.clamped, true);
    assert.ok(guarded.amplitudeDeg < 15, `Guard must halt early instead of high-angle jump, got ${guarded.amplitudeDeg}`);
    assert.ok(['visibility_or_crop_guard', 'non_monotonic_drop', 'max_s'].includes(guarded.stopReason));
});

test('5. Asymmetric positive/negative direction bounds & symmetric auto clamp', () => {
    // Shift points to the right (+u) so left motion crops sooner than right motion
    const pts = [];
    const alpha = [];
    for (let i = 0; i < 400; i++) {
        const u = -0.2 + (i % 20) / 19 * 1.15; // [-0.2, +0.95]
        const v = (Math.floor(i / 20) / 19 - 0.5) * 1.4;
        const z = i < 200 ? 15 : 60;
        pts.push(-u * z * 0.3, v * z * 0.2, z);
        alpha.push(0.9);
    }
    const fpts = new Float32Array(pts);
    const fa = new Float32Array(alpha);
    const pose = makeBasePose({ fov: 33 });
    const view = { aspect: 1.5, horizontalFov: true };
    const auto = solveAutoAmplitude(pose, view, fpts, 0.03, { extras: { alpha: fa } });
    assert.ok(auto.amplitudePosDeg > 0 && auto.amplitudeNegDeg > 0);
    assert.equal(auto.amplitudeDeg, Math.min(auto.amplitudePosDeg, auto.amplitudeNegDeg));
});

test('6. FOV & viewport updates trigger clean recalibration without jump', () => {
    const sc = twoLayerScene(25, 100);
    const cam = new VirtualCamera({ pose: makeBasePose({ fov: 25 }), aspect: 1264 / 805, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
    step(cam, 2.5);
    const ampBefore = cam.calibration.amplitudeDeg;
    cam.setView(360 / 792, false);
    cam.setFov(32);
    step(cam, 0.016);
    assert.notEqual(cam.calibration.amplitudeDeg, ampBefore);
    // Blending should not produce a single-frame jump > 0.5 deg
    const prevPose = cam.currentPose;
    cam.update(1 / 60);
    assert.ok(Math.abs(cam.currentPose.angles.y - prevPose.angles.y) < 0.5);
});

test('7. Recenter & 10-minute zero-drift guarantee', () => {
    const sc = twoLayerScene(20, 80);
    const initPose = makeBasePose({ fov: 25 });
    const cam = new VirtualCamera({ pose: initPose, aspect: 1264 / 805, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
    step(cam, 600, 1 / 30);
    const st600 = cam.getState();
    assert.equal(st600.drift.basePosition, 0);
    assert.equal(st600.drift.baseAngles, 0);

    cam.setTouchActive(true);
    cam.rotateByPixels(60, -20);
    cam.panByPixels(30, 15, 805);
    cam.zoomByScale(1.4);
    cam.setTouchActive(false);
    assert.ok(cam.getState().drift.basePosition > 0.05);

    cam.recenter();
    step(cam, 0.7);
    const stRec = cam.getState();
    assert.equal(stRec.recenter.active, false);
    assert.ok(stRec.drift.basePosition < 1e-9);
    assert.ok(stRec.drift.baseAngles < 1e-9);
});

test('8. Abnormal / corrupt input graceful degradation', () => {
    const bad = new Float32Array([NaN, 0, 5, Infinity, -Infinity, 10, 0, 0, -5, 1, 2, 3]);
    const cam = new VirtualCamera({ pose: makeBasePose(), aspect: 1.5, horizontalFov: true, samples: bad });
    assert.equal(cam.calibration.source, 'fallback');
    step(cam, 2.5);
    assert.ok(Number.isFinite(cam.currentPose.position.x));
    assert.ok(Number.isFinite(cam.currentPose.angles.y));
    cam.update(0);
    cam.update(999); // clamped by MAX_STEP_SEC
    assert.ok(Number.isFinite(cam.currentPose.angles.y));
});

test('9. 30 / 60 / 120 Hz time-step consistency', () => {
    const sc = twoLayerScene(25, 110);
    const runs = [30, 60, 120].map((hz) => {
        const cam = new VirtualCamera({ pose: makeBasePose(), aspect: 1.5, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
        step(cam, AUTO_PERIOD_SEC, 1 / hz);
        return cam.getState();
    });
    for (const r of runs) {
        assert.ok(Math.abs(r.currentPose.angles.y - (-180)) < 1e-5, `6s roundtrip yaw=${r.currentPose.angles.y}`);
        assert.ok(Math.abs(r.currentPose.position.x) < 1e-5);
    }
});

test('10. Touch interruption & smooth resume without jump', () => {
    const sc = twoLayerScene(25, 110);
    const cam = new VirtualCamera({ pose: makeBasePose(), aspect: 1.5, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
    step(cam, 2.5);
    assert.ok(cam.autoIntensity > 0.9);
    cam.setTouchActive(true);
    cam.rotateByPixels(25, 0);
    step(cam, 0.2);
    assert.equal(cam.autoIntensity, 0);
    const releasePose = { ...cam.currentPose.angles };
    cam.setTouchActive(false);
    step(cam, 1.51);
    assert.ok(Math.abs(cam.currentPose.angles.y - releasePose.y) < 0.05);
    step(cam, 1.0);
    assert.ok(cam.autoIntensity > 0.95);
});

test('11. Workspace PLY SHA-256 unchanged', () => {
    const expected = [
        ['G:/NRK-Spatial/ML-SHARP/outputs/dimensity/test_10_portrait.ply', 'b58d1b1bf6806094cf701daefe94707d2fc52bd033730fc56e4e9ae35bb5d56d'],
        ['G:/NRK-Spatial/ML-SHARP/outputs/dimensity/test_02_macro.ply', '643bc04b57821dbde9df75073355d3e0f8afa4f0f837de86b393d3f02963d672'],
        ['G:/NRK-Spatial/ML-SHARP/outputs/quality-compare/windows-fp32/06_architecture_blue_sky/06_architecture_blue_sky.ply', '4684f312d5f6c9f61f482692ed4797e28566de1442048815a702942c1411638d'],
    ];
    for (const [p, sha] of expected) {
        const h = crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
        assert.equal(h, sha, `Hash mismatch on ${p}`);
    }
});
