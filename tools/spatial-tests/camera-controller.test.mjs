import test from 'node:test';
import assert from 'node:assert/strict';
import {
    VirtualCamera,
    poseFromCamera,
    forwardVec,
    focusPoint,
    orbitPoseAroundAnchor,
    measureParallax,
    projectPoint,
    solveAutoAmplitude,
    solveParallax,
    AUTO_PRESETS,
    AUTO_TARGET_PARALLAX,
    AUTO_PERIOD_SEC,
    RECENTER_DURATION_SEC,
    GYRO_DEADZONE_DEG,
    GYRO_CAMERA_LIMIT_DEG,
    GYRO_TILT_LIMIT_DEG,
    GYRO_TARGET_PARALLAX,
    GYRO_FALLBACK_AMPLITUDE_DEG,
    GYRO_FILTER_TAU_SEC,
    MAX_PITCH,
    MIN_DIST,
    MAX_DIST,
    normalizeScreenAngle
} from '../../ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/virtual-camera.js';

const DEG = Math.PI / 180;

function basePose(overrides = {}) {
    return {
        position: { x: 0, y: 0, z: 0, ...(overrides.position || {}) },
        angles: { x: 0, y: 180, z: 0, ...(overrides.angles || {}) },
        distance: overrides.distance === undefined ? 1 : overrides.distance,
        fov: overrides.fov === undefined ? 50 : overrides.fov
    };
}

function makeCamera(options = {}) {
    return new VirtualCamera({
        pose: basePose(options.poseOptions || {}),
        aspect: options.aspect === undefined ? 0.5 : options.aspect,
        horizontalFov: options.horizontalFov === undefined ? false : options.horizontalFov,
        samples: options.samples || null,
        preset: options.preset || 'natural',
        autoEnabled: options.autoEnabled === undefined ? true : options.autoEnabled,
        gyroEnabled: options.gyroEnabled === true,
        gyroMotionMode: options.gyroMotionMode === undefined ? 'rotate' : options.gyroMotionMode
    });
}

function step(cam, seconds, dt = 1 / 60, each) {
    const frames = Math.max(1, Math.round(seconds / dt));
    const actual = seconds / frames;
    for (let i = 0; i < frames; i++) {
        cam.update(actual);
        if (each) each(cam, i, actual);
    }
    return cam;
}

function angleDiff(a, b) {
    return Math.abs(a - b);
}

function gyroZero(cam, beta = 0, gamma = 0, angle = 0, settle = 0.5) {
    cam.sensorOrientation(beta, gamma, angle);
    step(cam, settle, 1 / 60);
}

function sampleBoxScene() {
    const points = [];
    for (let ix = 0; ix < 10; ix++) {
        for (let iy = 0; iy < 10; iy++) {
            for (let iz = 0; iz < 10; iz++) {
                const x = -0.45 + ix * 0.1;
                const y = -0.9 + iy * 0.2;
                const z = 2 + iz * 0.45;
                points.push(x, y, z);
            }
        }
    }
    return new Float32Array(points);
}

test('auto motion: default on, ramp-in, continuous, 6 s closed round trip', () => {
    const cam = makeCamera();
    assert.equal(cam.autoEnabled, true);
    assert.equal(cam.gyroEnabled, false);
    assert.equal(AUTO_PERIOD_SEC, 6);

    let maxYawStep = 0;
    let maxPosStep = 0;
    let prev = cam.currentPose;
    step(cam, 0.2, 1 / 60);
    assert.ok(cam.autoIntensity > 0 && cam.autoIntensity < 1, 'should fade in after entering preview');

    step(cam, 2.8, 1 / 60, (c) => {
        const p = c.currentPose;
        const dyaw = angleDiff(p.angles.y, prev.angles.y);
        const dpos = Math.hypot(
            p.position.x - prev.position.x,
            p.position.y - prev.position.y,
            p.position.z - prev.position.z
        );
        maxYawStep = Math.max(maxYawStep, dyaw);
        maxPosStep = Math.max(maxPosStep, dpos);
        prev = JSON.parse(JSON.stringify(p));
    });
    assert.equal(cam.autoIntensity, 1);
    assert.ok(maxYawStep < 0.05, `max per-frame yaw step ${maxYawStep} deg too large`);
    assert.ok(maxPosStep < 0.002, `max per-frame position step ${maxPosStep} too large`);

    // pick two points exactly 6 s apart in the settled loop: yaw offset from base must close
    step(cam, 1.0, 1 / 60);
    const a = cam.getState();
    step(cam, 6.0, 1 / 60);
    const b = cam.getState();
    const offA = a.currentPose.angles.y - a.basePose.angles.y;
    const offB = b.currentPose.angles.y - b.basePose.angles.y;
    assert.ok(angleDiff(a.currentPose.angles.y, b.currentPose.angles.y) < 1e-6, `loop not closed: ${offA} vs ${offB}`);
    assert.ok(Math.hypot(
        a.currentPose.position.x - b.currentPose.position.x,
        a.currentPose.position.y - b.currentPose.position.y,
        a.currentPose.position.z - b.currentPose.position.z
    ) < 1e-6, 'orbit position did not close');
    assert.ok(Math.abs(a.auto.phase - b.auto.phase) < 1e-6);
    assert.ok(Math.abs(b.auto.clockSec - a.auto.clockSec - 6) < 1e-4);

    // half period is opposite phase, magnitude symmetric
    step(cam, 3.0, 1 / 60);
    const c = cam.getState();
    const offC = c.currentPose.angles.y - c.basePose.angles.y;
    assert.ok(Math.abs(offC + offB) < 1e-4, `half-period mirror mismatch: ${offB} vs ${offC}`);

    // orbit pivot = base focus point, distance and fov preserved
    const s = cam.getState();
    const focusBefore = focusPoint(s.basePose);
    const focusCur = focusPoint(s.currentPose);
    assert.ok(Math.hypot(focusBefore.x - focusCur.x, focusBefore.y - focusCur.y, focusBefore.z - focusCur.z) < 1e-9);
    assert.ok(Math.abs(s.currentPose.distance - s.basePose.distance) < 1e-12);
    assert.equal(s.currentPose.fov, s.basePose.fov);
});

test('auto motion: initial anchor and base pose do not drift over 10 minutes', () => {
    const cam = makeCamera();
    const init = cam.getState();
    step(cam, 600, 1 / 30);
    const end = cam.getState();
    assert.deepEqual(end.initialPose, init.initialPose);
    assert.deepEqual(end.basePose, init.initialPose);
    assert.deepEqual(end.initialAnchor, init.initialAnchor);
    assert.ok(end.drift.basePosition === 0);
    assert.ok(end.drift.baseAngles === 0);
    assert.ok(end.drift.anchorPosition === 0);
    assert.ok(Math.abs(end.auto.clockSec - 600) < 1e-6);

    cam.setAutoEnabled(false);
    step(cam, 0.5, 1 / 60);
    const manual = cam.getState();
    assert.equal(manual.mode, 'manual');
    assert.deepEqual(manual.currentPose, manual.basePose);
    assert.equal(cam.autoIntensity, 0);
});

test('touch takeover is immediate (brief fade), suppresses auto, resumes around new base after 1.5 s without jumps', () => {
    const cam = makeCamera();
    step(cam, 2.0, 1 / 60);
    assert.equal(cam.autoIntensity, 1);
    const beforeTouch = cam.getState();
    assert.ok(Math.abs(beforeTouch.auto.thetaDeg) > 0.1);

    let fadeSteps = [];
    let prevYaw = cam.currentPose.angles.y;
    cam.setTouchActive(true);
    step(cam, 0.2, 1 / 60, (c) => {
        fadeSteps.push({ dyaw: angleDiff(c.currentPose.angles.y, prevYaw), intensity: c.autoIntensity });
        prevYaw = c.currentPose.angles.y;
    });
    assert.equal(cam.interacting, true);
    assert.ok(cam.autoIntensity === 0, 'auto should be suppressed while touching');
    assert.ok(fadeSteps.every((f) => f.dyaw < 0.15), 'takeover must not jump: ' + Math.max(...fadeSteps.map((f) => f.dyaw)));
    assert.ok(angleDiff(cam.currentPose.angles.y, cam.basePose.angles.y) < 1e-9);

    // drag while held: base changes; auto stays off
    cam.rotateByPixels(-50, 0);
    assert.ok(angleDiff(cam.basePose.angles.y, 188) < 1e-9);
    step(cam, 0.5, 1 / 60);
    const held = cam.getState();
    assert.ok(angleDiff(held.currentPose.angles.y, held.basePose.angles.y) < 1e-9);
    assert.equal(cam.autoIntensity, 0);

    // release: remains at new base for 1.5 s, then eases back without discontinuity
    const releaseBase = JSON.parse(JSON.stringify(cam.basePose));
    cam.setTouchActive(false);
    let firstMotionTime = null;
    let elapsed = 0;
    let maxStep = 0;
    let prev = cam.currentPose.angles.y;
    const dt = 1 / 60;
    for (let i = 0; i < 180; i++) {
        cam.update(dt);
        elapsed += dt;
        const yaw = cam.currentPose.angles.y;
        maxStep = Math.max(maxStep, angleDiff(yaw, prev));
        prev = yaw;
        if (firstMotionTime === null && angleDiff(yaw, releaseBase.angles.y) > 1e-6) firstMotionTime = elapsed;
    }
    assert.ok(firstMotionTime !== null, 'auto never resumed');
    assert.ok(firstMotionTime >= 1.48 && firstMotionTime <= 1.56, `resume delay was ${firstMotionTime}s`);
    assert.ok(maxStep < 0.03, `resume jumped ${maxStep} deg in one frame`);
    assert.ok(cam.autoIntensity > 0.9, 'auto should have ramped back up');
    const resumed = cam.getState();
    assert.deepEqual(resumed.basePose, releaseBase, 'auto motion must not alter the post-drag base pose');
    // Orbit is around the new base/anchor
    const theta = resumed.currentPose.angles.y - resumed.basePose.angles.y;
    const expected = resumed.auto.thetaDeg;
    assert.ok(Math.abs(theta - expected) < 1e-9);
    const anchor = focusPoint(resumed.basePose);
    const focusNow = focusPoint(resumed.currentPose);
    assert.ok(Math.hypot(anchor.x - focusNow.x, anchor.y - focusNow.y, anchor.z - focusNow.z) < 1e-9);
});

test('joystick takeover works while auto is on and auto resumes after release', () => {
    const cam = makeCamera();
    step(cam, 1.5, 1 / 60);
    const z0 = cam.basePose.position.z;
    cam.setJoystick(0, -1, true);
    step(cam, 0.5, 1 / 60);
    assert.ok(cam.basePose.position.z > z0 + 0.2, 'forward joystick should move base along view forward');
    assert.equal(cam.autoIntensity, 0);
    assert.ok(angleDiff(cam.currentPose.angles.y, cam.basePose.angles.y) < 1e-9);
    const zHold = cam.basePose.position.z;
    cam.setJoystick(0, 0, false);
    step(cam, 0.5, 1 / 60);
    assert.ok(Math.abs(cam.basePose.position.z - zHold) < 1e-9, 'joystick release must stop translation');
    assert.ok(cam.autoIntensity === 0);
    step(cam, 2.5, 1 / 60);
    assert.ok(cam.autoIntensity > 0.5, 'auto should resume after joystick release');
    assert.ok(Math.abs(cam.basePose.position.z - zHold) < 1e-9);
});

test('manual gestures: rotation, pitch clamp, panning and zoom preserve focus point', () => {
    const cam = makeCamera({ autoEnabled: false });
    const focus0 = focusPoint(cam.basePose);
    cam.zoomByScale(2.0);
    assert.ok(Math.abs(cam.basePose.distance - 0.5) < 1e-12);
    const focus1 = focusPoint(cam.basePose);
    assert.ok(Math.hypot(focus0.x - focus1.x, focus0.y - focus1.y, focus0.z - focus1.z) < 1e-9);
    cam.zoomByScale(0.25);
    assert.ok(Math.abs(cam.basePose.distance - 2.0) < 1e-12);
    const focus2 = focusPoint(cam.basePose);
    assert.ok(Math.hypot(focus0.x - focus2.x, focus0.y - focus2.y, focus0.z - focus2.z) < 1e-9);
    cam.zoomByScale(1e9);
    assert.equal(cam.basePose.distance, MIN_DIST);
    cam.zoomByScale(1e-9);
    assert.equal(cam.basePose.distance, MAX_DIST);

    const c2 = makeCamera({ autoEnabled: false });
    c2.rotateByPixels(0, -100000);
    assert.ok(Math.abs(c2.basePose.angles.x - MAX_PITCH) < 1e-9);
    c2.rotateByPixels(0, 100000);
    assert.ok(Math.abs(c2.basePose.angles.x + MAX_PITCH) < 1e-9);
    c2.rotateByPixels(100, 0);
    assert.ok(Math.abs(c2.basePose.angles.y - (180 - 16)) < 1e-9);
    assert.equal(c2.basePose.angles.z, 0);

    const c3 = makeCamera({ autoEnabled: false });
    const p0 = JSON.parse(JSON.stringify(c3.basePose.position));
    c3.panByPixels(100, 0, 800);
    // dragging content right moves the camera toward screen-left (at yaw 180 that is world +x)
    assert.ok(c3.basePose.position.x > p0.x);
    assert.ok(Math.abs(c3.basePose.position.y - p0.y) < 1e-12 && Math.abs(c3.basePose.position.z - p0.z) < 1e-12);
    c3.panByPixels(0, 100, 800);
    assert.ok(c3.basePose.position.y > p0.y);
});

test('recenter returns exactly to initial pose and restarts auto after the delay', () => {
    const cam = makeCamera();
    step(cam, 2, 1 / 60);
    cam.rotateByPixels(-200, 80);
    cam.zoomByScale(0.5);
    cam.panByPixels(30, 20, 800);
    assert.ok(cam.getState().drift.basePosition > 0);
    cam.recenter();
    assert.equal(cam.recenterState.active, true);
    cam.update(1 / 60);
    assert.ok(cam.autoIntensity < 1, 'auto motion must be suppressed while recentering');
    step(cam, RECENTER_DURATION_SEC / 2, 1 / 60);
    assert.ok(cam.recenterState.active);
    step(cam, RECENTER_DURATION_SEC / 2 + 1 / 60, 1 / 60);
    const s = cam.getState();
    assert.equal(s.recenter.active, false);
    assert.deepEqual(s.basePose, s.initialPose);
    assert.ok(s.auto.clockSec < 0.1, 'auto clock should restart after recenter');
    assert.equal(s.auto.intensity, 0, 'auto must wait after recenter');
    step(cam, 1.0, 1 / 60);
    assert.ok(cam.autoIntensity === 0);
    step(cam, 2.0, 1 / 60);
    assert.ok(cam.autoIntensity > 0.9, 'auto should resume after recenter delay');
});

test('gyro: zero at current attitude, deadzone, low-pass, limits and ±3° camera offset', () => {
    const cam = makeCamera({ autoEnabled: false, gyroEnabled: true });
    assert.equal(cam.autoEnabled, false);
    assert.equal(cam.gyroEnabled, true);
    step(cam, 0.3, 1 / 60);
    assert.equal(cam.gyroIntensity, 0, 'no sensor data means no motion');
    assert.deepEqual(cam.currentPose, cam.basePose);

    gyroZero(cam, 12, -5, 0);
    assert.equal(cam.getState().gyro.zeroPending, false);
    assert.ok(angleDiff(cam.currentPose.angles.y, cam.basePose.angles.y) < 1e-9);
    assert.ok(angleDiff(cam.currentPose.angles.x, cam.basePose.angles.x) < 1e-9);

    // move 5° right (gamma) -> yaw camera offset (5-0.25)*3/(15-0.25)
    cam.sensorOrientation(12, 0, 0);
    step(cam, 1.0, 1 / 60);
    const expected = (5 - GYRO_DEADZONE_DEG) * GYRO_CAMERA_LIMIT_DEG / (GYRO_TILT_LIMIT_DEG - GYRO_DEADZONE_DEG);
    let s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw - expected) < 0.01, `yaw ${s.gyro.out.yaw} vs ${expected}`);
    assert.ok(Math.abs(s.currentPose.angles.y - (cam.basePose.angles.y + s.gyro.out.yaw)) < 1e-9);
    assert.ok(Math.abs(s.currentPose.angles.x - cam.basePose.angles.x) < 0.01);

    // deadzone: 0.15° away from zero
    gyroZero(cam, 12, -5, 0, 0.5);
    cam.sensorOrientation(12.15, -5, 0);
    step(cam, 1.5, 1 / 60);
    s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw) < 1e-9 && Math.abs(s.gyro.out.pitch) < 1e-9, 'deadzone should suppress tiny tilt');

    // limits: 45° tilt clamps to 15° tilt equivalent (3° camera)
    gyroZero(cam, 0, 0, 0, 0.5);
    cam.sensorOrientation(45, 0, 0);
    step(cam, 1.5, 1 / 60);
    s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.pitch - GYRO_CAMERA_LIMIT_DEG) < 1e-6, 'pitch should clamp to +3°');
    cam.sensorOrientation(-45, 0, 0);
    step(cam, 1.5, 1 / 60);
    s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.pitch + GYRO_CAMERA_LIMIT_DEG) < 1e-6, 'pitch should clamp to -3°');
    assert.ok(Math.abs(s.currentPose.angles.x) <= MAX_PITCH);

    // low-pass: filter approaches raw exponentially, smaller than raw after one frame
    const c2 = makeCamera({ autoEnabled: false, gyroEnabled: true });
    gyroZero(c2, 0, 0, 0, 0.5);
    c2.sensorOrientation(0, 10, 0);
    c2.update(1 / 60);
    const alpha = 1 - Math.exp(-(1 / 60) / GYRO_FILTER_TAU_SEC);
    assert.ok(Math.abs(c2.filteredSample.yawTilt - 10 * alpha) < 1e-6, 'first filtered sample should be EMA step');
    step(c2, 1.0, 1 / 60);
    assert.ok(Math.abs(c2.filteredSample.yawTilt - 10) < 0.02, 'filter should converge');
});

test('gyro: screen orientation mapping and zero recalibration across portrait/landscape', () => {
    assert.equal(normalizeScreenAngle(90), 90);
    assert.equal(normalizeScreenAngle(179), 180);
    assert.equal(normalizeScreenAngle(-90), 270);
    assert.equal(normalizeScreenAngle(360), 0);

    const cam = makeCamera({ autoEnabled: false, gyroEnabled: true });
    const beta = 10;
    const gamma = 6;
    cam.sensorOrientation(beta, gamma, 0);
    let raw = cam.getState().gyro.raw;
    assert.ok(Math.abs(raw.yawTilt - gamma * Math.cos(0)) < 1e-9);
    assert.ok(Math.abs(raw.pitchTilt - beta) < 1e-9);
    cam.sensorOrientation(beta, gamma, 90);
    raw = cam.getState().gyro.raw;
    assert.ok(Math.abs(raw.yawTilt - (-beta)) < 1e-9);
    assert.ok(Math.abs(raw.pitchTilt - gamma) < 1e-9);
    cam.sensorOrientation(beta, gamma, 180);
    raw = cam.getState().gyro.raw;
    assert.ok(Math.abs(raw.yawTilt + gamma) < 1e-9);
    assert.ok(Math.abs(raw.pitchTilt + beta) < 1e-9);
    cam.sensorOrientation(beta, gamma, 270);
    raw = cam.getState().gyro.raw;
    assert.ok(Math.abs(raw.yawTilt - beta) < 1e-9);
    assert.ok(Math.abs(raw.pitchTilt + gamma) < 1e-9);

    // landscape: zero is taken at the first attitude after rotation, then respond to new tilt
    const land = makeCamera({ autoEnabled: false, gyroEnabled: true });
    land.sensorOrientation(0, 0, 90);
    step(land, 0.6, 1 / 60);
    land.sensorOrientation(0, 0, 90);
    step(land, 0.4, 1 / 60);
    assert.ok(Math.abs(land.gyroOut.yaw) < 1e-9);
    land.sensorOrientation(8, 0, 90); // in landscape beta drives yaw (negative)
    step(land, 1.2, 1 / 60);
    const s = land.getState();
    assert.ok(s.gyro.out.yaw < -1.5 && s.gyro.out.yaw >= -3, `landscape yaw ${s.gyro.out.yaw}`);
    assert.ok(Math.abs(s.gyro.out.pitch) < 0.01);

    // rotate to new screen angle while tilted: zero pending, output decays and re-anchors
    land.sensorOrientation(8, 0, 0);
    step(land, 0.6, 1 / 60);
    const after = land.getState();
    assert.ok(after.gyro.zeroPending === false);
    assert.ok(Math.abs(after.gyro.out.yaw) < 0.05, 'must re-zero after screen rotation, not keep old offset');
});

test('gyro: background pause, resume re-zero, recalibration and touch fallback', () => {
    const cam = makeCamera({ autoEnabled: false, gyroEnabled: true });
    gyroZero(cam, 0, 0, 0, 0.5);
    cam.sensorOrientation(0, 10, 0);
    step(cam, 1.0, 1 / 60);
    assert.ok(cam.gyroOut.yaw > 1.5);
    const frozen = JSON.parse(JSON.stringify(cam.currentPose));
    const intensityBefore = cam.gyroIntensity;

    cam.setBackground(true);
    step(cam, 1.0, 1 / 60);
    assert.deepEqual(cam.currentPose, frozen);
    assert.equal(cam.getState().gyro.intensity, intensityBefore);

    // on resume the stale pre-background offset must not reappear; the first fresh sample
    // after resume becomes the new zero at whatever attitude the phone is held
    cam.setBackground(false);
    step(cam, 0.3, 1 / 60);
    let s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw) < 0.03, `resume should wait for fresh sample: ${s.gyro.out.yaw}`);
    cam.sensorOrientation(0, 25, 0);
    step(cam, 0.4, 1 / 60);
    s = cam.getState();
    assert.equal(s.gyro.zeroPending, false);
    assert.ok(Math.abs(s.gyro.out.yaw) < 0.03, `resume should re-zero: ${s.gyro.out.yaw}`);
    // after resume, a tilt relative to that new zero drives the camera again
    cam.sensorOrientation(0, 30, 0);
    step(cam, 1.0, 1 / 60);
    s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw - (5 - GYRO_DEADZONE_DEG) * GYRO_CAMERA_LIMIT_DEG / (GYRO_TILT_LIMIT_DEG - GYRO_DEADZONE_DEG)) < 0.15, `post-resume tilt offset ${s.gyro.out.yaw}`);

    // recalibration at current attitude removes offset smoothly (fade)
    cam.recalibrateGyro();
    step(cam, 0.4, 1 / 60);
    s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw) < 0.03, `recalibrate should zero offset, got ${s.gyro.out.yaw}`);

    // touch takeover while gyro enabled: gyro fades, drag works, release re-zeros
    cam.sensorOrientation(0, 10, 0);
    step(cam, 0.8, 1 / 60);
    assert.ok(Math.abs(cam.gyroOut.yaw) > 0.5);
    cam.setTouchActive(true);
    step(cam, 0.2, 1 / 60);
    assert.ok(Math.abs(cam.gyroOut.yaw) < 1e-9, 'gyro offset should vanish while dragging');
    const yaw0 = cam.basePose.angles.y;
    cam.rotateByPixels(-30, 0);
    assert.ok(Math.abs(cam.basePose.angles.y - (yaw0 + 4.8)) < 1e-9);
    cam.setTouchActive(false);
    step(cam, 0.3, 1 / 60);
    s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw) < 0.03, 'release should re-zero gyro at current attitude');

    // sensor unavailable: no motion, touch still works
    cam.setSensorAvailability(false, 'no-events');
    step(cam, 0.5, 1 / 60);
    s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw) < 1e-9);
    const before = cam.basePose.angles.y;
    cam.setTouchActive(true);
    cam.rotateByPixels(-10, 0);
    step(cam, 0.1, 1 / 60);
    assert.ok(Math.abs(cam.basePose.angles.y - (before + 1.6)) < 1e-9);
    cam.setTouchActive(false);
});

test('mode arbitration: auto and gyro never move the camera simultaneously', () => {
    const cam = makeCamera();
    step(cam, 2.0, 1 / 60);
    assert.equal(cam.autoIntensity, 1);

    cam.setGyroEnabled(true);
    cam.sensorOrientation(0, 0, 0);
    let overlap = 0;
    let maxStep = 0;
    let prev = cam.currentPose.angles.y;
    for (let i = 0; i < 180; i++) {
        if (i >= 20 && i < 50) cam.sensorOrientation(0, (i - 19) * (10 / 30), 0);
        cam.update(1 / 60);
        const autoPart = Math.abs(cam.autoThetaDeg);
        const gyroPart = Math.abs(cam.gyroOut.yaw) + Math.abs(cam.gyroOut.pitch);
        if (autoPart > 1e-6 && gyroPart > 1e-6) overlap++;
        maxStep = Math.max(maxStep, angleDiff(cam.currentPose.angles.y, prev));
        prev = cam.currentPose.angles.y;
    }
    const s = cam.getState();
    assert.equal(s.gyro.enabled, true);
    assert.equal(s.autoEnabled, false);
    assert.equal(overlap, 0, 'auto and gyro offsets overlapped');
    assert.ok(maxStep < 0.2, `mode switch jumped ${maxStep}`);
    assert.ok(Math.abs(s.gyro.out.yaw) > 1.5, 'gyro should be active after auto fades out');
    assert.ok(s.auto.intensity === 0);

    cam.setAutoEnabled(true);
    assert.equal(cam.gyroEnabled, false);
    overlap = 0;
    for (let i = 0; i < 180; i++) {
        cam.update(1 / 60);
        const gyroPart = Math.abs(cam.gyroOut.yaw) + Math.abs(cam.gyroOut.pitch);
        if (Math.abs(cam.autoThetaDeg) > 1e-6 && gyroPart > 1e-6) overlap++;
    }
    assert.equal(overlap, 0);
    assert.ok(cam.autoIntensity > 0.9);
});

test('auto amplitude calibration solves actual projected parallax for 0.5% / 1% / 1.5% targets', () => {
    const samples = sampleBoxScene();
    const pose = basePose();
    const view = { aspect: 0.5, horizontalFov: false };

    const results = {};
    for (const preset of AUTO_PRESETS) {
        const target = AUTO_TARGET_PARALLAX[preset];
        const solved = solveAutoAmplitude(pose, view, samples, target);
        assert.ok(solved, 'scene must be visible');
        assert.equal(solved.clamped, false);
        assert.ok(solved.amplitudeDeg > 0.01 && solved.amplitudeDeg <= 6);
        assert.ok(Math.abs(solved.achievedParallax - target) < 1e-5, `${preset} achieved ${solved.achievedParallax} vs ${target}`);
        results[preset] = solved;
    }
    assert.ok(results.light.amplitudeDeg < results.natural.amplitudeDeg);
    assert.ok(results.natural.amplitudeDeg < results.strong.amplitudeDeg);

    // independent verification with projectPoint(): near/far quarter medians of u-displacement
    const amp = results.natural.amplitudeDeg;
    const peak = orbitPoseAroundAnchor(pose, amp);
    const vis = [];
    const n = samples.length / 3;
    for (let i = 0; i < n; i++) {
        const x = samples[i * 3], y = samples[i * 3 + 1], z = samples[i * 3 + 2];
        const a = projectPoint(pose, view, x, y, z);
        const b = projectPoint(peak, view, x, y, z);
        if (!a || !b) continue;
        if (Math.abs(a.u) > 1 || Math.abs(a.v) > 1) continue;
        vis.push({ depth: a.depth, du: (b.u - a.u) * 0.5 });
    }
    vis.sort((a, b) => a.depth - b.depth);
    const layer = Math.max(1, Math.floor(vis.length * 0.25));
    const median = (arr) => {
        const s = arr.slice().sort((a, b) => a - b);
        const m = s.length >> 1;
        return s.length % 2 ? s[m] : (s[m - 1] + s[m]) * 0.5;
    };
    const near = median(vis.slice(0, layer).map((v) => v.du));
    const far = median(vis.slice(-layer).map((v) => v.du));
    const independent = Math.abs(far - near);
    assert.ok(Math.abs(independent - 0.01) < 2e-4, `independent parallax ${independent} != 1%`);

    // a target that cannot be reached with the ±6° swing clamps
    const huge = solveAutoAmplitude(pose, view, samples, 0.5);
    assert.equal(huge.clamped, true);
    assert.equal(huge.amplitudeDeg, 6);

    // controller drives calibrated amplitude and reports it
    const cam = makeCamera({ samples });
    assert.equal(cam.calibration.source, 'ply');
    assert.ok(Math.abs(cam.calibration.amplitudeDeg - results.natural.amplitudeDeg) < 1e-6);
    cam.setPreset('light');
    assert.equal(cam.preset, 'light');
    assert.ok(Math.abs(cam.calibration.targetParallax - 0.005) < 1e-12);
    cam.setPreset('strong');
    assert.ok(cam.calibration.amplitudeDeg > results.natural.amplitudeDeg);
    const fallback = makeCamera();
    assert.equal(fallback.calibration.source, 'fallback');
    assert.equal(fallback.calibration.amplitudeDeg, 0.6);
    fallback.setPreset('strong');
    assert.equal(fallback.calibration.amplitudeDeg, 0.9);
});

test('30 / 60 / 120 Hz update rates produce consistent auto motion and gyro response', () => {
    const poses = {};
    for (const hz of [30, 60, 120]) {
        const cam = makeCamera();
        step(cam, 6, 1 / hz);
        poses[hz] = cam.getState();
    }
    for (const hz of [30, 120]) {
        const a = poses[hz];
        const b = poses[60];
        assert.ok(angleDiff(a.currentPose.angles.y, b.currentPose.angles.y) < 1e-4, `${hz}Hz yaw diff ${a.currentPose.angles.y - b.currentPose.angles.y}`);
        assert.ok(angleDiff(a.currentPose.angles.x, b.currentPose.angles.x) < 1e-6);
        assert.ok(Math.hypot(
            a.currentPose.position.x - b.currentPose.position.x,
            a.currentPose.position.y - b.currentPose.position.y,
            a.currentPose.position.z - b.currentPose.position.z
        ) < 1e-6, `${hz}Hz position differs`);
        assert.ok(Math.abs(a.auto.clockSec - b.auto.clockSec) < 1e-4);
        assert.ok(Math.abs(a.auto.intensity - b.auto.intensity) < 1e-4);
    }

    const gyroOut = {};
    for (const hz of [30, 60, 120]) {
        const cam = makeCamera({ autoEnabled: false, gyroEnabled: true });
        gyroZero(cam, 0, 0, 0, 0.5);
        cam.sensorOrientation(0, 10, 0);
        step(cam, 1.5, 1 / hz);
        gyroOut[hz] = cam.gyroOut.yaw;
    }
    assert.ok(Math.abs(gyroOut[30] - gyroOut[60]) < 0.005, `gyro 30 vs 60: ${gyroOut[30] - gyroOut[60]}`);
    assert.ok(Math.abs(gyroOut[120] - gyroOut[60]) < 0.005, `gyro 120 vs 60: ${gyroOut[120] - gyroOut[60]}`);
});

test('FOV updates propagate into the controller base pose', () => {
    const cam = makeCamera({ autoEnabled: false });
    cam.setFov(42.5);
    assert.equal(cam.basePose.fov, 42.5);
    assert.equal(cam.initialPose.fov, 42.5);
    const fakeCam = {
        position: { x: 1, y: 2, z: 3 },
        angles: { x: 4, y: 5, z: 6 },
        distance: 7,
        fov: 50
    };
    const c2 = new VirtualCamera({ pose: poseFromCamera(fakeCam), autoEnabled: false });
    c2.update(0.016);
    c2.writeToCamera(fakeCam);
    assert.equal(fakeCam.position.x, 1);
    assert.equal(fakeCam.angles.y, 5);
    assert.equal(fakeCam.distance, 7);
    assert.equal(fakeCam.fov, 50);
});

// ---- C-03.1: gyroscope spatial orbit, safety limits, reliability ----

function makeOrbitCamera(options = {}) {
    return new VirtualCamera({
        pose: basePose(options.poseOptions || {}),
        aspect: options.aspect === undefined ? 0.5 : options.aspect,
        horizontalFov: options.horizontalFov === undefined ? false : options.horizontalFov,
        samples: options.samples || null,
        preset: 'natural',
        autoEnabled: options.autoEnabled === undefined ? false : options.autoEnabled,
        gyroEnabled: options.gyroEnabled === undefined ? true : options.gyroEnabled,
        gyroMotionMode: options.gyroMotionMode || 'orbit'
    });
}

function farSceneSamples() {
    const points = [];
    for (let ix = 0; ix < 6; ix++) {
        for (let iy = 0; iy < 6; iy++) {
            for (let iz = 0; iz < 3; iz++) {
                points.push(-15 + ix * 6, -15 + iy * 6, 100 + iz * 2);
            }
        }
    }
    return new Float32Array(points);
}

function anchorProjection(cam) {
    const s = cam.getState();
    return projectPoint(s.currentPose, s.view, s.anchor.x, s.anchor.y, s.anchor.z);
}

function independentParallax(base, view, samples, yawDeg, pitchDeg, axis) {
    const peak = orbitPoseAroundAnchor(base, yawDeg, pitchDeg);
    const vis = [];
    const n = samples.length / 3;
    for (let i = 0; i < n; i++) {
        const x = samples[i * 3];
        const y = samples[i * 3 + 1];
        const z = samples[i * 3 + 2];
        const a = projectPoint(base, view, x, y, z);
        if (!a || Math.abs(a.u) > 1 || Math.abs(a.v) > 1) continue;
        const b = projectPoint(peak, view, x, y, z);
        if (!b) continue;
        const disp = axis === 'vertical' ? (b.v - a.v) * 0.5 : (b.u - a.u) * 0.5;
        vis.push({ depth: a.depth, disp });
    }
    vis.sort((a, b) => a.depth - b.depth);
    const layer = Math.max(1, Math.floor(vis.length * 0.25));
    const median = (arr) => {
        const s = arr.slice().sort((a, b) => a - b);
        const m = s.length >> 1;
        return s.length % 2 ? s[m] : (s[m - 1] + s[m]) * 0.5;
    };
    const near = median(vis.slice(0, layer).map((v) => v.disp));
    const far = median(vis.slice(-layer).map((v) => v.disp));
    return { near, far, parallax: Math.abs(far - near), count: vis.length };
}

test('gyro C-03.1: default orbit mode moves camera around anchor, keeps projection stable and preserves manual base', () => {
    const samples = sampleBoxScene();
    const cam = makeOrbitCamera({ samples });
    gyroZero(cam, 0, 0, 0, 0.5);
    const base = cam.getState().basePose;
    const focusBase = focusPoint(base);
    const projBase = anchorProjection(cam);
    assert.ok(Math.abs(projBase.u) < 1e-9 && Math.abs(projBase.v) < 1e-9, 'anchor should start at screen center');

    cam.sensorOrientation(0, 10, 0);
    step(cam, 1.2, 1 / 60);
    let s = cam.getState();
    assert.equal(s.gyro.enabled, true);
    assert.equal(s.gyro.appliedMode, 'orbit');
    assert.ok(s.gyro.calibration.source === 'ply');
    assert.ok(s.gyro.calibration.horizontal.amplitudeDeg > 0 && s.gyro.calibration.horizontal.amplitudeDeg <= GYRO_CAMERA_LIMIT_DEG);
    assert.ok(s.gyro.out.yaw > 0.05, `orbit yaw response ${s.gyro.out.yaw}`);
    const moved = Math.hypot(
        s.currentPose.position.x - base.position.x,
        s.currentPose.position.y - base.position.y,
        s.currentPose.position.z - base.position.z
    );
    assert.ok(moved > 1e-4 && s.gyro.positionDelta > 1e-4, `camera position must change in orbit mode, moved=${moved}`);
    assert.ok(Math.abs(s.currentPose.angles.y - base.angles.y) > 1e-3);
    const p = anchorProjection(cam);
    assert.ok(Math.abs(p.u) < 1e-9 && Math.abs(p.v) < 1e-9, `anchor projection unstable: ${p.u},${p.v}`);
    const focusNow = focusPoint(s.currentPose);
    assert.ok(Math.hypot(focusNow.x - focusBase.x, focusNow.y - focusBase.y, focusNow.z - focusBase.z) < 1e-8);
    assert.deepEqual(s.basePose, base, 'gyro orbit must not alter the base pose');

    // manual adjustment becomes the new base/anchor that gyro orbits around
    cam.setTouchActive(true);
    cam.rotateByPixels(-30, 0);
    cam.panByPixels(18, -10, 600);
    cam.zoomByScale(1.15);
    cam.setTouchActive(false);
    step(cam, 0.6, 1 / 60);
    const adjusted = cam.getState().basePose;
    assert.notDeepEqual(adjusted, base);
    const solvedH = solveParallax(adjusted, { aspect: 0.5, horizontalFov: false }, samples, GYRO_TARGET_PARALLAX.horizontal, { axis: 'horizontal', maxSwingDeg: GYRO_CAMERA_LIMIT_DEG });
    cam.sensorOrientation(0, 10, 0);
    step(cam, 1.2, 1 / 60);
    s = cam.getState();
    assert.deepEqual(s.basePose, adjusted, 'manual base pose must be preserved in gyro orbit');
    assert.ok(Math.abs(s.gyro.calibration.horizontal.amplitudeDeg - solvedH.amplitudeDeg) < 1e-6, 'gyro calibration must follow new base pose');
    const anchorAfter = focusPoint(adjusted);
    const focusAfter = focusPoint(s.currentPose);
    assert.ok(Math.hypot(focusAfter.x - anchorAfter.x, focusAfter.y - anchorAfter.y, focusAfter.z - anchorAfter.z) < 1e-8);
    const p2 = anchorProjection(cam);
    assert.ok(Math.abs(p2.u) < 1e-9 && Math.abs(p2.v) < 1e-9, `adjusted anchor projection unstable: ${p2.u},${p2.v}`);

    // no sample fallback: default mode is still spatial orbit with fixed safe amplitudes
    const fallback = new VirtualCamera({ pose: basePose(), autoEnabled: false, gyroEnabled: true });
    assert.equal(fallback.gyroMotionMode, 'orbit', 'default gyro mode must be orbit');
    fallback.sensorOrientation(0, 0, 0);
    step(fallback, 0.5, 1 / 60);
    fallback.sensorOrientation(0, 10, 0);
    step(fallback, 1.2, 1 / 60);
    const fs = fallback.getState();
    assert.equal(fs.gyro.calibration.source, 'fallback');
    assert.ok(Math.abs(fs.gyro.calibration.horizontal.amplitudeDeg - GYRO_FALLBACK_AMPLITUDE_DEG.horizontal) < 1e-9);
    assert.ok(Math.abs(fs.gyro.calibration.vertical.amplitudeDeg - GYRO_FALLBACK_AMPLITUDE_DEG.vertical) < 1e-9);
    assert.ok(fs.gyro.positionDelta > 1e-5, 'fallback orbit must still move the camera');
    assert.ok(Math.abs(fs.gyro.out.yaw) > 0.05);
});

test('gyro C-03.1: orbit produces real near/far relative parallax for 1% horizontal and 0.6% vertical targets', () => {
    const samples = sampleBoxScene();
    const view = { aspect: 0.5, horizontalFov: false };
    const cam = makeOrbitCamera({ samples });
    gyroZero(cam, 0, 0, 0, 0.5);
    const s = cam.getState();
    const h = s.gyro.calibration.horizontal;
    const v = s.gyro.calibration.vertical;
    assert.equal(h.axis, 'horizontal');
    assert.equal(v.axis, 'vertical');
    assert.ok(Math.abs(h.targetParallax - 0.01) < 1e-12);
    assert.ok(Math.abs(v.targetParallax - 0.006) < 1e-12);
    assert.ok(h.amplitudeDeg > 0 && h.amplitudeDeg <= GYRO_CAMERA_LIMIT_DEG);
    assert.ok(v.amplitudeDeg > 0 && v.amplitudeDeg <= GYRO_CAMERA_LIMIT_DEG);
    assert.equal(h.clamped, false, 'box scene should reach 1% within 3°');
    assert.equal(v.clamped, false, 'box scene should reach 0.6% within 3°');
    assert.ok(Math.abs(h.achievedParallax - 0.01) < 1e-5, `horizontal achieved ${h.achievedParallax}`);
    assert.ok(Math.abs(v.achievedParallax - 0.006) < 1e-5, `vertical achieved ${v.achievedParallax}`);

    const base = s.basePose;
    const ih = independentParallax(base, view, samples, h.amplitudeDeg, 0, 'horizontal');
    const iv = independentParallax(base, view, samples, 0, v.amplitudeDeg, 'vertical');
    assert.ok(Math.abs(ih.parallax - h.achievedParallax) < 1e-5, `independent horizontal ${ih.parallax} vs ${h.achievedParallax}`);
    assert.ok(Math.abs(iv.parallax - v.achievedParallax) < 1e-5, `independent vertical ${iv.parallax} vs ${v.achievedParallax}`);
    assert.ok(ih.parallax > 0.009 && iv.parallax > 0.005, 'foreground/background must have real relative parallax');
    assert.ok(Math.abs(ih.far - ih.near) > 0.009, `horizontal near/far median diff too small: ${ih.near} / ${ih.far}`);
    assert.ok(Math.abs(iv.far - iv.near) > 0.005, `vertical near/far median diff too small: ${iv.near} / ${iv.far}`);
    // independent near/far layers must differ substantially, not both be zero
    assert.ok(Math.abs(ih.near) > 1e-4 || Math.abs(ih.far) > 1e-4);
    assert.ok(Math.abs(iv.near) > 1e-4 || Math.abs(iv.far) > 1e-4);

    // drive the controller to full horizontal then full vertical tilt and confirm the measured parallax
    cam.sensorOrientation(0, 25, 0); // gamma tilt saturated at 15°
    step(cam, 1.2, 1 / 60);
    let live = cam.getState();
    assert.ok(Math.abs(live.gyro.out.yaw - h.amplitudeDeg) < 0.02, `full tilt orbit yaw ${live.gyro.out.yaw} vs ${h.amplitudeDeg}`);
    let pp = anchorProjection(cam);
    assert.ok(Math.abs(pp.u) < 1e-9 && Math.abs(pp.v) < 1e-9);
    const liveOffset = orbitPoseAroundAnchor(live.basePose, live.gyro.out.yaw, live.gyro.out.pitch);
    const liveParallax = measureParallax(live.basePose, view, samples, live.gyro.out.yaw, live.gyro.out.pitch, 'horizontal');
    assert.ok(Math.abs(liveParallax.parallax - 0.01) < 2e-3, `live horizontal parallax ${liveParallax.parallax}`);
    assert.ok(liveOffset.position.x !== live.basePose.position.x || liveOffset.position.y !== live.basePose.position.y, 'pure horizontal orbit moves xz position');

    // back to upright zero, then apply vertical (beta) tilt to full scale
    gyroZero(cam, 0, 0, 0, 1.0);
    cam.sensorOrientation(20, 0, 0);
    step(cam, 1.2, 1 / 60);
    live = cam.getState();
    assert.ok(Math.abs(live.gyro.out.pitch - v.amplitudeDeg) < 0.02, `full vertical tilt orbit pitch ${live.gyro.out.pitch} vs ${v.amplitudeDeg}`);
    pp = anchorProjection(cam);
    assert.ok(Math.abs(pp.u) < 1e-9 && Math.abs(pp.v) < 1e-9);
    const liveV = measureParallax(live.basePose, view, samples, live.gyro.out.yaw, live.gyro.out.pitch, 'vertical');
    assert.ok(Math.abs(liveV.parallax - 0.006) < 2e-3, `live vertical parallax ${liveV.parallax}`);
});

test('gyro C-03.1: horizontal/vertical limits, safety clamp precedence and achieved parallax recording', () => {
    const samples = sampleBoxScene();
    const view = { aspect: 0.5, horizontalFov: false };
    const cam = makeOrbitCamera({ samples });
    gyroZero(cam, 0, 0, 0, 0.5);
    const h = cam.getState().gyro.calibration.horizontal;
    const v = cam.getState().gyro.calibration.vertical;

    cam.sensorOrientation(45, 45, 0); // both tilt components far beyond ±15°
    step(cam, 1.5, 1 / 60);
    let s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw - h.amplitudeDeg) < 0.03, `horizontal limit ${s.gyro.out.yaw} vs ${h.amplitudeDeg}`);
    assert.ok(Math.abs(s.gyro.out.pitch - v.amplitudeDeg) < 0.03, `vertical limit ${s.gyro.out.pitch} vs ${v.amplitudeDeg}`);
    assert.ok(Math.abs(s.gyro.out.yaw) <= GYRO_CAMERA_LIMIT_DEG + 1e-9);
    assert.ok(Math.abs(s.gyro.out.pitch) <= GYRO_CAMERA_LIMIT_DEG + 1e-9);
    let pp = anchorProjection(cam);
    assert.ok(Math.abs(pp.u) < 1e-9 && Math.abs(pp.v) < 1e-9);
    assert.deepEqual(s.basePose, cam.initialPose);

    // rotate reference mode: no position change and strict ±3°
    const rot = makeOrbitCamera({ samples, gyroMotionMode: 'rotate' });
    gyroZero(rot, 0, 0, 0, 0.5);
    rot.sensorOrientation(45, 45, 0);
    step(rot, 1.5, 1 / 60);
    s = rot.getState();
    assert.equal(s.gyro.appliedMode, 'rotate');
    assert.ok(Math.abs(s.gyro.out.yaw - GYRO_CAMERA_LIMIT_DEG) < 1e-6);
    assert.ok(Math.abs(s.gyro.out.pitch - GYRO_CAMERA_LIMIT_DEG) < 1e-6);
    assert.ok(Math.hypot(
        s.currentPose.position.x - s.basePose.position.x,
        s.currentPose.position.y - s.basePose.position.y,
        s.currentPose.position.z - s.basePose.position.z
    ) < 1e-12, 'rotate mode must not move camera position');
    assert.ok(Math.abs(s.currentPose.angles.y - (s.basePose.angles.y + GYRO_CAMERA_LIMIT_DEG)) < 1e-9);

    // far scene cannot reach target parallax within 3°: safety angle wins, achieved value is recorded
    const far = farSceneSamples();
    const pose = basePose();
    const solvedH = solveParallax(pose, view, far, GYRO_TARGET_PARALLAX.horizontal, { axis: 'horizontal', maxSwingDeg: GYRO_CAMERA_LIMIT_DEG });
    const solvedV = solveParallax(pose, view, far, GYRO_TARGET_PARALLAX.vertical, { axis: 'vertical', maxSwingDeg: GYRO_CAMERA_LIMIT_DEG });
    assert.equal(solvedH.clamped, true);
    assert.equal(solvedV.clamped, true);
    assert.ok(solvedH.amplitudeDeg === GYRO_CAMERA_LIMIT_DEG && solvedV.amplitudeDeg === GYRO_CAMERA_LIMIT_DEG);
    assert.ok(solvedH.achievedParallax < GYRO_TARGET_PARALLAX.horizontal);
    assert.ok(solvedV.achievedParallax < GYRO_TARGET_PARALLAX.vertical);
    assert.ok(solvedH.achievedParallax > 0 && solvedV.achievedParallax > 0);

    const farCam = makeOrbitCamera({ samples: far });
    gyroZero(farCam, 0, 0, 0, 0.5);
    s = farCam.getState();
    assert.equal(s.gyro.calibration.horizontal.clamped, true);
    assert.equal(s.gyro.calibration.vertical.clamped, true);
    assert.equal(s.gyro.calibration.horizontal.amplitudeDeg, GYRO_CAMERA_LIMIT_DEG);
    assert.equal(s.gyro.calibration.vertical.amplitudeDeg, GYRO_CAMERA_LIMIT_DEG);
    assert.ok(Math.abs(s.gyro.calibration.horizontal.achievedParallax - solvedH.achievedParallax) < 1e-9);
    assert.ok(Math.abs(s.gyro.calibration.vertical.achievedParallax - solvedV.achievedParallax) < 1e-9);
    farCam.sensorOrientation(40, 0, 0); // vertical pitch tilt saturated
    step(farCam, 1.5, 1 / 60);
    s = farCam.getState();
    assert.ok(Math.abs(s.gyro.out.pitch) <= GYRO_CAMERA_LIMIT_DEG + 1e-9);
    assert.ok(Math.abs(s.gyro.out.pitch - GYRO_CAMERA_LIMIT_DEG) < 1e-6);
    pp = anchorProjection(farCam);
    assert.ok(Math.abs(pp.u) < 1e-9 && Math.abs(pp.v) < 1e-9);
});

test('gyro C-03.1: sensor interruption fades out, keeps mode/touch, stationary samples stay active, recovery re-zeroes', () => {
    const samples = sampleBoxScene();
    const cam = makeOrbitCamera({ samples });
    gyroZero(cam, 0, 0, 0, 0.5);
    cam.sensorOrientation(0, 10, 0);
    step(cam, 1.2, 1 / 60);
    let s = cam.getState();
    assert.ok(s.gyro.out.yaw > 0.3 && s.gyro.positionDelta > 1e-4);
    assert.equal(s.gyro.enabled, true);

    // stationary phone: repeated identical samples keep the mode active indefinitely
    for (let i = 0; i < 180; i++) {
        cam.sensorOrientation(0, 10, 0);
        cam.update(1 / 60);
    }
    s = cam.getState();
    assert.equal(s.gyro.enabled, true);
    assert.equal(s.gyro.available, true);
    assert.ok(s.gyro.out.yaw > 0.3);

    // interruption: output fades to base, but gyro mode remains enabled and touch still works
    cam.setSensorAvailability(false, 'interrupted');
    assert.equal(cam.gyroEnabled, true, 'runtime interruption must not exit gyro mode');
    let maxStep = 0;
    let prevYaw = cam.currentPose.angles.y;
    step(cam, 0.4, 1 / 60, (c) => {
        maxStep = Math.max(maxStep, Math.abs(c.currentPose.angles.y - prevYaw));
        prevYaw = c.currentPose.angles.y;
    });
    s = cam.getState();
    assert.equal(s.gyro.available, false);
    assert.equal(s.gyro.reason, 'interrupted');
    assert.equal(s.gyro.enabled, true);
    assert.equal(s.autoEnabled, false);
    assert.ok(Math.abs(s.gyro.out.yaw) < 1e-9);
    assert.ok(maxStep < 0.15, `interruption fade jumped ${maxStep}`);
    assert.ok(Math.hypot(
        s.currentPose.position.x - s.basePose.position.x,
        s.currentPose.position.y - s.basePose.position.y,
        s.currentPose.position.z - s.basePose.position.z
    ) < 1e-9, 'after fade the camera returns to base');

    cam.setTouchActive(true);
    cam.rotateByPixels(-10, 0);
    cam.setTouchActive(false);
    const baseAfterTouch = cam.getState().basePose;
    assert.ok(Math.abs(baseAfterTouch.angles.y - 180 - 1.6) < 1e-9, 'touch must work during sensor outage');
    step(cam, 0.2, 1 / 60);

    // recovery: new attitude becomes zero; no stale pre-outage offset
    cam.setSensorAvailability(true, '');
    s = cam.getState();
    assert.equal(s.gyro.available, true);
    assert.equal(s.gyro.zeroPending, true);
    cam.sensorOrientation(5, 20, 0);
    step(cam, 0.6, 1 / 60);
    s = cam.getState();
    assert.equal(s.gyro.zeroPending, false);
    assert.ok(Math.abs(s.gyro.out.yaw) < 1e-6 && Math.abs(s.gyro.out.pitch) < 1e-6, 'recovery must re-zero at current attitude');
    assert.deepEqual(s.basePose, baseAfterTouch);

    let prev = cam.currentPose;
    maxStep = 0;
    cam.sensorOrientation(5, 30, 0);
    for (let i = 0; i < 72; i++) {
        cam.update(1 / 60);
        const stepAngle = Math.abs(cam.currentPose.angles.y - prev.angles.y);
        const stepPos = Math.hypot(
            cam.currentPose.position.x - prev.position.x,
            cam.currentPose.position.y - prev.position.y,
            cam.currentPose.position.z - prev.position.z
        );
        maxStep = Math.max(maxStep, stepAngle, stepPos * 100);
        prev = cam.currentPose;
    }
    s = cam.getState();
    assert.ok(s.gyro.out.yaw > 0.3, 'gyro resumes after events recover');
    assert.ok(s.gyro.positionDelta > 1e-4);
    assert.ok(maxStep < 0.3, `recovery jumped ${maxStep}`);
    assert.deepEqual(s.basePose, baseAfterTouch, 'manual base must survive outage/recovery');
    const pp = anchorProjection(cam);
    assert.ok(Math.abs(pp.u) < 1e-9 && Math.abs(pp.v) < 1e-9);
});

test('gyro C-03.1: beta ±180 boundary crossing stays continuous (portrait and rotated screen)', () => {
    const samples = sampleBoxScene();
    const small = makeOrbitCamera({ samples });
    gyroZero(small, 179, 0, 0, 0.5);
    const vSmall = small.getState().gyro.calibration.vertical.amplitudeDeg;
    small.sensorOrientation(-179, 0, 0); // physical +2° crossing, reported as -179
    let prevS = small.currentPose;
    let maxSmallStep = 0;
    for (let i = 0; i < 60; i++) {
        small.update(1 / 60);
        maxSmallStep = Math.max(maxSmallStep, Math.abs(small.currentPose.angles.x - prevS.angles.x));
        prevS = small.currentPose;
    }
    let ss = small.getState();
    assert.ok(Math.abs(ss.gyro.raw.pitchTilt - 181) < 1e-6, `raw pitchTilt ${ss.gyro.raw.pitchTilt} should unwrap to 181`);
    assert.ok(ss.gyro.out.pitch > 0, 'a +2° physical crossing must produce a positive pitch response');
    assert.ok(ss.gyro.out.pitch < 0.35 * vSmall, `small boundary crossing must not jump toward limit: ${ss.gyro.out.pitch} vs ${vSmall}`);
    assert.ok(Math.abs(ss.gyro.out.pitch - (2 - GYRO_DEADZONE_DEG) * GYRO_CAMERA_LIMIT_DEG * (vSmall / GYRO_CAMERA_LIMIT_DEG) / (GYRO_TILT_LIMIT_DEG - GYRO_DEADZONE_DEG)) < 0.02);
    assert.ok(maxSmallStep < 0.08, `small boundary crossing jumped ${maxSmallStep}°`);

    const cam = makeOrbitCamera({ samples });
    gyroZero(cam, 170, 0, 0, 0.5);
    const base = cam.getState().basePose;
    const vAmp = cam.getState().gyro.calibration.vertical.amplitudeDeg;
    let prev = cam.currentPose;
    let maxAngleStep = 0;
    let maxPosStep = 0;
    cam.sensorOrientation(-170, 0, 0); // continuous +20° across the ±180 boundary
    for (let i = 0; i < 60; i++) {
        cam.update(1 / 60);
        maxAngleStep = Math.max(maxAngleStep, Math.abs(cam.currentPose.angles.x - prev.angles.x));
        maxPosStep = Math.max(maxPosStep, Math.hypot(
            cam.currentPose.position.x - prev.position.x,
            cam.currentPose.position.y - prev.position.y,
            cam.currentPose.position.z - prev.position.z
        ));
        prev = cam.currentPose;
    }
    let s = cam.getState();
    assert.ok(Math.abs(s.gyro.raw.pitchTilt - 190) < 1e-6, `raw pitchTilt ${s.gyro.raw.pitchTilt} should be unwrapped to 190`);
    assert.ok(Math.abs(s.gyro.out.pitch - vAmp) < 0.03, `boundary tilt should follow +20° not flip sign: ${s.gyro.out.pitch} vs ${vAmp}`);
    // a 20° raw step is filtered over several frames: no single frame may consume a large share of the limit
    assert.ok(maxAngleStep < 0.5 && maxAngleStep < 0.35 * vAmp, `boundary crossing jumped ${maxAngleStep}° in one frame`);
    assert.ok(maxPosStep < 0.01, `boundary crossing position jumped ${maxPosStep}`);
    assert.deepEqual(s.basePose, base);
    let pp = anchorProjection(cam);
    assert.ok(Math.abs(pp.u) < 1e-9 && Math.abs(pp.v) < 1e-9);

    // landscape (screen angle 90°): unwrap must happen before tilt-frame rotation
    const rot = makeOrbitCamera({ samples });
    gyroZero(rot, 170, 0, 90, 0.5);
    const hAmp = rot.getState().gyro.calibration.horizontal.amplitudeDeg;
    rot.sensorOrientation(170, 0, 90);
    step(rot, 0.4, 1 / 60);
    let prevR = rot.currentPose;
    let maxStepR = 0;
    rot.sensorOrientation(-170, 0, 90);
    for (let i = 0; i < 90; i++) {
        rot.update(1 / 60);
        maxStepR = Math.max(maxStepR,
            Math.abs(rot.currentPose.angles.y - prevR.angles.y),
            Math.abs(rot.currentPose.angles.x - prevR.angles.x));
        prevR = rot.currentPose;
    }
    s = rot.getState();
    assert.equal(s.gyro.raw.screenAngle, 90);
    assert.ok(Math.abs(s.gyro.raw.yawTilt + 190) < 1e-6, `landscape raw yawTilt ${s.gyro.raw.yawTilt} should be -190`);
    assert.ok(Math.abs(s.gyro.raw.pitchTilt) < 1e-6);
    assert.ok(Math.abs(s.gyro.out.yaw + hAmp) < 0.03, `landscape boundary yaw should follow -20° not flip sign: ${s.gyro.out.yaw} vs ${hAmp}`);
    assert.ok(Math.abs(s.gyro.out.pitch) < 1e-6);
    assert.ok(maxStepR < 0.5 && maxStepR < 0.35 * hAmp, `landscape boundary crossing jumped ${maxStepR}`);
    pp = anchorProjection(rot);
    assert.ok(Math.abs(pp.u) < 1e-9 && Math.abs(pp.v) < 1e-9);
});

test('gyro C-03.1: orbit <-> rotate mode switching is continuous and keeps base pose/anchor', () => {
    const samples = sampleBoxScene();
    const cam = makeOrbitCamera({ samples });
    gyroZero(cam, 0, 0, 0, 0.5);
    cam.sensorOrientation(0, 10, 0);
    step(cam, 1.2, 1 / 60);
    let s = cam.getState();
    assert.ok(s.gyro.out.yaw > 0.3);
    const base = s.basePose;
    const expectedRotateYaw = (10 - GYRO_DEADZONE_DEG) * GYRO_CAMERA_LIMIT_DEG / (GYRO_TILT_LIMIT_DEG - GYRO_DEADZONE_DEG);

    cam.setGyroMotionMode('rotate');
    assert.equal(cam.gyroMotionMode, 'orbit');
    assert.equal(cam.gyroPendingMode, 'rotate');
    let prev = JSON.parse(JSON.stringify(cam.currentPose));
    let maxAngleStep = 0;
    let maxPosStep = 0;
    for (let i = 0; i < 90; i++) {
        cam.update(1 / 60);
        maxAngleStep = Math.max(maxAngleStep,
            Math.abs(cam.currentPose.angles.y - prev.angles.y),
            Math.abs(cam.currentPose.angles.x - prev.angles.x));
        maxPosStep = Math.max(maxPosStep, Math.hypot(
            cam.currentPose.position.x - prev.position.x,
            cam.currentPose.position.y - prev.position.y,
            cam.currentPose.position.z - prev.position.z
        ));
        prev = JSON.parse(JSON.stringify(cam.currentPose));
    }
    s = cam.getState();
    assert.equal(s.gyro.motionMode, 'rotate');
    assert.equal(s.gyro.pendingMode, null);
    assert.equal(s.gyro.appliedMode, 'rotate');
    assert.equal(s.gyro.positionDelta, 0);
    assert.ok(Math.abs(s.gyro.out.yaw - expectedRotateYaw) < 0.03, `rotate yaw ${s.gyro.out.yaw} vs ${expectedRotateYaw}`);
    assert.ok(Math.hypot(
        s.currentPose.position.x - base.position.x,
        s.currentPose.position.y - base.position.y,
        s.currentPose.position.z - base.position.z
    ) < 1e-12, 'rotate mode position must equal base');
    assert.ok(maxAngleStep < 0.3, `orbit→rotate angle jumped ${maxAngleStep}`);
    assert.ok(maxPosStep < 0.01, `orbit→rotate position jumped ${maxPosStep}`);
    assert.deepEqual(s.basePose, base);

    cam.setGyroMotionMode('orbit');
    assert.equal(cam.gyroPendingMode, 'orbit');
    prev = JSON.parse(JSON.stringify(cam.currentPose));
    maxAngleStep = 0;
    maxPosStep = 0;
    for (let i = 0; i < 90; i++) {
        cam.update(1 / 60);
        maxAngleStep = Math.max(maxAngleStep,
            Math.abs(cam.currentPose.angles.y - prev.angles.y),
            Math.abs(cam.currentPose.angles.x - prev.angles.x));
        maxPosStep = Math.max(maxPosStep, Math.hypot(
            cam.currentPose.position.x - prev.position.x,
            cam.currentPose.position.y - prev.position.y,
            cam.currentPose.position.z - prev.position.z
        ));
        prev = JSON.parse(JSON.stringify(cam.currentPose));
    }
    s = cam.getState();
    assert.equal(s.gyro.motionMode, 'orbit');
    assert.equal(s.gyro.appliedMode, 'orbit');
    assert.ok(s.gyro.positionDelta > 1e-4, 'orbit should move camera again');
    assert.ok(Math.hypot(
        s.currentPose.position.x - base.position.x,
        s.currentPose.position.y - base.position.y,
        s.currentPose.position.z - base.position.z
    ) > 1e-4);
    assert.ok(maxAngleStep < 0.3, `rotate→orbit angle jumped ${maxAngleStep}`);
    assert.ok(maxPosStep < 0.01, `rotate→orbit position jumped ${maxPosStep}`);
    assert.deepEqual(s.basePose, base);
    const pp = anchorProjection(cam);
    assert.ok(Math.abs(pp.u) < 1e-9 && Math.abs(pp.v) < 1e-9);
});

test('gyro C-03.1: 60 s orbit run has no cumulative drift and returns exactly to base at zero tilt', () => {
    const samples = sampleBoxScene();
    const cam = makeOrbitCamera({ samples });
    gyroZero(cam, 0, 0, 0, 0.5);
    const base = cam.getState().basePose;
    let maxAnchorErr = 0;
    for (let i = 0; i < 3600; i++) {
        const t = i / 60;
        const gamma = 12 * Math.sin(2 * Math.PI * t / 8);
        const beta = 6 * Math.sin(2 * Math.PI * t / 5 + 0.7);
        cam.sensorOrientation(beta, gamma, 0);
        cam.update(1 / 60);
        const pp = anchorProjection(cam);
        if (!pp) throw new Error('anchor lost');
        maxAnchorErr = Math.max(maxAnchorErr, Math.hypot(pp.u, pp.v));
    }
    let s = cam.getState();
    assert.deepEqual(s.basePose, base, 'base pose drifted during long gyro run');
    assert.ok(s.gyro.enabled && s.gyro.available);
    assert.equal(s.drift.basePosition, 0);
    assert.equal(s.drift.baseAngles, 0);
    assert.equal(s.drift.anchorPosition, 0);
    assert.ok(maxAnchorErr < 1e-9, `anchor projection drifted ${maxAnchorErr}`);

    cam.sensorOrientation(0, 0, 0);
    step(cam, 2.0, 1 / 60);
    s = cam.getState();
    assert.ok(Math.abs(s.gyro.out.yaw) < 1e-9 && Math.abs(s.gyro.out.pitch) < 1e-9, 'zero tilt should settle to zero output');
    assert.ok(Math.hypot(
        s.currentPose.position.x - base.position.x,
        s.currentPose.position.y - base.position.y,
        s.currentPose.position.z - base.position.z
    ) < 1e-9);
    assert.ok(Math.abs(s.currentPose.angles.y - base.angles.y) < 1e-9);
    assert.ok(Math.abs(s.currentPose.angles.x - base.angles.x) < 1e-9);
});

test('gyro C-03.1: 30 / 60 / 120 Hz produce consistent orbit position and angle', () => {
    const samples = sampleBoxScene();
    const states = {};
    for (const hz of [30, 60, 120]) {
        const cam = makeOrbitCamera({ samples });
        gyroZero(cam, 0, 0, 0, 0.5);
        cam.sensorOrientation(0, 10, 0);
        step(cam, 1.5, 1 / hz);
        states[hz] = cam.getState();
    }
    for (const hz of [30, 120]) {
        const a = states[hz];
        const b = states[60];
        const dyaw = Math.abs(a.currentPose.angles.y - b.currentPose.angles.y);
        const dpitch = Math.abs(a.currentPose.angles.x - b.currentPose.angles.x);
        const dpos = Math.hypot(
            a.currentPose.position.x - b.currentPose.position.x,
            a.currentPose.position.y - b.currentPose.position.y,
            a.currentPose.position.z - b.currentPose.position.z
        );
        assert.ok(dyaw < 5e-3, `${hz}Hz orbit yaw diff ${dyaw}`);
        assert.ok(dpitch < 5e-3, `${hz}Hz orbit pitch diff ${dpitch}`);
        assert.ok(dpos < 1e-4, `${hz}Hz orbit position diff ${dpos}`);
        assert.ok(Math.abs(a.gyro.out.yaw - b.gyro.out.yaw) < 5e-3, `${hz}Hz gyro yaw diff`);
    }
});
