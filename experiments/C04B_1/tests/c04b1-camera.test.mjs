import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import {
    VirtualCamera,
    AUTO_PERIOD_SEC,
    DEG,
    buildHybridTrajectoryPose,
    computeF1ExactFov,
    estimateAdaptiveAnchor,
    measureParallax,
    measurePoseRobust,
    orbitPoseAroundPoint,
    prepareVisible,
    projectPoint,
    resolveDirectionSpec,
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

// Symmetric scene: 64 FG + 128 MID + 64 BG so nearest 25% is exact full FG plane & farthest 25% is exact full BG plane
function symmetricTwoPlaneScene(zFg = 20, zBg = 100, aspect = 1264 / 805, hf = true, fov = 28) {
    const tan = viewTans({ aspect, fov, horizontalFov: hf });
    const pts = [];
    const alpha = [];
    const ratio = [];
    const addGrid = (nx, ny, z) => {
        for (let ix = 0; ix < nx; ix++) {
            const u = (-0.75 + (ix / (nx - 1)) * 1.5);
            for (let iy = 0; iy < ny; iy++) {
                const v = (-0.75 + (iy / (ny - 1)) * 1.5);
                pts.push(-u * z * tan.tanH, v * z * tan.tanV, z);
                alpha.push(0.95);
                ratio.push(1.2);
            }
        }
    };
    const zMid = 2 / (1 / zFg + 1 / zBg);
    addGrid(8, 8, zFg);     // 64 = 25%
    addGrid(16, 8, zMid);   // 128 = 50%
    addGrid(8, 8, zBg);     // 64 = 25%
    return {
        pts: new Float32Array(pts),
        alpha: new Float32Array(alpha),
        ratio: new Float32Array(ratio),
    };
}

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
    assert.ok(Math.abs(computeF1ExactFov(photo, 1264 / 805, true) - 27.774) < 0.05);
    assert.ok(Math.abs(computeF1ExactFov(photo, 360 / 792, false) - 21.01) < 0.05);
    for (const [w, h, hf] of [[1264, 805, true], [360, 792, false], [412, 915, false], [800, 360, true]]) {
        const pose = makeBasePose({ distance: 5, fov: 25 });
        const cam = new VirtualCamera({ pose, aspect: w / h, horizontalFov: hf, autoEnabled: false });
        const anchor = { x: 0, y: 0, z: 5 };
        const p0 = projectPoint(cam.basePose, cam.view, anchor.x, anchor.y, anchor.z);
        cam.panByPixels(40, -25, h);
        const p1 = projectPoint(cam.basePose, cam.view, anchor.x, anchor.y, anchor.z);
        assert.ok(Math.abs((p1.u - p0.u) * 0.5 * w - 40) < 0.5);
        assert.ok(Math.abs(-(p1.v - p0.v) * 0.5 * h - (-25)) < 0.5);
    }
});

test('3. Adaptive anchor & interaction distance decoupling', () => {
    const sc = twoLayerScene(3.6, 16.5, 180, 1320, 0.075, 0.048);
    const pose = makeBasePose({ distance: 5, fov: 8.61 });
    const cam = new VirtualCamera({ pose, aspect: 1264 / 805, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
    const st = cam.getState();
    assert.ok(st.anchorDepthApplied >= 3.2 && st.anchorDepthApplied <= 4.5);
    assert.equal(st.auto.calibration.riskTier, 'high_macro_fragile');
    assert.ok(st.auto.calibration.amplitudeDeg <= 1.0);
    cam.zoomByScale(1.5);
    step(cam, 0.2);
    assert.ok(Math.abs(cam.basePose.distance - 5 / 1.5) < 1e-6);
    assert.ok(cam.getState().adaptiveAnchor.z >= 3.2 && cam.getState().adaptiveAnchor.z <= 4.5);
});

test('4. Continuous low-angle branch & non-monotonic / visibility guard', () => {
    const sc = twoLayerScene(35, 320, 400, 600, 0.62, 0.39);
    const pose = makeBasePose({ distance: 5, fov: 63.43 });
    const view = { aspect: 1264 / 805, horizontalFov: true };
    const sol = solveTrajectoryParallax(pose, view, sc.pts, 0.03, { trajectory: 'T4', extras: { alpha: sc.alpha, ratio: sc.ratio } });
    assert.ok(sol.amplitudeDeg > 0 && sol.amplitudeDeg < 5.5);
    assert.ok(sol.achievedParallax >= 0.0285 && sol.achievedParallax <= 0.0315);

    const narrow = twoLayerScene(10, 50, 200, 200, 0.08, 0.05);
    const guarded = solveTrajectoryParallax(makeBasePose({ fov: 9.0 }), view, narrow.pts, 0.50, {
        trajectory: 'T0', maxAngleDeg: 30, minKeptPct: 85, maxCropPct: 15, maxParallaxCap: 0.50,
    });
    assert.equal(guarded.clamped, true);
    assert.ok(guarded.amplitudeDeg < 15);
});

test('5. Asymmetric positive/negative direction bounds & symmetric auto clamp', () => {
    const pts = [], alpha = [];
    for (let i = 0; i < 400; i++) {
        const u = -0.2 + (i % 20) / 19 * 1.15;
        const v = (Math.floor(i / 20) / 19 - 0.5) * 1.4;
        const z = i < 200 ? 15 : 60;
        pts.push(-u * z * 0.3, v * z * 0.2, z);
        alpha.push(0.9);
    }
    const auto = solveAutoAmplitude(makeBasePose({ fov: 33 }), { aspect: 1.5, horizontalFov: true }, new Float32Array(pts), 0.03, { extras: { alpha: new Float32Array(alpha) } });
    assert.ok(auto.amplitudePosDeg > 0 && auto.amplitudeNegDeg > 0);
    assert.equal(auto.amplitudeDeg, Math.min(auto.amplitudePosDeg, auto.amplitudeNegDeg));
});

test('6. Four-quadrant mirror symmetry on known-depth symmetric scene (landscape & portrait)', () => {
    const invSqrt2 = Math.SQRT1_2;
    const dirs = [
        [invSqrt2, invSqrt2],
        [-invSqrt2, invSqrt2],
        [invSqrt2, -invSqrt2],
        [-invSqrt2, -invSqrt2],
    ];
    for (const [w, h, hf] of [[1264, 805, true], [360, 792, false]]) {
        const aspect = w / h;
        const fov = 28;
        const sc = symmetricTwoPlaneScene(20, 100, aspect, hf, fov);
        const pose = makeBasePose({ fov });
        const view = { aspect, horizontalFov: hf };
        const sols = dirs.map(([yd, pd]) => solveTrajectoryParallax(pose, view, sc.pts, 0.015, {
            yawDir: yd, pitchDir: pd, trajectory: 'T4',
            maxAngleDeg: 5.5, minKeptPct: 90, maxCropPct: 6, maxParallaxCap: 0.06, orbitBlend: 0.70,
            extras: { alpha: sc.alpha, ratio: sc.ratio },
        }));
        const amps = sols.map((s) => s.amplitudeDeg);
        const achs = sols.map((s) => s.achievedParallax);
        const crops = sols.map((s) => s.cropEstPct);
        assert.ok(Math.max(...amps) - Math.min(...amps) < 1e-6, `4-quad amplitude mismatch on ${w}x${h}: ${amps}`);
        assert.ok(Math.max(...achs) - Math.min(...achs) < 1e-6, `4-quad achieved mismatch on ${w}x${h}: ${achs}`);
        assert.ok(Math.max(...crops) - Math.min(...crops) < 1e-6, `4-quad crop mismatch on ${w}x${h}: ${crops}`);
        for (const s of sols) assert.equal(s.targetMet, true);
    }
});

test('7. Known-depth two-plane analytical parallax & orbit invariance check', () => {
    const aspect = 360 / 792, hf = false, fov = 28;
    const sc = symmetricTwoPlaneScene(20, 100, aspect, hf, fov);
    const pose = makeBasePose({ fov });
    const view = { aspect, horizontalFov: hf };
    const prep = prepareVisible(pose, view, sc.pts, { alpha: sc.alpha, ratio: sc.ratio });
    const tan = viewTans({ aspect, fov, horizontalFov: hf });

    // Small pure translation / T4 step dx, dy -> verify closed-form dual-plane differential parallax
    const anchorDepth = 20;
    const sDeg = 0.25;
    const blend = 0.7;

    // Horizontal
    const pH = buildHybridTrajectoryPose(pose, sDeg, 0, anchorDepth, blend);
    const mH = measurePoseRobust(pose, prep, pH, resolveDirectionSpec({ yawDir: 1, pitchDir: 0 }));
    const tx = anchorDepth * Math.sin(sDeg * DEG);
    const predH = 0.5 * tx * (1 / 20 - 1 / 100) / tan.tanH; // leading order; exact perspective with small yaw < 0.2° is within 1e-4
    assert.ok(Math.abs(mH.parallax - predH) < 2e-4, `H analytical diff: got ${mH.parallax}, pred ${predH}`);

    // Vertical
    const pV = buildHybridTrajectoryPose(pose, 0, sDeg, anchorDepth, blend);
    const mV = measurePoseRobust(pose, prep, pV, resolveDirectionSpec({ yawDir: 0, pitchDir: 1 }));
    const predV = 0.5 * tx * (1 / 20 - 1 / 100) / tan.tanV;
    assert.ok(Math.abs(mV.parallax - predV) < 2e-4, `V analytical diff: got ${mV.parallax}, pred ${predV}`);

    // Diagonal 45° additive check: signed projection along (+1/sqrt2, -1/sqrt2) must combine constructively (~0.707*(predH+predV)), NOT cancel!
    const sd = sDeg * Math.SQRT1_2;
    const pD = buildHybridTrajectoryPose(pose, sd, sd, anchorDepth, blend);
    const mD = measurePoseRobust(pose, prep, pD, resolveDirectionSpec({ yawDir: Math.SQRT1_2, pitchDir: Math.SQRT1_2 }));
    const predD = 0.5 * (tx * Math.SQRT1_2) * (1 / 20 - 1 / 100) * (1 / tan.tanH + 1 / tan.tanV) * Math.SQRT1_2;
    assert.ok(Math.abs(mD.parallax - predD) < 2e-4, `Diag analytical diff: got ${mD.parallax}, pred ${predD}`);
    assert.ok(mD.parallax > 0.5 * (mH.parallax + mV.parallax) * 0.9, 'Diagonal components must add constructively');

    // Orbit anchor projection invariance check
    const anc = { x: 1.5, y: -0.8, z: 25 };
    const p0 = projectPoint(pose, view, anc.x, anc.y, anc.z);
    const orb = orbitPoseAroundPoint(pose, anc, 3.2, -2.1);
    const p1 = projectPoint(orb, view, anc.x, anc.y, anc.z);
    assert.ok(Math.hypot(p1.u - p0.u, p1.v - p0.v) < 1e-12, 'Off-axis orbit must preserve anchor NDC projection');
});

test('8. Diagonal gyro combined unit-disk + polar clamping across 24 tilt angles', () => {
    const sc = twoLayerScene(3.6, 16.5, 180, 1320, 0.075, 0.048); // macro -> maxAngle=1.0, maxParallaxCap=0.03
    const cam = new VirtualCamera({
        pose: makeBasePose({ fov: 8.61 }),
        aspect: 360 / 792,
        horizontalFov: false,
        samples: sc.pts,
        sampleExtras: { alpha: sc.alpha, ratio: sc.ratio },
        gyroEnabled: true,
        gyroMotionMode: 'orbit',
    });
    const prep = prepareVisible(cam.basePose, cam.view, sc.pts, { alpha: sc.alpha, ratio: sc.ratio });
    cam.sensorOrientation(0, 0, 0);
    step(cam, 0.1);

    for (let a = 0; a < 360; a += 15) {
        const rad = a * DEG;
        // Over-tilt (25° magnitude > 15° limit) along all 24 polar directions
        cam.sensorOrientation(25 * Math.sin(rad), 25 * Math.cos(rad), 0);
        step(cam, 0.6);
        const st = cam.getState();
        const totalDefl = Math.hypot(st.gyro.out.yaw, st.gyro.out.pitch);
        assert.ok(totalDefl <= 1.0001, `Gyro polar deflection ${totalDefl} exceeded macro 1.0° cap at angle ${a}°`);
        const spec = resolveDirectionSpec({ yawDir: st.gyro.out.yaw || 1, pitchDir: st.gyro.out.pitch || 0 });
        const m = measurePoseRobust(cam.basePose, prep, st.currentPose, spec);
        assert.ok(m.keptPct >= 94.0, `Gyro keptPct ${m.keptPct} below 94% at angle ${a}°`);
        assert.ok(m.cropEstPct <= 3.5, `Gyro crop ${m.cropEstPct} exceeded 3.5% at angle ${a}°`);
    }
});

test('9. Over-cap enforcement & interpolated intermediate frame safety', () => {
    const macro = twoLayerScene(3.6, 16.5, 180, 1320, 0.075, 0.048);
    const view = { aspect: 360 / 792, horizontalFov: false };
    const overSol = solveTrajectoryParallax(makeBasePose({ fov: 8.61 }), view, macro.pts, 0.06, {
        trajectory: 'T4', axis: 'diagonal', extras: { alpha: macro.alpha, ratio: macro.ratio },
    });
    assert.equal(overSol.riskTier, 'high_macro_fragile');
    assert.equal(overSol.maxParallaxCap, 0.03);
    assert.equal(overSol.cappedTarget, 0.03);
    assert.equal(overSol.overCapRequested, true);
    assert.ok(overSol.achievedParallax <= 0.0315, `Macro must never solve to 6%, got ${overSol.achievedParallax}`);

    const prep = prepareVisible(makeBasePose({ fov: 8.61 }), view, macro.pts, { alpha: macro.alpha, ratio: macro.ratio });
    for (const f of [0.25, 0.5, 0.75, 1.0]) {
        const pf = buildHybridTrajectoryPose(makeBasePose({ fov: 8.61 }), overSol.yawDir * overSol.amplitudeDeg * f, overSol.pitchDir * overSol.amplitudeDeg * f, overSol.anchorDepth, overSol.orbitBlend);
        const mf = measurePoseRobust(makeBasePose({ fov: 8.61 }), prep, pf, resolveDirectionSpec({ yawDir: overSol.yawDir, pitchDir: overSol.pitchDir }));
        assert.ok(mf.keptPct >= 94.0 && mf.cropEstPct <= 3.5);
    }
});

test('10. Manual vs auto limit status & manualSoftGuard isolation', () => {
    const sc = twoLayerScene(25, 100);
    const camFree = new VirtualCamera({ pose: makeBasePose({ fov: 25 }), aspect: 360 / 792, horizontalFov: false, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
    assert.equal(camFree.getState().pathLimits.manualDragPanZoom, 'unclamped');
    camFree.rotateByPixels(500, 0); // 80° free rotation allowed when unclamped
    assert.ok(Math.abs(camFree.basePose.angles.y - (-180)) > 50);

    const camGuarded = new VirtualCamera({ pose: makeBasePose({ fov: 25 }), aspect: 360 / 792, horizontalFov: false, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio }, manualSoftGuard: true });
    assert.equal(camGuarded.getState().pathLimits.manualDragPanZoom, 'soft_guard_bounded');
    camGuarded.rotateByPixels(500, 0);
    assert.ok(Math.abs(camGuarded.basePose.angles.y - (-180)) <= 16.51);
});

test('11. FOV/viewport updates, recenter zero-drift, 30/60/120Hz, touch resume, abnormal fallback', () => {
    const sc = twoLayerScene(25, 110);
    const cam = new VirtualCamera({ pose: makeBasePose({ fov: 25 }), aspect: 1264 / 805, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
    step(cam, 2.5);
    const ampBefore = cam.calibration.amplitudeDeg;
    cam.setView(360 / 792, false);
    cam.setFov(32);
    step(cam, 0.016);
    assert.notEqual(cam.calibration.amplitudeDeg, ampBefore);

    // 30/60/120 Hz roundtrip
    for (const hz of [30, 60, 120]) {
        const c = new VirtualCamera({ pose: makeBasePose(), aspect: 1.5, horizontalFov: true, samples: sc.pts, sampleExtras: { alpha: sc.alpha, ratio: sc.ratio } });
        step(c, AUTO_PERIOD_SEC, 1 / hz);
        assert.ok(Math.abs(c.currentPose.angles.y - (-180)) < 1e-5);
    }

    // Touch & recenter
    cam.setTouchActive(true);
    cam.rotateByPixels(40, -15);
    cam.setJoystick(0.8, -0.5, true);
    step(cam, 0.25);
    assert.equal(cam.autoIntensity, 0);
    cam.setJoystick(0, 0, false);
    cam.setTouchActive(false);
    step(cam, 2.6);
    assert.ok(cam.autoIntensity > 0.95);
    cam.recenter();
    step(cam, 0.7);
    assert.ok(cam.getState().drift.basePosition < 1e-9);

    // Corrupt samples fallback
    const bad = new Float32Array([NaN, 0, 5, Infinity, -Infinity, 10, 0, 0, -5, 1, 2, 3]);
    const cBad = new VirtualCamera({ pose: makeBasePose(), aspect: 1.5, horizontalFov: true, samples: bad });
    assert.equal(cBad.calibration.source, 'fallback');
    cBad.update(999);
    assert.ok(Number.isFinite(cBad.currentPose.angles.y));
});

test('12. Workspace PLY SHA-256 unchanged', () => {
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
