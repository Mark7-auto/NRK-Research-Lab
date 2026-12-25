export const DEG = Math.PI / 180;

export const MAX_PITCH = 85;
export const MIN_DIST = 0.05;
export const MAX_DIST = 5000;
export const ROT_DEG_PER_PX = 0.16;

export const ROUTES = { orbit: '环绕', push: '推进', low: '低飞', rise: '升起', slide: '横移' };
const FLIGHT_RANGE = { light: .23, natural: .40, strong: .58 };

// Conservative depth scale from visible splats. Avoid using the fixed orbit radius.
export function flightDepth(samples, pose, view) {
    const depths = [];
    if (!samples) return 0;
    for (let i = 0; i + 2 < samples.length; i += 3) {
        const p = projectPoint(pose, view, samples[i], samples[i+1], samples[i+2]);
        if (p && Math.abs(p.u) <= 1 && Math.abs(p.v) <= 1 && Number.isFinite(p.depth)) depths.push(p.depth);
    }
    if (depths.length < 32) return 0;
    depths.sort((a,b) => a-b);
    return Math.min(depths[Math.floor(depths.length * .05)], 1.3 * depths[Math.floor(depths.length * .01)]);
}

// Sparse geometry fallback for mobile. These limits do not measure WebGL opacity.
export function sceneLimits(samples, pose, view) {
    const bins = Array.from({length: 12*12}, () => []);
    let count = 0;
    for (let i=0; samples && i+2<samples.length; i+=3) {
        const p = projectPoint(pose, view, samples[i], samples[i+1], samples[i+2]);
        if (!p || !(Math.abs(p.u)<1 && Math.abs(p.v)<1 && Number.isFinite(p.depth))) continue;
        bins[Math.floor((p.v+1)*6)*12 + Math.floor((p.u+1)*6)].push(p.depth);
        count++;
    }
    function risk(lo, hi) {
        let score=0;
        for (let y=0;y<12;y++) for(let x=lo;x<hi;x++) {
            const a=bins[y*12+x];
            if(a.length<4) { score++; continue; }
            a.sort((a,b)=>a-b);
            const spread=Math.log(a[Math.floor(.85*a.length)]/a[Math.floor(.15*a.length)]);
            score+=clamp((spread-.08)/.45,0,1);
        }
        return score/(12*(hi-lo));
    }
    const span = v => .09-.06*v;
    return {count, push:.50-.32*risk(0,12), left:span(risk(0,3)), right:span(risk(9,12))};
}


export const AUTO_PERIOD_SEC = 6;
export const AUTO_PRESETS = ['light', 'natural', 'strong'];
export const AUTO_PRESET_LABELS = { light: '轻微', natural: '自然', strong: '增强' };
export const AUTO_TARGET_PARALLAX = { light: 0.005, natural: 0.01, strong: 0.015 };
export const AUTO_FALLBACK_AMPLITUDE_DEG = { light: 0.3, natural: 0.6, strong: 0.9 };
export const AUTO_MAX_SWING_DEG = 6;
export const AUTO_PAUSE_RAMP_SEC = 0.12;
export const AUTO_RESUME_DELAY_SEC = 1.5;
export const AUTO_RESUME_RAMP_SEC = 0.9;
export const AUTO_AMPLITUDE_BLEND_SEC = 0.35;

export const GYRO_TILT_LIMIT_DEG = 15;
export const GYRO_CAMERA_LIMIT_DEG = 3;
export const GYRO_DEADZONE_DEG = 0.25;
export const GYRO_TARGET_PARALLAX = { horizontal: 0.01, vertical: 0.006 };
export const GYRO_FALLBACK_AMPLITUDE_DEG = { horizontal: 0.6, vertical: 0.36 };
export const GYRO_MOTION_MODES = ['orbit', 'rotate'];
export const GYRO_MOTION_LABELS = { orbit: '空间环绕', rotate: '原地旋转' };
export const GYRO_FILTER_TAU_SEC = 0.08;
export const GYRO_PAUSE_RAMP_SEC = 0.12;
export const GYRO_RESUME_RAMP_SEC = 0.25;
export const GYRO_FADE_SEC = 0.15;

export const RECENTER_DURATION_SEC = 0.6;
export const MAX_STEP_SEC = 0.1;

const TAU = Math.PI * 2;
const AUTO_PHASE_RATE = TAU / AUTO_PERIOD_SEC;

export function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}

export function smoothstep01(t) {
    if (t <= 0) return 0;
    if (t >= 1) return 1;
    return t * t * (3 - 2 * t);
}

export function wrapAngleDeg(deg) {
    let value = ((deg + 180) % 360 + 360) % 360 - 180;
    if (value === -180) value = 180;
    return value;
}

export function normalizeScreenAngle(angle) {
    if (!Number.isFinite(angle)) return 0;
    let value = Math.round(angle / 90) * 90;
    value = ((value % 360) + 360) % 360;
    return value;
}

export function forwardVec(angles) {
    const pitch = angles.x * DEG;
    const yaw = angles.y * DEG;
    const cp = Math.cos(pitch);
    return [-Math.sin(yaw) * cp, Math.sin(pitch), -Math.cos(yaw) * cp];
}

export function rightVec(angles) {
    const yaw = angles.y * DEG;
    return [Math.cos(yaw), 0, -Math.sin(yaw)];
}

export function upVec(forward, right) {
    return [
        right[1] * forward[2] - right[2] * forward[1],
        right[2] * forward[0] - right[0] * forward[2],
        right[0] * forward[1] - right[1] * forward[0]
    ];
}

export function clonePose(pose) {
    return {
        position: { x: pose.position.x, y: pose.position.y, z: pose.position.z },
        angles: { x: pose.angles.x, y: pose.angles.y, z: pose.angles.z },
        distance: pose.distance,
        fov: pose.fov
    };
}

export function poseFromCamera(camera) {
    return clonePose({
        position: camera.position,
        angles: camera.angles,
        distance: camera.distance,
        fov: camera.fov
    });
}

export function writePoseToCamera(pose, camera) {
    camera.position.x = pose.position.x;
    camera.position.y = pose.position.y;
    camera.position.z = pose.position.z;
    camera.angles.x = pose.angles.x;
    camera.angles.y = pose.angles.y;
    camera.angles.z = pose.angles.z;
    camera.distance = pose.distance;
    camera.fov = pose.fov;
}

export function focusPoint(pose) {
    const f = forwardVec(pose.angles);
    const d = pose.distance;
    return {
        x: pose.position.x + f[0] * d,
        y: pose.position.y + f[1] * d,
        z: pose.position.z + f[2] * d
    };
}

export function orbitPoseAroundAnchor(basePose, yawDeg = 0, pitchDeg = 0) {
    const pose = clonePose(basePose);
    if (!yawDeg && !pitchDeg) return pose;
    const anchor = focusPoint(basePose);
    const pitch = clamp(basePose.angles.x + (pitchDeg || 0), -MAX_PITCH, MAX_PITCH);
    const yaw = basePose.angles.y + (yawDeg || 0);
    const forward = forwardVec({ x: pitch, y: yaw, z: 0 });
    const distance = basePose.distance;
    pose.position.x = anchor.x - forward[0] * distance;
    pose.position.y = anchor.y - forward[1] * distance;
    pose.position.z = anchor.z - forward[2] * distance;
    pose.angles.x = pitch;
    pose.angles.y = yaw;
    return pose;
}

export function viewTans(view) {
    const aspect = Math.max(1e-3, Number(view && view.aspect) || 1);
    const half = Math.tan((Number(view && view.fov) || 50) * DEG * 0.5);
    if (view && view.horizontalFov) {
        return { tanH: half, tanV: half / aspect };
    }
    return { tanH: half * aspect, tanV: half };
}

export function projectPoint(pose, view, x, y, z) {
    const f = forwardVec(pose.angles);
    const r = rightVec(pose.angles);
    const u = upVec(f, r);
    const dx = x - pose.position.x;
    const dy = y - pose.position.y;
    const dz = z - pose.position.z;
    const depth = dx * f[0] + dy * f[1] + dz * f[2];
    if (!(depth > 1e-4)) return null;
    const tan = viewTans({ aspect: view && view.aspect, fov: pose.fov, horizontalFov: view && view.horizontalFov });
    const xc = dx * r[0] + dy * r[1] + dz * r[2];
    const yc = dx * u[0] + dy * u[1] + dz * u[2];
    return {
        u: xc / (depth * tan.tanH),
        v: yc / (depth * tan.tanV),
        depth
    };
}

function medianOf(values) {
    if (!values.length) return 0;
    values.sort((a, b) => a - b);
    const mid = values.length >> 1;
    return values.length % 2 ? values[mid] : (values[mid - 1] + values[mid]) * 0.5;
}

function prepareVisible(basePose, view, samples) {
    if (!samples || samples.length < 6) return null;
    const count = Math.floor(samples.length / 3);
    const aspect = Number(view && view.aspect) || 1;
    const horizontalFov = !!(view && view.horizontalFov);
    const fwd = forwardVec(basePose.angles);
    const right = rightVec(basePose.angles);
    const up = upVec(fwd, right);
    const tan = viewTans({ aspect, fov: basePose.fov, horizontalFov });
    const px = basePose.position.x;
    const py = basePose.position.y;
    const pz = basePose.position.z;

    const visible = [];
    for (let i = 0; i < count; i++) {
        const o = i * 3;
        const x = samples[o];
        const y = samples[o + 1];
        const z = samples[o + 2];
        if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) continue;
        const dx = x - px;
        const dy = y - py;
        const dz = z - pz;
        const depth = dx * fwd[0] + dy * fwd[1] + dz * fwd[2];
        if (!(depth > 1e-4)) continue;
        const u = (dx * right[0] + dy * right[1] + dz * right[2]) / (depth * tan.tanH);
        const v = (dx * up[0] + dy * up[1] + dz * up[2]) / (depth * tan.tanV);
        if (u < -1 || u > 1 || v < -1 || v > 1) continue;
        visible.push({ x, y, z, depth, u, v });
    }
    if (visible.length < 4) return null;
    visible.sort((a, b) => a.depth - b.depth);
    return {
        visible,
        layerSize: Math.max(1, Math.floor(visible.length * 0.25)),
        count,
        tanH: tan.tanH,
        aspect,
        horizontalFov
    };
}

function measurePrepared(basePose, view, prepared, yawDeg, detailed, pitchDeg = 0, axis = 'horizontal') {
    const { visible, layerSize } = prepared;
    const tan = viewTans({ aspect: prepared.aspect, fov: basePose.fov, horizontalFov: prepared.horizontalFov });
    const peak = orbitPoseAroundAnchor(basePose, yawDeg, pitchDeg);
    const f = forwardVec(peak.angles);
    const r = rightVec(peak.angles);
    const u = upVec(f, r);
    const px = peak.position.x;
    const py = peak.position.y;
    const pz = peak.position.z;
    const nearDisp = [];
    const farDisp = [];
    const allAbs = detailed ? [] : null;
    for (let i = 0; i < visible.length; i++) {
        const p = visible[i];
        const dx = p.x - px;
        const dy = p.y - py;
        const dz = p.z - pz;
        const depth = dx * f[0] + dy * f[1] + dz * f[2];
        if (!(depth > 1e-4)) continue;
        const xc = dx * r[0] + dy * r[1] + dz * r[2];
        const yc = dx * u[0] + dy * u[1] + dz * u[2];
        const disp = axis === 'vertical'
            ? (yc / (depth * tan.tanV) - p.v) * 0.5
            : (xc / (depth * tan.tanH) - p.u) * 0.5;
        if (allAbs) allAbs.push(Math.abs(disp));
        if (i < layerSize) nearDisp.push(disp);
        else if (i >= visible.length - layerSize) farDisp.push(disp);
    }
    if (!nearDisp.length || !farDisp.length) return null;
    const nearMedian = medianOf(nearDisp);
    const farMedian = medianOf(farDisp);
    const result = {
        axis,
        thetaDeg: yawDeg,
        pitchDeg,
        parallax: Math.abs(farMedian - nearMedian),
        nearMedian,
        farMedian,
        visibleCount: visible.length,
        sampleCount: prepared.count,
        nearCount: nearDisp.length,
        farCount: farDisp.length
    };
    if (detailed) {
        result.medianAbs = medianOf(allAbs.slice());
        const sortedAbs = allAbs.slice().sort((a, b) => a - b);
        result.p95Abs = sortedAbs[Math.min(sortedAbs.length - 1, Math.floor(sortedAbs.length * 0.95))];
        let sumSq = 0;
        for (let i = 0; i < allAbs.length; i++) sumSq += allAbs[i] * allAbs[i];
        result.rmsAbs = Math.sqrt(sumSq / allAbs.length);
        result.nearDepthMedian = visible[layerSize >> 1].depth;
        result.farDepthMedian = visible[visible.length - 1 - (layerSize >> 1)].depth;
    }
    return result;
}

// Measures near/far-layer differential screen parallax as a fraction of viewport width (horizontal)
// or viewport height (vertical).
export function measureParallax(basePose, view, samples, yawDeg, pitchDeg = 0, axis = 'horizontal') {
    const prepared = prepareVisible(basePose, view, samples);
    if (!prepared) return null;
    return measurePrepared(basePose, view, prepared, yawDeg, true, pitchDeg, axis);
}

export function solveParallax(basePose, view, samples, targetParallax, options = {}) {
    const axis = options.axis === 'vertical' ? 'vertical' : 'horizontal';
    const maxSwingDeg = options.maxSwingDeg === undefined ? AUTO_MAX_SWING_DEG : options.maxSwingDeg;
    const iterations = options.iterations === undefined ? 20 : options.iterations;
    const prepared = prepareVisible(basePose, view, samples);
    if (!prepared) return null;
    const measureAt = (deg, detailed) => measurePrepared(
        basePose, view, prepared,
        axis === 'vertical' ? 0 : deg,
        detailed,
        axis === 'vertical' ? deg : 0,
        axis
    );
    const atMax = measureAt(maxSwingDeg, false);
    if (!atMax) return null;
    const metric = axis === 'vertical' ? 'near-far-quarter-median/height' : 'near-far-quarter-median/width';
    const makeResult = (amplitudeDeg, peak, clamped) => ({
        axis,
        amplitudeDeg,
        yawDeg: axis === 'horizontal' ? amplitudeDeg : 0,
        pitchDeg: axis === 'vertical' ? amplitudeDeg : 0,
        targetParallax,
        achievedParallax: peak ? peak.parallax : null,
        clamped,
        visibleCount: peak ? peak.visibleCount : prepared.visible.length,
        sampleCount: prepared.count,
        metric,
        peakMeasure: peak
    });
    if (atMax.parallax <= targetParallax) {
        return makeResult(maxSwingDeg, measureAt(maxSwingDeg, true), true);
    }
    let lo = 0;
    let hi = maxSwingDeg;
    for (let i = 0; i < iterations; i++) {
        const mid = (lo + hi) * 0.5;
        const measured = measureAt(mid, false);
        if (!measured) {
            hi = mid;
            continue;
        }
        if (measured.parallax < targetParallax) lo = mid;
        else hi = mid;
    }
    const amplitudeDeg = (lo + hi) * 0.5;
    const peak = measureAt(amplitudeDeg, true);
    return makeResult(amplitudeDeg, peak, false);
}

export function solveAutoAmplitude(basePose, view, samples, targetParallax, options = {}) {
    return solveParallax(basePose, view, samples, targetParallax, options);
}

function lerp(a, b, t) {
    return a + (b - a) * t;
}

// Safety for very distant subjects and narrow lenses. Do not change the user's
// initial distance, touch scale, or the current manual camera when samples arrive.
export function passiveReference(c, base = c.basePose) {
    const initial = c.initialPose.distance;
    if (!c.limits?.hasWideSupport || !(initial > 0 && c.nearDepth > 5 * initial && Number.isFinite(c.nearDepth))) return base;
    const weight = smoothstep01(Math.min(1, (c.nearDepth / initial - 5) / 3));
    const offset = (c.nearDepth - initial) * weight;
    return { ...base, distance: Math.min(MAX_DIST, base.distance + offset) };
}
function passiveOrbit(c, yaw, pitch = 0) {
    const pose = orbitPoseAroundAnchor(passiveReference(c), yaw, pitch);
    pose.distance = c.basePose.distance;
    return pose;
}
// Relative near/far parallax alone can treat a common 50% image shift as safe.
// Enforce an absolute screen-space budget for both directions, not just the positive peak.
export function boundedSwing(c, target, axis, maxSwingDeg) {
    const base = passiveReference(c);
    const solved = solveParallax(base, c.view, c.samples, target, { axis, maxSwingDeg });
    if (!solved) return null;
    const vertical = axis === 'vertical';
    // Sensor browsing is manually directed and uses the same outer limit as rotate mode.
    const budget = maxSwingDeg === GYRO_CAMERA_LIMIT_DEG ? .14 : Math.min(.10, .035 + target * 4);
    const ready = prepareVisible(base, c.view, c.samples);
    const measure = a => measurePrepared(base, c.view, ready, vertical ? 0 : a, true, vertical ? a : 0, axis);
    let deg = solved.amplitudeDeg, peak = solved.peakMeasure;
    for (let i = 0; i < 4; i++) {
        const reverse = measure(-deg);
        const screen = Math.max(peak?.p95Abs ?? Infinity, reverse?.p95Abs ?? Infinity);
        if (screen <= budget) {
            return { ...solved, clamped: solved.clamped || deg !== solved.amplitudeDeg,
                amplitudeDeg: deg, yawDeg: vertical ? 0 : deg, pitchDeg: vertical ? deg : 0,
                achievedParallax: peak.parallax, peakMeasure: peak, screenP95: screen, budget };
        }
        deg = Number.isFinite(screen) ? deg * .97 * budget / screen : deg * .25;
        peak = measure(deg);
    }
    return { ...solved, clamped: true, amplitudeDeg: 0, yawDeg: 0, pitchDeg: 0,
        achievedParallax: 0, peakMeasure: measure(0), screenP95: 0, budget };
}
// Pure horizontal translation stays horizontal. Respect empty margins at the
// outer image edge. A cropped portrait viewport can spend the measured overscan.
export function slideLimits(points, pose, view, limits) {
    const tv = viewTans({ ...view, fov: pose.fov });
    const both = [[], []];
    // Replacing the focus of a distant shot requires support across the image.
    // A few isolated center samples give no information about edge visibility.
    const supported = new Uint8Array(144);
    let tiles = 0;
    for (let i=0; points && i+2<points.length; i+=3) {
        const p = projectPoint(pose, view, points[i], points[i+1], points[i+2]);
        if (!p || !Number.isFinite(p.u) || !(Math.abs(p.v) < 1)) continue;
        both[p.u<0 ? 0 : 1].push(Math.abs(p.u));
        if (Math.abs(p.u)<1) {
            const j=Math.floor((p.v+1)*6)*12+Math.floor((p.u+1)*6);
            if (!supported[j]) {supported[j]=1;tiles++;}
        }
    }
    function padding(list) {
        if (list.length < 32) return 0;
        list.sort((a,b)=>a-b);
        return .5 * Math.max(0, list[Math.floor(.975*list.length)] - 1);
    }
    const margin = Math.min(padding(both[0]),padding(both[1]));
    const bound = 2 * tv.tanH * Math.min(.36,.10 + margin);
    return { ...limits, hasWideSupport: tiles>=72, left: Math.min(limits.left,bound), right: Math.min(limits.right,bound) };
}
function lensAngle(c, axis, fraction) {
    const t = viewTans(c.view);
    return Math.atan(2 * fraction * (axis === 'vertical' ? t.tanV : t.tanH)) / DEG;
}

export class VirtualCamera {
    constructor(options = {}) {
        if (!options.pose) throw new Error('VirtualCamera requires an initial pose');
        this.initialPose = clonePose(options.pose);
        this.basePose = clonePose(options.pose);
        this.currentPose = clonePose(options.pose);

        this.aspect = Math.max(1e-3, Number(options.aspect) || 1);
        this.horizontalFov = options.horizontalFov === undefined ? this.aspect > 1 : !!options.horizontalFov;
        this.samples = options.samples || null;
        this.route = 'orbit';
        this.nearDepth = flightDepth(this.samples, this.initialPose, this.view);
        this.limits = slideLimits(this.samples, this.initialPose, this.view, sceneLimits(this.samples, this.initialPose, this.view));
        this.progress = 0;
        this.travelSign = 1;
        this.steering = 0;
        this.transition = null;
        this.preset = AUTO_PRESETS.includes(options.preset) ? options.preset : 'natural';

        this.autoEnabled = options.autoEnabled !== false;
        this.gyroEnabled = options.gyroEnabled === true && options.autoEnabled !== true;
        if (this.gyroEnabled) this.autoEnabled = false;

        this.touchActive = false;
        this.wheelActive = false;
        this.joystickActive = false;
        this.joyX = 0;
        this.joyY = 0;
        this.interacting = false;
        this.background = false;

        this.autoClock = 0;
        this.autoIntensity = 0;
        this.autoIdleTimer = this.autoEnabled ? AUTO_RESUME_DELAY_SEC : 0;
        this.autoAmpApplied = null;
        this.autoAmpBlend = null;
        this.autoThetaDeg = 0;

        this.calibration = null;
        this.calibrationDirty = true;

        this.recenterState = { active: false, elapsed: 0, from: null };

        this.sensorAvailable = options.sensorAvailable !== false;
        this.sensorReason = '';
        this.screenAngle = 0;
        this.hasSensorData = false;
        this.rawSample = null;
        this.rawFresh = false;
        this.lastSensorInput = null;
        this.filteredSample = null;
        this.gyroRef = null;
        this.gyroZeroPending = true;
        this.gyroIntensity = 0;
        this.gyroMotionMode = GYRO_MOTION_MODES.includes(options.gyroMotionMode) ? options.gyroMotionMode : 'orbit';
        this.gyroPendingMode = null;
        this.gyroCalibration = null;
        this.gyroCalibrationDirty = true;
        this.gyroPositionDelta = 0;
        this.gyroOut = { yaw: 0, pitch: 0, mode: this.gyroMotionMode };
        this.gyroFade = null;

        this._recalculateCalibration();
        this._recalculateGyroCalibration();
        this.currentPose = this._computeOutput();
    }

    get view() {
        return { aspect: this.aspect, horizontalFov: this.horizontalFov, fov: this.basePose.fov };
    }

    _setAmplitudeTarget(deg) {
        if (this.autoAmpApplied === null) {
            this.autoAmpApplied = deg;
            this.autoAmpBlend = null;
            return;
        }
        if (Math.abs(this.autoAmpApplied - deg) < 1e-9) return;
        if (this.autoIntensity <= 1e-4) {
            this.autoAmpApplied = deg;
            this.autoAmpBlend = null;
            return;
        }
        this.autoAmpBlend = {
            from: this.autoAmpApplied,
            to: deg,
            t: 0,
            duration: AUTO_AMPLITUDE_BLEND_SEC
        };
    }

    _recalculateCalibration() {
        const target = AUTO_TARGET_PARALLAX[this.preset];
        let calibration = null;
        if (this.samples) {
            const solved = boundedSwing(this, target, 'horizontal', AUTO_MAX_SWING_DEG);
            if (solved) {
                calibration = {
                    source: 'ply',
                    preset: this.preset,
                    targetParallax: target,
                    amplitudeDeg: solved.amplitudeDeg,
                    achievedParallax: solved.achievedParallax,
                    clamped: solved.clamped,
                    sampleCount: solved.sampleCount,
                    visibleCount: solved.visibleCount,
                    metric: solved.metric,
                    peakMeasure: solved.peakMeasure
                };
            }
        }
        if (!calibration) {
            calibration = {
                source: 'fallback',
                preset: this.preset,
                targetParallax: target,
                amplitudeDeg: AUTO_FALLBACK_AMPLITUDE_DEG[this.preset],
                achievedParallax: null,
                clamped: false,
                sampleCount: this.samples ? Math.floor(this.samples.length / 3) : 0,
                visibleCount: 0,
                metric: 'fallback-fixed-amplitude',
                peakMeasure: null
            };
        }
        if (calibration.source === 'fallback') {
            const bound = lensAngle(this, 'horizontal', .065);
            calibration.clamped = calibration.amplitudeDeg > bound;
            calibration.amplitudeDeg = Math.min(bound, calibration.amplitudeDeg);
        }
        this.calibration = calibration;
        this._setAmplitudeTarget(calibration.amplitudeDeg);
        this.calibrationDirty = false;
    }

    _recalculateGyroCalibration() {
        const T = GYRO_TARGET_PARALLAX;
        const maxSwing = GYRO_CAMERA_LIMIT_DEG;
        let calibration = null;
        if (this.samples) {
            const horizontal = boundedSwing(this, T.horizontal, 'horizontal', maxSwing);
            const vertical = boundedSwing(this, T.vertical, 'vertical', maxSwing);
            if (horizontal && vertical) {
                calibration = {
                    source: 'ply',
                    preset: this.preset,
                    targetParallax: { ...T },
                    sampleCount: horizontal.sampleCount,
                    metric: horizontal.metric,
                    horizontal,
                    vertical
                };
            }
        }
        if (!calibration) {
            calibration = {
                source: 'fallback',
                preset: this.preset,
                targetParallax: { ...T },
                sampleCount: this.samples ? Math.floor(this.samples.length / 3) : 0,
                metric: 'fallback-fixed-amplitude',
                horizontal: {
                    axis: 'horizontal', amplitudeDeg: GYRO_FALLBACK_AMPLITUDE_DEG.horizontal, yawDeg: GYRO_FALLBACK_AMPLITUDE_DEG.horizontal, pitchDeg: 0,
                    targetParallax: T.horizontal, achievedParallax: null, clamped: false, metric: 'fallback-fixed-amplitude', peakMeasure: null
                },
                vertical: {
                    axis: 'vertical', amplitudeDeg: GYRO_FALLBACK_AMPLITUDE_DEG.vertical, yawDeg: 0, pitchDeg: GYRO_FALLBACK_AMPLITUDE_DEG.vertical,
                    targetParallax: T.vertical, achievedParallax: null, clamped: false, metric: 'fallback-fixed-amplitude', peakMeasure: null
                }
            };
        }
        if (calibration.source === 'fallback') {
            for (const axis of ['horizontal','vertical']) {
                const d = calibration[axis], limit = lensAngle(this, axis, .065);
                d.clamped = d.amplitudeDeg > limit;
                d.amplitudeDeg = Math.min(limit, d.amplitudeDeg);
                d[axis === 'horizontal' ? 'yawDeg' : 'pitchDeg'] = d.amplitudeDeg;
            }
        }
        this.gyroCalibration = calibration;
        this.gyroCalibrationDirty = false;
    }

    _refreshViewIfIdle() {
        if (!this.interacting && !this.recenterState.active) {
            if (this.calibrationDirty) this._recalculateCalibration();
            if (this.gyroCalibrationDirty) this._recalculateGyroCalibration();
        }
    }

    _blendRoute() {
        this.transition = { from: clonePose(this.currentPose), time: 0 };
    }

    setRoute(route) {
        if (!Object.prototype.hasOwnProperty.call(ROUTES, route) || route === this.route) return;
        if (route !== 'orbit' && !this.nearDepth) return;
        this._blendRoute();
        if (this.route === 'orbit' || route === 'orbit') {
            this.recenterState.active = false;
            this._finishRecenter();
            this.progress = this.steering = 0;
            this.travelSign = 1;
            this.autoIntensity = 0;
        }
        if (route !== 'orbit') {
            this.setGyroEnabled(false);
            this.gyroFade = null;
        }
        if (route === 'slide' || this.route === 'slide') {
            this.progress = route === 'slide' ? .5 : 0;
            this.steering = 0;
            this.travelSign = 1;
        }
        this.route = route;
    }

    scrub(delta, turn = 0) {
        if (this.route === 'orbit') return;
        if (this.route === 'slide' && turn) delta = turn;
        this.progress = clamp(this.progress + delta, 0, 1);
        this.steering = clamp(this.steering + turn, -1, 1);
        if (delta) this.travelSign = Math.sign(delta);
        this.autoIdleTimer = 0;
    }

    _flightPose(step) {
        if (this.joystickActive) this.scrub(-this.joyY * step * .6, this.joyX * step);
        if (this.transition && !this.interacting && this.autoEnabled) {
            this.autoIdleTimer = AUTO_RESUME_DELAY_SEC;
        } else if (this.interacting || !this.autoEnabled) {
            this.autoIdleTimer = 0;
        } else {
            this.autoIdleTimer += step;
            if (this.autoIdleTimer > AUTO_RESUME_DELAY_SEC) {
                const ramp = smoothstep01((this.autoIdleTimer - AUTO_RESUME_DELAY_SEC) / .45);
                // Invert the ease curve so resuming from a manual position never jumps.
                let phase = Math.acos(1 - 2 * this.progress) / Math.PI;
                phase += this.travelSign * step * ramp / 5;
                if (phase >= 1 || phase <= 0) {
                    phase = phase >= 1 ? 2 - phase : -phase;
                    this.travelSign *= -1;
                }
                this.progress = (1 - Math.cos(Math.PI * phase)) / 2;
            }
        }
        const pose = clonePose(this.initialPose);
        const f = forwardVec(pose.angles), r = rightVec(pose.angles), up = upVec(f, r);
        const strength = FLIGHT_RANGE[this.preset] / FLIGHT_RANGE.strong;
        if (this.route === 'slide') {
            const offset = 2*this.progress - 1;
            const limit = offset < 0 ? this.limits.left : this.limits.right;
            const side = offset * limit * this.nearDepth * strength;
            for (const [i,key] of ['x','y','z'].entries()) pose.position[key] += r[i]*side;
            return pose;
        }
        const distance = Math.min(this.pushCap ?? Infinity, this.nearDepth * this.limits.push) * strength * this.progress;
        const { tanH, tanV } = viewTans(this.view);
        const slope = this.route === 'low' ? -.24 : this.route === 'rise' ? .32 : 0;
        const height = distance * slope * Math.min(tanV, .65);
        const side = distance * (.12 * this.steering + (this.route === 'low' ? .16 : 0)) * Math.min(tanH, .6);
        for (const [i, key] of ['x','y','z'].entries()) {
            pose.position[key] += f[i] * distance + up[i] * height + r[i] * side;
        }
        pose.angles.x = clamp(pose.angles.x - Math.atan2(height, this.nearDepth * 1.8) / DEG, -MAX_PITCH, MAX_PITCH);
        pose.angles.y += Math.atan2(side, this.nearDepth * 1.8) / DEG;
        return pose;
    }

    setSamples(samples, cap = 0) {
        this.pushCap = Number.isFinite(cap) && cap > 0 ? cap : Infinity;
        this.nearDepth = flightDepth(samples, this.initialPose, this.view);
        this.limits = slideLimits(samples, this.initialPose, this.view, sceneLimits(samples, this.initialPose, this.view));
        if (!this.nearDepth) this.setRoute('orbit');
        this.samples = samples || null;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
        this._refreshViewIfIdle();
    }

    setPreset(name) {
        if (!AUTO_PRESETS.includes(name) || name === this.preset) return;
        if (this.route !== 'orbit') this._blendRoute();
        this.preset = name;
        this.calibrationDirty = true;
        this._refreshViewIfIdle();
    }

    setView(aspect, horizontalFov) {
        const a = Math.max(1e-3, Number(aspect) || this.aspect);
        const h = horizontalFov === undefined ? a > 1 : !!horizontalFov;
        if (Math.abs(a - this.aspect) < 1e-9 && h === this.horizontalFov) return;
        this.aspect = a;
        this.horizontalFov = h;
        if (this.route !== 'orbit') this._blendRoute();
        this.nearDepth = flightDepth(this.samples, this.initialPose, this.view);
        this.limits = slideLimits(this.samples, this.initialPose, this.view, sceneLimits(this.samples, this.initialPose, this.view));
        if (!this.nearDepth) this.setRoute('orbit');
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
        this._refreshViewIfIdle();
    }

    setAutoEnabled(enabled) {
        const want = !!enabled;
        if (want) {
            if (this.autoEnabled && !this.gyroEnabled) {
                this.autoIdleTimer = AUTO_RESUME_DELAY_SEC;
                return;
            }
            this.gyroEnabled = false;
            this.autoEnabled = true;
            this.autoIdleTimer = AUTO_RESUME_DELAY_SEC;
        } else {
            this.autoEnabled = false;
        }
    }

    setFov(fov) {
        const value = Number(fov);
        if (!Number.isFinite(value)) return;
        const clamped = clamp(value, 1, 180);
        if (Math.abs(clamped - this.basePose.fov) < 1e-6) return;
        this.basePose.fov = clamped;
        this.initialPose.fov = clamped;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
        this._refreshViewIfIdle();
    }

    setGyroEnabled(enabled) {
        const want = !!enabled;
        if (want) {
            this.setRoute('orbit');
            if (this.gyroEnabled) return;
            this.autoEnabled = false;
            this.gyroEnabled = true;
            this.gyroPendingMode = null;
            if (!this.gyroFade && (Math.abs(this.gyroOut.yaw) > 1e-9 || Math.abs(this.gyroOut.pitch) > 1e-9)) {
                this._latchGyroFade();
            }
            this.gyroIntensity = 0;
            this.gyroZeroPending = true;
            this.rawFresh = false;
            this.hasSensorData = false;
            this.lastSensorInput = null;
            this._refreshViewIfIdle();
        } else {
            this.gyroEnabled = false;
            this.gyroPendingMode = null;
            this.gyroZeroPending = true;
            this.rawFresh = false;
            this.lastSensorInput = null;
        }
    }

    setGyroMotionMode(mode) {
        if (!GYRO_MOTION_MODES.includes(mode)) return;
        if (mode === this.gyroMotionMode && !this.gyroPendingMode) return;
        if (this.gyroPendingMode === mode) return;
        const hasMotion = !!this.gyroFade || Math.abs(this.gyroOut.yaw) > 1e-9 ||
            Math.abs(this.gyroOut.pitch) > 1e-9 || this.gyroIntensity > 1e-9;
        if (!hasMotion) {
            this.gyroMotionMode = mode;
            this.gyroPendingMode = null;
            return;
        }
        if (!this.gyroFade) this._latchGyroFade();
        this.gyroPendingMode = mode === this.gyroMotionMode ? null : mode;
        this.gyroIntensity = 0;
    }

    setSensorAvailability(available, reason) {
        const avail = !!available;
        const was = this.sensorAvailable;
        this.sensorAvailable = avail;
        this.sensorReason = avail ? '' : (reason || '');
        if (!avail) {
            this.rawFresh = false;
            this.lastSensorInput = null;
            this.gyroZeroPending = true;
            this.gyroIntensity = 0;
            if (this.gyroEnabled && !this.gyroFade) this._latchGyroFade();
        } else if (!was) {
            this.rawFresh = false;
            this.lastSensorInput = null;
            this.hasSensorData = false;
            this.gyroZeroPending = true;
            this.gyroIntensity = 0;
            if (this.gyroEnabled && !this.gyroFade) {
                if (Math.abs(this.gyroOut.yaw) > 1e-9 || Math.abs(this.gyroOut.pitch) > 1e-9) this._latchGyroFade();
            }
        }
    }

    setTouchActive(active) {
        this.touchActive = !!active;
        this._syncInteraction();
    }

    setWheelActive(active) {
        this.wheelActive = !!active;
        this._syncInteraction();
    }

    setJoystick(x, y, active) {
        this.joystickActive = !!active;
        if (active) {
            this.joyX = clamp(Number(x) || 0, -1, 1);
            this.joyY = clamp(Number(y) || 0, -1, 1);
        } else {
            this.joyX = 0;
            this.joyY = 0;
        }
        this._syncInteraction();
    }

    _syncInteraction() {
        const now = this.touchActive || this.wheelActive || this.joystickActive;
        const was = this.interacting;
        if (now && !was && this.recenterState.active) {
            this.recenterState.active = false;
            this.recenterState.from = null;
            this.calibrationDirty = true;
            this.gyroCalibrationDirty = true;
        }
        this.interacting = now;
        if (was && !now && this.gyroEnabled) {
            this.gyroZeroPending = true;
        }
    }

    _latchGyroFade() {
        this.gyroFade = {
            yaw: this.gyroOut.yaw,
            pitch: this.gyroOut.pitch,
            t: 0,
            mode: this.gyroFade ? this.gyroFade.mode : this.gyroMotionMode
        };
    }

    setBackground(hidden) {
        const b = !!hidden;
        if (b === this.background) return;
        if (b) {
            this.background = true;
            this.rawFresh = false;
            this.lastSensorInput = null;
            if (this.gyroEnabled) this._latchGyroFade();
        } else {
            this.background = false;
            this.rawFresh = false;
            this.lastSensorInput = null;
            if (this.gyroEnabled) {
                if (!this.gyroFade) this._latchGyroFade();
                this.gyroZeroPending = true;
                this.gyroIntensity = 0;
            }
        }
    }

    setScreenAngle(angle) {
        const a = normalizeScreenAngle(angle);
        if (a === this.screenAngle) return;
        this.screenAngle = a;
        this.rawFresh = false;
        this.lastSensorInput = null;
        this.gyroZeroPending = true;
        if (this.gyroEnabled) {
            if (!this.gyroFade) this._latchGyroFade();
            this.gyroIntensity = 0;
        }
    }

    recalibrateGyro() {
        this.gyroZeroPending = true;
        if (this.gyroEnabled) {
            this._latchGyroFade();
            this.gyroIntensity = 0;
        }
    }

    sensorOrientation(beta, gamma, screenAngle) {
        const b = Number(beta);
        const g = Number(gamma);
        if (!Number.isFinite(b) || !Number.isFinite(g)) return false;
        const angle = normalizeScreenAngle(screenAngle === undefined ? this.screenAngle : screenAngle);
        if (angle !== this.screenAngle) this.setScreenAngle(angle);
        const rad = angle * DEG;
        const sin = Math.sin(rad);
        const cos = Math.cos(rad);
        let ub = b;
        let ug = g;
        if (this.lastSensorInput) {
            while (ub - this.lastSensorInput.beta > 180) ub -= 360;
            while (ub - this.lastSensorInput.beta < -180) ub += 360;
            while (ug - this.lastSensorInput.gamma > 180) ug -= 360;
            while (ug - this.lastSensorInput.gamma < -180) ug += 360;
        }
        this.lastSensorInput = { beta: ub, gamma: ug };
        this.rawSample = {
            yawTilt: -ub * sin + ug * cos,
            pitchTilt: ub * cos + ug * sin,
            screenAngle: angle
        };
        this.rawFresh = true;
        this.hasSensorData = true;
        return true;
    }

    cancelRecenter() {
        if (!this.recenterState.active) return;
        this.recenterState.active = false;
        this.recenterState.from = null;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
    }

    recenter() {
        if (this.route !== 'orbit') {
            this._blendRoute();
            this.progress = this.route === 'slide' ? .5 : 0;
            this.steering = this.autoIdleTimer = 0;
            this.travelSign = 1;
            return;
        }
        this.recenterState = {
            active: true,
            elapsed: 0,
            from: clonePose(this.basePose)
        };
        this.autoIdleTimer = 0;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
        if (this.gyroEnabled) {
            this._latchGyroFade();
            this.gyroIntensity = 0;
            this.gyroZeroPending = true;
        }
    }

    rotateByPixels(dx, dy) {
        if (this.recenterState.active) this.cancelRecenter();
        this.basePose.angles.y -= dx * ROT_DEG_PER_PX;
        this.basePose.angles.x = clamp(this.basePose.angles.x - dy * ROT_DEG_PER_PX, -MAX_PITCH, MAX_PITCH);
        this.basePose.angles.z = 0;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
    }

    panByPixels(dx, dy, viewportHeight) {
        if (this.recenterState.active) this.cancelRecenter();
        const height = Math.max(1, Number(viewportHeight) || 1);
        const fov = this.basePose.fov > 0 ? this.basePose.fov : 50;
        const upp = 2 * Math.max(MIN_DIST, this.basePose.distance) * Math.tan(fov * DEG / 2) / height;
        const f = forwardVec(this.basePose.angles);
        const r = rightVec(this.basePose.angles);
        const u = upVec(f, r);
        this.basePose.position.x += (-r[0] * dx + u[0] * dy) * upp;
        this.basePose.position.y += (-r[1] * dx + u[1] * dy) * upp;
        this.basePose.position.z += (-r[2] * dx + u[2] * dy) * upp;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
    }

    zoomByScale(scale) {
        if (!Number.isFinite(scale) || scale <= 0) return;
        if (this.recenterState.active) this.cancelRecenter();
        const f = forwardVec(this.basePose.angles);
        const oldDist = Math.max(MIN_DIST, this.basePose.distance);
        const newDist = clamp(oldDist / scale, MIN_DIST, MAX_DIST);
        const fx = this.basePose.position.x + f[0] * oldDist;
        const fy = this.basePose.position.y + f[1] * oldDist;
        const fz = this.basePose.position.z + f[2] * oldDist;
        this.basePose.position.x = fx - f[0] * newDist;
        this.basePose.position.y = fy - f[1] * newDist;
        this.basePose.position.z = fz - f[2] * newDist;
        this.basePose.distance = newDist;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
    }

    _moveBase(step) {
        const f = forwardVec(this.basePose.angles);
        const r = rightVec(this.basePose.angles);
        const speed = clamp(Math.abs(this.basePose.distance) * 0.55, 0.4, 18) * step;
        const fwd = -this.joyY;
        const strafe = this.joyX;
        this.basePose.position.x += (f[0] * fwd + r[0] * strafe) * speed;
        this.basePose.position.y += (f[1] * fwd) * speed;
        this.basePose.position.z += (f[2] * fwd + r[2] * strafe) * speed;
    }

    _lerpBase(from, to, s) {
        const targetYaw = to.angles.y + 360 * Math.round((from.angles.y - to.angles.y) / 360);
        this.basePose.position.x = lerp(from.position.x, to.position.x, s);
        this.basePose.position.y = lerp(from.position.y, to.position.y, s);
        this.basePose.position.z = lerp(from.position.z, to.position.z, s);
        this.basePose.angles.x = lerp(from.angles.x, to.angles.x, s);
        this.basePose.angles.y = lerp(from.angles.y, targetYaw, s);
        this.basePose.angles.z = lerp(from.angles.z, to.angles.z, s);
        this.basePose.distance = lerp(from.distance, to.distance, s);
        this.basePose.fov = lerp(from.fov, to.fov, s);
    }

    _finishRecenter() {
        this.basePose = clonePose(this.initialPose);
        this.recenterState.active = false;
        this.recenterState.from = null;
        this.autoClock = 0;
        this.autoIdleTimer = 0;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
        if (this.gyroEnabled) {
            this.gyroZeroPending = true;
            this.gyroIntensity = 0;
        }
    }

    _updateGyro(step) {
        if (this.gyroFade) {
            this.gyroFade.t += step;
            if (this.gyroFade.t >= GYRO_FADE_SEC) {
                this.gyroFade = null;
                if (this.gyroPendingMode) {
                    this.gyroMotionMode = this.gyroPendingMode;
                    this.gyroPendingMode = null;
                    this.gyroIntensity = 0;
                }
            }
        }

        const sample = this.rawSample;
        const sampleUsable = this.rawFresh && sample && sample.screenAngle === this.screenAngle;
        if (this.gyroEnabled && !this.background && sampleUsable) {
            if (this.gyroZeroPending) {
                this.filteredSample = { yawTilt: sample.yawTilt, pitchTilt: sample.pitchTilt };
                this.gyroRef = { yawTilt: sample.yawTilt, pitchTilt: sample.pitchTilt };
                this.gyroZeroPending = false;
            } else if (!this.filteredSample) {
                this.filteredSample = { yawTilt: sample.yawTilt, pitchTilt: sample.pitchTilt };
            } else {
                const alpha = 1 - Math.exp(-step / GYRO_FILTER_TAU_SEC);
                this.filteredSample.yawTilt += wrapAngleDeg(sample.yawTilt - this.filteredSample.yawTilt) * alpha;
                this.filteredSample.pitchTilt += wrapAngleDeg(sample.pitchTilt - this.filteredSample.pitchTilt) * alpha;
            }
        }

        const wanted = this.gyroEnabled && !this.background && !this.interacting &&
            !this.recenterState.active && this.sensorAvailable && !this.gyroFade &&
            sampleUsable && !this.gyroZeroPending && this.autoIntensity <= 1e-6;
        if (wanted) {
            this.gyroIntensity = Math.min(1, this.gyroIntensity + step / GYRO_RESUME_RAMP_SEC);
        } else {
            this.gyroIntensity = Math.max(0, this.gyroIntensity - step / GYRO_PAUSE_RAMP_SEC);
        }
    }

    _computeGyroOffset() {
        let yaw = 0;
        let pitch = 0;
        const mode = this.gyroFade ? this.gyroFade.mode : this.gyroMotionMode;
        if (this.gyroFade) {
            const k = clamp(1 - this.gyroFade.t / GYRO_FADE_SEC, 0, 1);
            yaw = this.gyroFade.yaw * k;
            pitch = this.gyroFade.pitch * k;
        } else if (this.sensorAvailable && this.filteredSample && this.gyroRef) {
            const env = smoothstep01(this.gyroIntensity);
            let dy = wrapAngleDeg(this.filteredSample.yawTilt - this.gyroRef.yawTilt);
            let dp = wrapAngleDeg(this.filteredSample.pitchTilt - this.gyroRef.pitchTilt);
            dy = clamp(dy, -GYRO_TILT_LIMIT_DEG, GYRO_TILT_LIMIT_DEG);
            dp = clamp(dp, -GYRO_TILT_LIMIT_DEG, GYRO_TILT_LIMIT_DEG);
            if (Math.abs(dy) <= GYRO_DEADZONE_DEG) dy = 0;
            else dy = Math.sign(dy) * (Math.abs(dy) - GYRO_DEADZONE_DEG);
            if (Math.abs(dp) <= GYRO_DEADZONE_DEG) dp = 0;
            else dp = Math.sign(dp) * (Math.abs(dp) - GYRO_DEADZONE_DEG);
            const denom = GYRO_TILT_LIMIT_DEG - GYRO_DEADZONE_DEG;
            let maxYaw = GYRO_CAMERA_LIMIT_DEG;
            let maxPitch = GYRO_CAMERA_LIMIT_DEG;
            if (mode === 'orbit' && this.gyroCalibration) {
                maxYaw = Math.min(GYRO_CAMERA_LIMIT_DEG, Math.max(0, this.gyroCalibration.horizontal.amplitudeDeg));
                maxPitch = Math.min(GYRO_CAMERA_LIMIT_DEG, Math.max(0, this.gyroCalibration.vertical.amplitudeDeg));
            }
            if (mode === 'rotate') {
                maxYaw = Math.min(maxYaw, lensAngle(this, 'horizontal', .14));
                maxPitch = Math.min(maxPitch, lensAngle(this, 'vertical', .14));
            }
            yaw = clamp(dy / denom, -1, 1) * maxYaw * env;
            pitch = clamp(dp / denom, -1, 1) * maxPitch * env;
        }
        this.gyroOut.yaw = yaw;
        this.gyroOut.pitch = pitch;
        this.gyroOut.mode = mode;
        if (mode === 'orbit' && (Math.abs(yaw) > 1e-12 || Math.abs(pitch) > 1e-12)) {
            const gp = passiveOrbit(this, yaw, pitch);
            this.gyroPositionDelta = Math.hypot(
                gp.position.x - this.basePose.position.x,
                gp.position.y - this.basePose.position.y,
                gp.position.z - this.basePose.position.z
            );
        } else {
            this.gyroPositionDelta = 0;
        }
        return this.gyroOut;
    }

    _computeOutput() {
        const autoEnv = smoothstep01(this.autoIntensity);
        const amp = this.autoAmpApplied === null ? 0 : this.autoAmpApplied;
        const theta = amp * autoEnv * Math.sin(AUTO_PHASE_RATE * this.autoClock);
        this.autoThetaDeg = theta;
        const gyro = this._computeGyroOffset();
        const hasGyro = Math.abs(gyro.yaw) > 1e-12 || Math.abs(gyro.pitch) > 1e-12;
        let pose;
        if (gyro.mode === 'orbit') {
            const totalYaw = theta + gyro.yaw;
            const totalPitch = gyro.pitch;
            pose = (Math.abs(totalYaw) > 1e-12 || Math.abs(totalPitch) > 1e-12)
                ? passiveOrbit(this, totalYaw, totalPitch)
                : clonePose(this.basePose);
        } else {
            pose = Math.abs(theta) > 1e-12 ? passiveOrbit(this, theta) : clonePose(this.basePose);
            if (hasGyro) {
                pose.angles.y += gyro.yaw;
                pose.angles.x = clamp(pose.angles.x + gyro.pitch, -MAX_PITCH, MAX_PITCH);
            }
        }
        return pose;
    }

    update(dt) {
        const step = clamp(Number(dt) || 0, 0, MAX_STEP_SEC);
        if (this.background) {
            return this.currentPose;
        }
        if (step <= 0) {
            return this.currentPose;
        }
        if (this.recenterState.active) {
            const rs = this.recenterState;
            rs.elapsed += step;
            const k = Math.min(1, rs.elapsed / RECENTER_DURATION_SEC);
            this._lerpBase(rs.from, this.initialPose, smoothstep01(k));
            if (k >= 1) this._finishRecenter();
        }

        if (this.route === 'orbit' && this.joystickActive && !this.recenterState.active) {
            this._moveBase(step);
            this.calibrationDirty = true;
            this.gyroCalibrationDirty = true;
        }

        if (this.autoAmpBlend) {
            const blend = this.autoAmpBlend;
            blend.t += step;
            const k = Math.min(1, blend.t / blend.duration);
            this.autoAmpApplied = lerp(blend.from, blend.to, smoothstep01(k));
            if (k >= 1) {
                this.autoAmpApplied = blend.to;
                this.autoAmpBlend = null;
            }
        }

        if (!this.interacting && !this.recenterState.active) {
            if (this.calibrationDirty) this._recalculateCalibration();
            if (this.gyroCalibrationDirty) this._recalculateGyroCalibration();
        }

        const autoWanted = this.route === 'orbit' && this.autoEnabled && !this.gyroEnabled && !this.background &&
            !this.interacting && !this.recenterState.active &&
            this.gyroIntensity <= 1e-6 && !this.gyroFade;
        if (autoWanted) {
            this.autoClock += step;
            this.autoIdleTimer += step;
            if (this.autoIdleTimer >= AUTO_RESUME_DELAY_SEC) {
                this.autoIntensity = Math.min(1, this.autoIntensity + step / AUTO_RESUME_RAMP_SEC);
            }
        } else {
            this.autoIntensity = Math.max(0, this.autoIntensity - step / AUTO_PAUSE_RAMP_SEC);
            if (this.route === 'orbit') this.autoIdleTimer = 0;
        }

        this._updateGyro(step);
        const next = this.route === 'orbit' ? this._computeOutput() : this._flightPose(step);
        if (this.transition) {
            const tr = this.transition;
            tr.time += step;
            const t = smoothstep01(Math.min(1, tr.time / .48));
            for (const key of ['x','y','z']) {
                next.position[key] = lerp(tr.from.position[key], next.position[key], t);
                const from = tr.from.angles[key];
                next.angles[key] = from + wrapAngleDeg(next.angles[key] - from) * t;
            }
            if (t >= 1) this.transition = null;
        }
        this.currentPose = next;
        return this.currentPose;
    }

    getState() {
        const baseFocus = focusPoint(passiveReference(this, this.basePose));
        const initialFocus = focusPoint(passiveReference(this, this.initialPose));
        const wrap = wrapAngleDeg(this.basePose.angles.y - this.initialPose.angles.y);
        const anchorProjection = projectPoint(this.currentPose, this.view, baseFocus.x, baseFocus.y, baseFocus.z);
        return {
            route: this.route, progress: this.progress, nearDepth: this.nearDepth,
            mode: this.gyroEnabled ? 'gyro' : (this.autoEnabled ? 'auto' : 'manual'),
            autoEnabled: this.autoEnabled,
            gyroEnabled: this.gyroEnabled,
            preset: this.preset,
            targetParallax: AUTO_TARGET_PARALLAX[this.preset],
            initialPose: clonePose(this.initialPose),
            basePose: clonePose(this.basePose),
            currentPose: clonePose(this.currentPose),
            anchor: baseFocus,
            initialAnchor: initialFocus,
            auto: {
                clockSec: this.autoClock,
                periodSec: AUTO_PERIOD_SEC,
                phase: ((this.autoClock % AUTO_PERIOD_SEC) + AUTO_PERIOD_SEC) % AUTO_PERIOD_SEC,
                intensity: this.autoIntensity,
                env: smoothstep01(this.autoIntensity),
                thetaDeg: this.autoThetaDeg,
                amplitudeDeg: this.calibration ? this.calibration.amplitudeDeg : 0,
                appliedAmplitudeDeg: this.autoAmpApplied || 0,
                idleTimerSec: this.autoIdleTimer,
                calibration: this.calibration
            },
            gyro: {
                enabled: this.gyroEnabled,
                available: this.sensorAvailable,
                reason: this.sensorReason,
                screenAngle: this.screenAngle,
                hasSample: this.hasSensorData,
                zeroPending: this.gyroZeroPending,

                raw: this.rawSample ? { ...this.rawSample } : null,
                filtered: this.filteredSample ? { ...this.filteredSample } : null,
                ref: this.gyroRef ? { ...this.gyroRef } : null,
                intensity: this.gyroIntensity,
                env: smoothstep01(this.gyroIntensity),
                out: { ...this.gyroOut },
                fading: !!this.gyroFade,
                motionMode: this.gyroMotionMode,
                pendingMode: this.gyroPendingMode,
                appliedMode: this.gyroFade ? this.gyroFade.mode : this.gyroMotionMode,
                positionDelta: this.gyroPositionDelta,
                calibration: this.gyroCalibration,
                anchorProjection,
                tiltLimitDeg: GYRO_TILT_LIMIT_DEG,
                cameraLimitDeg: GYRO_CAMERA_LIMIT_DEG,
                targetParallax: { ...GYRO_TARGET_PARALLAX }
            },
            recenter: {
                active: this.recenterState.active,
                elapsed: this.recenterState.elapsed
            },
            interacting: this.interacting,
            background: this.background,
            drift: {
                basePosition: Math.hypot(
                    this.basePose.position.x - this.initialPose.position.x,
                    this.basePose.position.y - this.initialPose.position.y,
                    this.basePose.position.z - this.initialPose.position.z
                ),
                baseAngles: Math.max(
                    Math.abs(this.basePose.angles.x - this.initialPose.angles.x),
                    Math.abs(wrap),
                    Math.abs(this.basePose.angles.z - this.initialPose.angles.z)
                ),
                anchorPosition: Math.hypot(
                    baseFocus.x - initialFocus.x,
                    baseFocus.y - initialFocus.y,
                    baseFocus.z - initialFocus.z
                )
            },
            limits: {
                maxPitch: MAX_PITCH,
                minDistance: MIN_DIST,
                maxDistance: MAX_DIST,
                autoMaxSwingDeg: AUTO_MAX_SWING_DEG,
                gyroTiltDeg: GYRO_TILT_LIMIT_DEG,
                gyroCameraDeg: GYRO_CAMERA_LIMIT_DEG,
                gyroMotionModes: [...GYRO_MOTION_MODES],
                gyroTargetParallax: { ...GYRO_TARGET_PARALLAX }
            },
            view: { aspect: this.aspect, horizontalFov: this.horizontalFov, fov: this.basePose.fov }
        };
    }

    writeToCamera(camera) {
        writePoseToCamera(this.currentPose, camera);
    }
}


