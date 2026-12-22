/**
 * C-04B.1 Experimental Adaptive VirtualCamera (independent copy in experiments/C04B_1/src).
 *
 * Improvements over C-04B:
 * 1. Fixes diagonal parallax sign cancellation (uses true image-plane unit direction [yawDir, -pitchDir]).
 * 2. Supports arbitrary 2D direction vectors (H, V, and all 4 diagonal quadrants) in solveTrajectoryParallax.
 * 3. Validates intermediate interpolated frames (t = 0.25, 0.5, 0.75, 1.0) against visibility/crop/monotonicity.
 * 4. Solves 8-direction polar gyro envelope (4 cardinal + 4 diagonal quadrants) and applies unit-disk + polar clamping
 *    in _computeGyroOffset() so diagonal tilt stays within per-scene safety limits.
 * 5. Tracks explicit clamping metadata (overCapRequested, yawDeg, pitchDeg, translationM, stopReason) and includes
 *    an opt-in manualSoftGuard prototype for evaluating bounded manual drag/joystick limits separately.
 */
export const DEG = Math.PI / 180;

export const MAX_PITCH = 85;
export const MIN_DIST = 0.05;
export const MAX_DIST = 5000;
export const ROT_DEG_PER_PX = 0.16;

export const AUTO_PERIOD_SEC = 6;
export const AUTO_PRESETS = ['light', 'natural', 'strong', 'wide'];
export const AUTO_PRESET_LABELS = { light: '轻微', natural: '自然', strong: '增强', wide: '广幅' };
export const AUTO_TARGET_PARALLAX = { light: 0.01, natural: 0.02, strong: 0.03, wide: 0.05 };
export const AUTO_FALLBACK_AMPLITUDE_DEG = { light: 0.4, natural: 0.8, strong: 1.2, wide: 2.0 };
export const AUTO_MAX_SWING_DEG = 6;
export const AUTO_PAUSE_RAMP_SEC = 0.12;
export const AUTO_RESUME_DELAY_SEC = 1.5;
export const AUTO_RESUME_RAMP_SEC = 0.9;
export const AUTO_AMPLITUDE_BLEND_SEC = 0.35;
export const ANCHOR_BLEND_SEC = 0.45;

export const GYRO_TILT_LIMIT_DEG = 15;
export const GYRO_CAMERA_LIMIT_DEG = 3;
export const GYRO_DEADZONE_DEG = 0.25;
export const GYRO_TARGET_PARALLAX = { horizontal: 0.02, vertical: 0.012 };
export const GYRO_FALLBACK_AMPLITUDE_DEG = { horizontal: 0.8, vertical: 0.48 };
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
const INV_SQRT2 = Math.SQRT1_2;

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

export function focusPoint(pose, distanceOverride) {
    const f = forwardVec(pose.angles);
    const d = Number.isFinite(distanceOverride) ? distanceOverride : pose.distance;
    return {
        x: pose.position.x + f[0] * d,
        y: pose.position.y + f[1] * d,
        z: pose.position.z + f[2] * d
    };
}

export function orbitPoseAroundPoint(basePose, anchor, yawDeg = 0, pitchDeg = 0) {
    const pose = clonePose(basePose);
    if (!yawDeg && !pitchDeg) return pose;
    const f0 = forwardVec(basePose.angles);
    const r0 = rightVec(basePose.angles);
    const u0 = upVec(f0, r0);
    const pitch = clamp(basePose.angles.x + (pitchDeg || 0), -MAX_PITCH, MAX_PITCH);
    const yaw = basePose.angles.y + (yawDeg || 0);
    const f1 = forwardVec({ x: pitch, y: yaw, z: 0 });
    const r1 = rightVec({ x: pitch, y: yaw, z: 0 });
    const u1 = upVec(f1, r1);
    const dx = basePose.position.x - anchor.x;
    const dy = basePose.position.y - anchor.y;
    const dz = basePose.position.z - anchor.z;
    const lx = dx * r0[0] + dy * r0[1] + dz * r0[2];
    const ly = dx * u0[0] + dy * u0[1] + dz * u0[2];
    const lz = dx * f0[0] + dy * f0[1] + dz * f0[2];
    pose.position.x = anchor.x + r1[0] * lx + u1[0] * ly + f1[0] * lz;
    pose.position.y = anchor.y + r1[1] * lx + u1[1] * ly + f1[1] * lz;
    pose.position.z = anchor.z + r1[2] * lx + u1[2] * ly + f1[2] * lz;
    pose.angles.x = pitch;
    pose.angles.y = yaw;
    return pose;
}

export function orbitPoseAroundAnchor(basePose, yawDeg = 0, pitchDeg = 0, anchorDepth) {
    const anchor = focusPoint(basePose, anchorDepth);
    return orbitPoseAroundPoint(basePose, anchor, yawDeg, pitchDeg);
}

export function buildHybridTrajectoryPose(basePose, yawS, pitchS, anchorDepth, orbitBlend = 0.65) {
    if (!yawS && !pitchS) return clonePose(basePose);
    const f0 = forwardVec(basePose.angles);
    const r0 = rightVec(basePose.angles);
    const u0 = upVec(f0, r0);
    const d = clamp(Number(anchorDepth) || basePose.distance || 5, 0.5, 5000);
    const transH = d * Math.sin(yawS * DEG);
    const transV = d * Math.sin(pitchS * DEG);
    const pose = clonePose(basePose);
    pose.position.x = basePose.position.x + r0[0] * transH - u0[0] * transV;
    pose.position.y = basePose.position.y + r0[1] * transH - u0[1] * transV;
    pose.position.z = basePose.position.z + r0[2] * transH - u0[2] * transV;
    pose.angles.y = basePose.angles.y + orbitBlend * yawS;
    pose.angles.x = clamp(basePose.angles.x + orbitBlend * pitchS, -MAX_PITCH, MAX_PITCH);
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

export function computeF1ExactFov(photoMeta, aspect, horizontalFov) {
    if (!photoMeta || !(photoMeta.fx > 0) || !(photoMeta.fy > 0) || !(photoMeta.width > 0) || !(photoMeta.height > 0)) {
        return null;
    }
    const tanVy = photoMeta.height / (2 * photoMeta.fy);
    const tanHx = photoMeta.width / (2 * photoMeta.fx);
    const tanV = Math.min(tanVy, tanHx / Math.max(1e-3, aspect));
    const tanH = tanV * Math.max(1e-3, aspect);
    return 2 * Math.atan(horizontalFov ? tanH : tanV) / DEG;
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

function quantileOfSorted(sorted, q) {
    if (!sorted.length) return 0;
    const pos = clamp(q, 0, 1) * (sorted.length - 1);
    const lo = Math.floor(pos);
    const hi = Math.min(sorted.length - 1, lo + 1);
    const t = pos - lo;
    return sorted[lo] * (1 - t) + sorted[hi] * t;
}

function weightedMedian(pairs) {
    if (!pairs.length) return 5;
    pairs.sort((a, b) => a.d - b.d);
    let total = 0;
    for (let i = 0; i < pairs.length; i++) total += Math.max(0, pairs[i].w);
    if (!(total > 0) || !Number.isFinite(total)) {
        return pairs[pairs.length >> 1].d;
    }
    const half = total * 0.5;
    let acc = 0;
    for (let i = 0; i < pairs.length; i++) {
        acc += Math.max(0, pairs[i].w);
        if (acc >= half) return pairs[i].d;
    }
    return pairs[pairs.length - 1].d;
}

export function prepareVisible(basePose, view, samples, extras = null) {
    if (!samples || samples.length < 12) return null;
    const count = Math.floor(samples.length / 3);
    const aspect = Math.max(1e-3, Number(view && view.aspect) || 1);
    const horizontalFov = !!(view && view.horizontalFov);
    const fwd = forwardVec(basePose.angles);
    const right = rightVec(basePose.angles);
    const up = upVec(fwd, right);
    const tan = viewTans({ aspect, fov: basePose.fov, horizontalFov });
    const px = basePose.position.x;
    const py = basePose.position.y;
    const pz = basePose.position.z;

    const alphas = extras && extras.alpha ? extras.alpha : null;
    const ratios = extras && extras.ratio ? extras.ratio : null;

    const visible = [];
    for (let i = 0; i < count; i++) {
        const o = i * 3;
        const x = samples[o];
        const y = samples[o + 1];
        const z = samples[o + 2];
        if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) continue;
        const alpha = alphas ? (Number.isFinite(alphas[i]) ? clamp(alphas[i], 0, 1) : 1) : 1;
        if (alpha < 0.03) continue;
        const dx = x - px;
        const dy = y - py;
        const dz = z - pz;
        const depth = dx * fwd[0] + dy * fwd[1] + dz * fwd[2];
        if (!(depth > 1e-4) || !Number.isFinite(depth)) continue;
        const u = (dx * right[0] + dy * right[1] + dz * right[2]) / (depth * tan.tanH);
        const v = (dx * up[0] + dy * up[1] + dz * up[2]) / (depth * tan.tanV);
        if (!Number.isFinite(u) || !Number.isFinite(v) || u < -1 || u > 1 || v < -1 || v > 1) continue;
        const ratio = ratios && Number.isFinite(ratios[i]) ? ratios[i] : 1;
        visible.push({ x, y, z, depth, u, v, alpha, ratio });
    }
    if (visible.length < 24) return null;
    visible.sort((a, b) => a.depth - b.depth);
    return {
        visible,
        layerSize: Math.max(12, Math.floor(visible.length * 0.25)),
        count,
        tanH: tan.tanH,
        tanV: tan.tanV,
        aspect,
        horizontalFov
    };
}

/**
 * A5: Foreground-cluster anchor with horizon-aware lower-center prior & valley segmentation.
 */
export function estimateAdaptiveAnchor(basePose, view, samples, extras = null) {
    const prepared = prepareVisible(basePose, view, samples, extras);
    if (!prepared) {
        return {
            depth: clamp(basePose.distance || 5, 0.5, 5000),
            riskTier: 'fallback',
            maxAngleDeg: 2.0,
            maxParallaxCap: 0.02,
            minKeptPct: 90,
            maxCropPct: 5,
            orbitBlend: 0.75,
            prepared: null
        };
    }

    const vis = prepared.visible;
    const cen = [];
    for (let i = 0; i < vis.length; i++) {
        const p = vis[i];
        if (Math.abs(p.u) <= 0.65 && p.v >= -0.92 && p.v <= 0.65 && p.alpha >= 0.08) {
            const w = Math.exp(-((p.u * p.u) / (2 * 0.48 * 0.48) + ((p.v + 0.18) * (p.v + 0.18)) / (2 * 0.58 * 0.58))) * p.alpha;
            cen.push({ d: p.depth, ld: Math.log(Math.max(p.depth, 1e-3)), w });
        }
    }
    const pool = cen.length >= 24 ? cen : vis.map((p) => ({ d: p.depth, ld: Math.log(Math.max(p.depth, 1e-3)), w: p.alpha }));
    const ldArr = pool.map((p) => p.ld).sort((a, b) => a - b);
    const lo = quantileOfSorted(ldArr, 0.01);
    const hi = quantileOfSorted(ldArr, 0.98);

    let anchorDepth = 5;
    if (hi - lo < 1e-4) {
        anchorDepth = Math.exp(ldArr[ldArr.length >> 1]);
    } else {
        const nbins = 24;
        const hist = new Float64Array(nbins);
        const cnt = new Int32Array(nbins);
        let totalW = 0;
        const span = hi - lo;
        for (let i = 0; i < pool.length; i++) {
            const b = clamp(Math.floor(((pool[i].ld - lo) / span) * nbins), 0, nbins - 1);
            hist[b] += pool[i].w;
            cnt[b] += 1;
            totalW += pool[i].w;
        }
        const occ = new Uint8Array(nbins);
        for (let b = 0; b < nbins; b++) {
            occ[b] = (totalW > 0 ? hist[b] >= 0.004 * totalW : cnt[b] > 0) ? 1 : 0;
        }
        const clusters = [];
        let b = 0;
        while (b < nbins) {
            if (!occ[b]) { b++; continue; }
            const start = b;
            while (b < nbins && (occ[b] || (b + 1 < nbins && occ[b + 1]))) b++;
            const end = b;
            let cw = 0, cc = 0;
            for (let k = start; k < end; k++) { cw += hist[k]; cc += cnt[k]; }
            clusters.push({ start, end, cw, cc });
        }
        let chosen = null;
        for (let i = 0; i < clusters.length; i++) {
            if (totalW > 0 && clusters[i].cw >= 0.05 * totalW && clusters[i].cc >= 25) {
                chosen = clusters[i];
                break;
            }
        }
        if (!chosen && clusters.length) {
            chosen = clusters.reduce((best, c) => (c.cw > best.cw ? c : best), clusters[0]);
        }
        if (chosen) {
            const cLo = lo + (chosen.start / nbins) * span;
            const cHi = lo + (chosen.end / nbins) * span;
            const sub = pool.filter((p) => p.ld >= cLo && p.ld <= cHi);
            if (chosen.end - chosen.start > 6 && sub.length >= 24) {
                const subLd = sub.map((p) => p.ld).sort((a, b) => a - b);
                const sLo = subLd[0], sHi = subLd[subLd.length - 1];
                const sSpan = Math.max(1e-4, sHi - sLo);
                const sbins = 12;
                const sh = new Float64Array(sbins);
                for (let i = 0; i < sub.length; i++) {
                    const sb = clamp(Math.floor(((sub[i].ld - sLo) / sSpan) * sbins), 0, sbins - 1);
                    sh[sb] += sub[i].w;
                }
                const sm = new Float64Array(sbins);
                let maxS = 0;
                for (let i = 0; i < sbins; i++) {
                    sm[i] = 0.25 * (i > 0 ? sh[i - 1] : 0) + 0.5 * sh[i] + 0.25 * (i + 1 < sbins ? sh[i + 1] : 0);
                    if (sm[i] > maxS) maxS = sm[i];
                }
                let pk = 0;
                for (let i = 0; i < sbins; i++) if (sm[i] > sm[pk]) pk = i;
                for (let i = 0; i < sbins; i++) {
                    const l = i > 0 ? sm[i - 1] : -1;
                    const r = i + 1 < sbins ? sm[i + 1] : -1;
                    if (sm[i] >= l && sm[i] >= r && sm[i] >= 0.35 * maxS) {
                        pk = i;
                        break;
                    }
                }
                const pLo = sLo + (Math.max(0, pk - 2) / sbins) * sSpan;
                const pHi = sLo + (Math.min(sbins, pk + 3) / sbins) * sSpan;
                const inPk = sub.filter((p) => p.ld >= pLo && p.ld <= pHi);
                anchorDepth = weightedMedian(inPk.length ? inPk : sub);
            } else {
                anchorDepth = weightedMedian(sub.length ? sub : pool);
            }
        } else {
            anchorDepth = weightedMedian(pool);
        }
    }
    anchorDepth = clamp(anchorDepth, 0.5, 5000);

    const dCen = pool.map((p) => p.d).sort((a, b) => a - b);
    const dVis = vis.map((p) => p.depth); // already sorted ascending by depth in prepareVisible
    const q10 = quantileOfSorted(dCen, 0.10);
    const q20 = quantileOfSorted(dCen, 0.20);
    const q10Vis = quantileOfSorted(dVis, 0.10);
    const q50Vis = quantileOfSorted(dVis, 0.50);
    const q90 = quantileOfSorted(dVis, 0.90);
    const q20q10Jump = q20 / Math.max(q10, 1e-4);
    const q50q10Jump = q50Vis / Math.max(q10Vis, 1e-4);

    let anisoCount = 0;
    let lowAlphaCount = 0;
    for (let i = 0; i < vis.length; i++) {
        if (vis[i].ratio > 15) anisoCount++;
        if (vis[i].alpha < 0.05) lowAlphaCount++;
    }
    const anisoPct = (anisoCount / vis.length) * 100;
    const lowAlphaPct = (lowAlphaCount / vis.length) * 100;
    const tan = viewTans({ aspect: prepared.aspect, fov: basePose.fov, horizontalFov: prepared.horizontalFov });
    const fovMin = Math.min(2 * Math.atan(tan.tanH) / DEG, 2 * Math.atan(tan.tanV) / DEG);

    // Narrow portrait viewports clip lateral bokeh margins so q20 stays in FG; q50/q10 > 2.5 at close depth catches the macro gap cleanly.
    const isMacroFragile = (q20q10Jump > 1.8) || (anchorDepth < 8.0 && q50q10Jump > 2.5) || (anisoPct > 0.55 && fovMin < 12.0) || (lowAlphaPct > 4.0 && anchorDepth < 8.0);
    const isNearOcclusion = !isMacroFragile && anchorDepth < 8.0 && (q90 / Math.max(anchorDepth, 1e-4) > 2.5);

    if (isMacroFragile) {
        return {
            depth: anchorDepth,
            riskTier: 'high_macro_fragile',
            maxAngleDeg: 1.0,
            maxParallaxCap: 0.03,
            minKeptPct: 94.0,
            maxCropPct: 3.5,
            orbitBlend: 0.90,
            q20q10Jump,
            prepared
        };
    }
    if (isNearOcclusion) {
        return {
            depth: anchorDepth,
            riskTier: 'medium_near_occlusion',
            maxAngleDeg: 2.5,
            maxParallaxCap: 0.04,
            minKeptPct: 92.0,
            maxCropPct: 4.5,
            orbitBlend: 0.85,
            q20q10Jump,
            prepared
        };
    }
    return {
        depth: anchorDepth,
        riskTier: 'low_mid_far_landscape',
        maxAngleDeg: 5.5,
        maxParallaxCap: 0.06,
        minKeptPct: 90.0,
        maxCropPct: 6.0,
        orbitBlend: anchorDepth > 20 ? 0.55 : 0.70,
        q20q10Jump,
        prepared
    };
}

/**
 * Normalize angle-space direction (yawDir, pitchDir) and derive image-plane parallax unit vector (exImg, eyImg).
 * Note: +yaw translates camera +right (far-near shifts +u), whereas +pitch tilts camera +up and translates -up
 * (far-near shifts -v). Mapping image parallax direction to (yawDir, -pitchDir) keeps diagonal components additive.
 */
export function resolveDirectionSpec(options = {}) {
    if (Number.isFinite(options.yawDir) || Number.isFinite(options.pitchDir)) {
        const y0 = Number(options.yawDir) || 0;
        const p0 = Number(options.pitchDir) || 0;
        const n = Math.hypot(y0, p0);
        if (n > 1e-12) {
            const yawDir = y0 / n;
            const pitchDir = p0 / n;
            const axis = Math.abs(pitchDir) < 1e-9 ? 'horizontal' : (Math.abs(yawDir) < 1e-9 ? 'vertical' : 'diagonal');
            return { yawDir, pitchDir, exImg: yawDir, eyImg: -pitchDir, axis };
        }
    }
    const axis = options.axis === 'vertical' ? 'vertical' : (options.axis === 'diagonal' ? 'diagonal' : 'horizontal');
    const sign = options.sign === -1 ? -1 : 1;
    if (axis === 'vertical') return { yawDir: 0, pitchDir: sign, exImg: 0, eyImg: -sign, axis: 'vertical' };
    if (axis === 'diagonal') {
        const sy = options.signV === -1 ? -1 : sign;
        return {
            yawDir: sign * INV_SQRT2,
            pitchDir: sy * INV_SQRT2,
            exImg: sign * INV_SQRT2,
            eyImg: -sy * INV_SQRT2,
            axis: 'diagonal'
        };
    }
    return { yawDir: sign, pitchDir: 0, exImg: sign, eyImg: 0, axis: 'horizontal' };
}

export function measurePoseRobust(basePose, prepared, pose, specOrAxis = 'horizontal') {
    const spec = typeof specOrAxis === 'string'
        ? resolveDirectionSpec({ axis: specOrAxis, sign: 1 })
        : specOrAxis;
    const { visible, layerSize, aspect, horizontalFov } = prepared;
    const tan = viewTans({ aspect, fov: pose.fov, horizontalFov });
    const f = forwardVec(pose.angles);
    const r = rightVec(pose.angles);
    const u = upVec(f, r);
    const px = pose.position.x;
    const py = pose.position.y;
    const pz = pose.position.z;
    const nearDisp = [];
    const farDisp = [];
    const nearU = [];
    const nearV = [];
    const farU = [];
    const farV = [];
    let inFrame = 0;

    for (let i = 0; i < visible.length; i++) {
        const p = visible[i];
        const dx = p.x - px;
        const dy = p.y - py;
        const dz = p.z - pz;
        const depth = dx * f[0] + dy * f[1] + dz * f[2];
        if (!(depth > 1e-4)) continue;
        const uu = (dx * r[0] + dy * r[1] + dz * r[2]) / (depth * tan.tanH);
        const vv = (dx * u[0] + dy * u[1] + dz * u[2]) / (depth * tan.tanV);
        if (uu < -1 || uu > 1 || vv < -1 || vv > 1) continue;
        inFrame++;
        const du = (uu - p.u) * 0.5;
        const dv = (vv - p.v) * 0.5;
        const disp = du * spec.exImg + dv * spec.eyImg;
        if (i < layerSize) {
            nearDisp.push(disp);
            nearU.push(du);
            nearV.push(dv);
        } else if (i >= visible.length - layerSize) {
            farDisp.push(disp);
            farU.push(du);
            farV.push(dv);
        }
    }

    const keptPct = (inFrame / visible.length) * 100;
    const cropEstPct = 100 - keptPct;
    if (nearDisp.length < 12 || farDisp.length < 12) {
        return {
            valid: false,
            axis: spec.axis,
            parallax: 0,
            signedParallax: 0,
            ndcNorm: 0,
            duLayer: 0,
            dvLayer: 0,
            keptPct,
            cropEstPct,
            nearCount: nearDisp.length,
            farCount: farDisp.length
        };
    }
    const nearMedian = medianOf(nearDisp);
    const farMedian = medianOf(farDisp);
    const signedParallax = farMedian - nearMedian;
    const duLayer = medianOf(farU) - medianOf(nearU);
    const dvLayer = medianOf(farV) - medianOf(nearV);
    const ndcNorm = Math.hypot(duLayer, dvLayer);
    return {
        valid: true,
        axis: spec.axis,
        parallax: Math.abs(signedParallax),
        signedParallax,
        ndcNorm,
        duLayer,
        dvLayer,
        nearMedian,
        farMedian,
        keptPct,
        cropEstPct,
        visibleCount: inFrame,
        sampleCount: prepared.count,
        nearCount: nearDisp.length,
        farCount: farDisp.length
    };
}

export function measureParallax(basePose, view, samples, yawDeg, pitchDeg = 0, axis = 'horizontal', anchorDepth) {
    const prepared = prepareVisible(basePose, view, samples);
    if (!prepared) return null;
    const pose = orbitPoseAroundAnchor(basePose, yawDeg, pitchDeg, anchorDepth);
    return measurePoseRobust(basePose, prepared, pose, axis);
}

/**
 * Continuous monotonic low-angle solver with bidirectional robust visibility,
 * crop guard, arbitrary 2D direction support, and intermediate-frame validation.
 */
export function solveTrajectoryParallax(basePose, view, samples, targetParallax, options = {}) {
    const spec = resolveDirectionSpec(options);
    const traj = options.trajectory || 'T4';
    const anchorInfo = options.anchorInfo || estimateAdaptiveAnchor(basePose, view, samples, options.extras || null);
    const prepared = anchorInfo.prepared || prepareVisible(basePose, view, samples, options.extras || null);
    if (!prepared) return null;

    const maxS = options.maxAngleDeg !== undefined ? options.maxAngleDeg : anchorInfo.maxAngleDeg;
    const minKeptPct = options.minKeptPct !== undefined ? options.minKeptPct : anchorInfo.minKeptPct;
    const maxCropPct = options.maxCropPct !== undefined ? options.maxCropPct : anchorInfo.maxCropPct;
    const orbitBlend = options.orbitBlend !== undefined ? options.orbitBlend : anchorInfo.orbitBlend;
    const maxCap = options.maxParallaxCap !== undefined ? options.maxParallaxCap : anchorInfo.maxParallaxCap;
    const cappedTarget = Math.min(targetParallax, maxCap);
    const overCapRequested = targetParallax > maxCap + 1e-9;

    const makePose = (s) => {
        const yawS = spec.yawDir * s;
        const pitchS = spec.pitchDir * s;
        if (traj === 'T0') return orbitPoseAroundAnchor(basePose, yawS, pitchS, basePose.distance);
        if (traj === 'T1') return orbitPoseAroundAnchor(basePose, yawS, pitchS, anchorInfo.depth);
        return buildHybridTrajectoryPose(basePose, yawS, pitchS, anchorInfo.depth, orbitBlend);
    };

    const isSafe = (m) => m && m.valid && m.keptPct >= minKeptPct && m.cropEstPct <= maxCropPct;

    const grid = [0];
    let c = 0.02;
    while (c < maxS) { grid.push(c); c *= 1.25; }
    grid.push(maxS);

    let prevS = 0;
    let prevP = 0;
    let prevM = measurePoseRobust(basePose, prepared, basePose, spec);
    let stopReason = 'max_s';
    let bracket = null;

    for (let i = 1; i < grid.length; i++) {
        const s = grid[i];
        const m = measurePoseRobust(basePose, prepared, makePose(s), spec);
        if (!isSafe(m)) {
            stopReason = 'visibility_or_crop_guard';
            break;
        }
        if (m.parallax + 1e-6 < prevP) {
            stopReason = 'non_monotonic_drop';
            break;
        }
        if (m.parallax >= cappedTarget) {
            bracket = [prevS, s];
            stopReason = 'target_reached';
            break;
        }
        prevS = s;
        prevP = m.parallax;
        prevM = m;
    }

    let finalS = prevS;
    let finalM = prevM;
    if (bracket) {
        let lo = bracket[0], hi = bracket[1];
        for (let i = 0; i < 22; i++) {
            const mid = 0.5 * (lo + hi);
            const mm = measurePoseRobust(basePose, prepared, makePose(mid), spec);
            if (!isSafe(mm)) {
                hi = mid;
                continue;
            }
            if (mm.parallax < cappedTarget) lo = mid;
            else hi = mid;
        }
        finalS = 0.5 * (lo + hi);
        finalM = measurePoseRobust(basePose, prepared, makePose(finalS), spec);
        if (!isSafe(finalM)) {
            finalS = prevS;
            finalM = prevM;
            stopReason = 'visibility_or_crop_guard';
        }
    }

    // Validate interpolated intermediate frames [0.25, 0.5, 0.75, 1.0] stay safe & monotonic
    let interpSafe = true;
    for (const frac of [0.25, 0.5, 0.75, 1.0]) {
        const mi = measurePoseRobust(basePose, prepared, makePose(finalS * frac), spec);
        if (!isSafe(mi)) {
            interpSafe = false;
            break;
        }
    }
    if (!interpSafe && finalS > 0) {
        let safeScale = 0;
        for (let k = 1; k <= 20; k++) {
            const cand = finalS * (k / 20);
            const mi = measurePoseRobust(basePose, prepared, makePose(cand), spec);
            if (isSafe(mi)) safeScale = cand;
            else break;
        }
        finalS = safeScale;
        finalM = measurePoseRobust(basePose, prepared, makePose(finalS), spec);
        stopReason = 'intermediate_guard';
    }

    const finalPose = makePose(finalS);
    const translationM = Math.hypot(
        finalPose.position.x - basePose.position.x,
        finalPose.position.y - basePose.position.y,
        finalPose.position.z - basePose.position.z
    );
    const yawDeg = spec.yawDir * finalS;
    const pitchDeg = spec.pitchDir * finalS;
    const achieved = finalM ? finalM.parallax : 0;
    const targetMet = !!(finalM && finalM.valid && Math.abs(achieved - targetParallax) <= 0.05 * targetParallax);

    return {
        axis: spec.axis,
        yawDir: spec.yawDir,
        pitchDir: spec.pitchDir,
        sign: spec.axis === 'vertical' ? (spec.pitchDir >= 0 ? 1 : -1) : (spec.yawDir >= 0 ? 1 : -1),
        trajectory: traj,
        amplitudeDeg: finalS,
        yawDeg,
        pitchDeg,
        effectiveRotDeg: traj === 'T4' || traj === 'T3' ? finalS * orbitBlend : finalS,
        translationM,
        pose: finalPose,
        requestedParallax: targetParallax,
        targetParallax,
        maxParallaxCap: maxCap,
        cappedTarget,
        overCapRequested,
        achievedParallax: achieved,
        ndcNorm: finalM ? finalM.ndcNorm : 0,
        targetMet,
        clamped: !bracket || overCapRequested || !targetMet,
        stopReason,
        keptPct: finalM ? finalM.keptPct : 0,
        cropEstPct: finalM ? finalM.cropEstPct : 100,
        anchorDepth: anchorInfo.depth,
        riskTier: anchorInfo.riskTier,
        orbitBlend,
        metric: spec.axis === 'vertical'
            ? 'robust-near-far-median/height'
            : (spec.axis === 'diagonal' ? 'robust-near-far-median/ndc-proj' : 'robust-near-far-median/width'),
        peakMeasure: finalM
    };
}

export function solveAutoAmplitude(basePose, view, samples, targetParallax, options = {}) {
    const anchorInfo = options.anchorInfo || estimateAdaptiveAnchor(basePose, view, samples, options.extras || null);
    const pos = solveTrajectoryParallax(basePose, view, samples, targetParallax, { ...options, sign: 1, axis: 'horizontal', anchorInfo });
    const neg = solveTrajectoryParallax(basePose, view, samples, targetParallax, { ...options, sign: -1, axis: 'horizontal', anchorInfo });
    if (!pos || !neg) return null;
    const minAmp = Math.min(pos.amplitudeDeg, neg.amplitudeDeg);
    return {
        ...pos,
        amplitudeDeg: minAmp,
        amplitudePosDeg: pos.amplitudeDeg,
        amplitudeNegDeg: neg.amplitudeDeg,
        clamped: pos.clamped || neg.clamped,
    };
}

function lerp(a, b, t) {
    return a + (b - a) * t;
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
        this.sampleExtras = options.sampleExtras || null;
        this.preset = AUTO_PRESETS.includes(options.preset) ? options.preset : 'natural';
        this.trajectoryMode = options.trajectoryMode || 'T4';
        this.manualSoftGuard = !!options.manualSoftGuard;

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

        this.anchorInfo = null;
        this.anchorDepthApplied = this.basePose.distance;
        this.anchorBlend = null;
        this.orbitBlendApplied = 0.70;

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

    setManualSoftGuard(enabled) {
        this.manualSoftGuard = !!enabled;
        if (this.manualSoftGuard) this._applyManualSoftGuard();
    }

    _applyManualSoftGuard() {
        if (!this.manualSoftGuard) return;
        const maxRot = this.anchorInfo ? Math.max(4.0, this.anchorInfo.maxAngleDeg * 3.0) : 12.0;
        const dYaw = wrapAngleDeg(this.basePose.angles.y - this.initialPose.angles.y);
        const dPitch = this.basePose.angles.x - this.initialPose.angles.x;
        this.basePose.angles.y = this.initialPose.angles.y + clamp(dYaw, -maxRot, maxRot);
        this.basePose.angles.x = clamp(this.initialPose.angles.x + clamp(dPitch, -maxRot, maxRot), -MAX_PITCH, MAX_PITCH);

        const dRef = clamp(this.anchorDepthApplied || this.basePose.distance || 5, 0.5, 5000);
        const f0 = forwardVec(this.initialPose.angles);
        const r0 = rightVec(this.initialPose.angles);
        const u0 = upVec(f0, r0);
        const dx = this.basePose.position.x - this.initialPose.position.x;
        const dy = this.basePose.position.y - this.initialPose.position.y;
        const dz = this.basePose.position.z - this.initialPose.position.z;
        const lx = dx * r0[0] + dy * r0[1] + dz * r0[2];
        const ly = dx * u0[0] + dy * u0[1] + dz * u0[2];
        const lz = dx * f0[0] + dy * f0[1] + dz * f0[2];
        const maxLat = dRef * Math.sin(Math.min(8.0, maxRot) * DEG);
        const maxFwd = dRef * 0.25;
        const clx = clamp(lx, -maxLat, maxLat);
        const cly = clamp(ly, -maxLat, maxLat);
        const clz = clamp(lz, -maxFwd, maxFwd * 0.5);
        this.basePose.position.x = this.initialPose.position.x + r0[0] * clx + u0[0] * cly + f0[0] * clz;
        this.basePose.position.y = this.initialPose.position.y + r0[1] * clx + u0[1] * cly + f0[1] * clz;
        this.basePose.position.z = this.initialPose.position.z + r0[2] * clx + u0[2] * cly + f0[2] * clz;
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
        this.autoAmpBlend = { from: this.autoAmpApplied, to: deg, t: 0, duration: AUTO_AMPLITUDE_BLEND_SEC };
    }

    _setAnchorTarget(depth, orbitBlend) {
        this.orbitBlendApplied = orbitBlend;
        if (!Number.isFinite(depth) || depth <= 0) return;
        const motionActive = (this.autoIntensity > 1e-4 && Math.abs(this.autoThetaDeg) > 1e-4) || this.gyroIntensity > 1e-4;
        if (!motionActive || Math.abs(this.anchorDepthApplied - depth) < 1e-6) {
            this.anchorDepthApplied = depth;
            this.anchorBlend = null;
            return;
        }
        this.anchorBlend = { from: this.anchorDepthApplied, to: depth, t: 0, duration: ANCHOR_BLEND_SEC };
    }

    _recalculateCalibration() {
        const target = AUTO_TARGET_PARALLAX[this.preset];
        const view = { aspect: this.aspect, horizontalFov: this.horizontalFov };
        let calibration = null;
        if (this.samples) {
            this.anchorInfo = estimateAdaptiveAnchor(this.basePose, view, this.samples, this.sampleExtras);
            this._setAnchorTarget(this.anchorInfo.depth, this.anchorInfo.orbitBlend);
            const solved = solveAutoAmplitude(this.basePose, view, this.samples, target, {
                anchorInfo: this.anchorInfo,
                trajectory: this.trajectoryMode,
                extras: this.sampleExtras
            });
            if (solved) {
                calibration = {
                    source: 'ply',
                    preset: this.preset,
                    trajectory: this.trajectoryMode,
                    riskTier: solved.riskTier,
                    anchorDepth: solved.anchorDepth,
                    orbitBlend: solved.orbitBlend,
                    targetParallax: target,
                    cappedTarget: solved.cappedTarget,
                    overCapRequested: solved.overCapRequested,
                    amplitudeDeg: solved.amplitudeDeg,
                    amplitudePosDeg: solved.amplitudePosDeg,
                    amplitudeNegDeg: solved.amplitudeNegDeg,
                    achievedParallax: solved.achievedParallax,
                    clamped: solved.clamped,
                    stopReason: solved.stopReason,
                    keptPct: solved.keptPct,
                    cropEstPct: solved.cropEstPct,
                    sampleCount: this.samples.length / 3,
                    visibleCount: solved.peakMeasure ? solved.peakMeasure.visibleCount : 0,
                    metric: solved.metric,
                    peakMeasure: solved.peakMeasure
                };
            }
        }
        if (!calibration) {
            calibration = {
                source: 'fallback',
                preset: this.preset,
                trajectory: this.trajectoryMode,
                riskTier: 'fallback',
                anchorDepth: this.basePose.distance,
                orbitBlend: 0.75,
                targetParallax: target,
                cappedTarget: target,
                overCapRequested: false,
                amplitudeDeg: AUTO_FALLBACK_AMPLITUDE_DEG[this.preset],
                achievedParallax: null,
                clamped: false,
                stopReason: 'fallback',
                sampleCount: this.samples ? Math.floor(this.samples.length / 3) : 0,
                visibleCount: 0,
                metric: 'fallback-fixed-amplitude',
                peakMeasure: null
            };
        }
        this.calibration = calibration;
        this._setAmplitudeTarget(calibration.amplitudeDeg);
        this.calibrationDirty = false;
    }

    _recalculateGyroCalibration() {
        const view = { aspect: this.aspect, horizontalFov: this.horizontalFov };
        const T = GYRO_TARGET_PARALLAX;
        const diagTarget = Math.hypot(T.horizontal, T.vertical);
        let calibration = null;
        if (this.samples) {
            const anchorInfo = this.anchorInfo || estimateAdaptiveAnchor(this.basePose, view, this.samples, this.sampleExtras);
            const gyroMaxAngle = Math.min(GYRO_CAMERA_LIMIT_DEG, anchorInfo.maxAngleDeg);
            const opts = (extra) => ({ trajectory: this.trajectoryMode, anchorInfo, maxAngleDeg: gyroMaxAngle, ...extra });
            const hPos = solveTrajectoryParallax(this.basePose, view, this.samples, T.horizontal, opts({ axis: 'horizontal', sign: 1 }));
            const hNeg = solveTrajectoryParallax(this.basePose, view, this.samples, T.horizontal, opts({ axis: 'horizontal', sign: -1 }));
            const vPos = solveTrajectoryParallax(this.basePose, view, this.samples, T.vertical, opts({ axis: 'vertical', sign: 1 }));
            const vNeg = solveTrajectoryParallax(this.basePose, view, this.samples, T.vertical, opts({ axis: 'vertical', sign: -1 }));
            const dUR = solveTrajectoryParallax(this.basePose, view, this.samples, diagTarget, opts({ yawDir: INV_SQRT2, pitchDir: INV_SQRT2 }));
            const dUL = solveTrajectoryParallax(this.basePose, view, this.samples, diagTarget, opts({ yawDir: -INV_SQRT2, pitchDir: INV_SQRT2 }));
            const dDR = solveTrajectoryParallax(this.basePose, view, this.samples, diagTarget, opts({ yawDir: INV_SQRT2, pitchDir: -INV_SQRT2 }));
            const dDL = solveTrajectoryParallax(this.basePose, view, this.samples, diagTarget, opts({ yawDir: -INV_SQRT2, pitchDir: -INV_SQRT2 }));

            if (hPos && hNeg && vPos && vNeg && dUR && dUL && dDR && dDL) {
                calibration = {
                    source: 'ply',
                    preset: this.preset,
                    riskTier: anchorInfo.riskTier,
                    anchorDepth: anchorInfo.depth,
                    maxParallaxCap: anchorInfo.maxParallaxCap,
                    gyroMaxAngleDeg: gyroMaxAngle,
                    targetParallax: { ...T, diagonal: diagTarget },
                    sampleCount: Math.floor(this.samples.length / 3),
                    metric: hPos.metric,
                    horizontal: { ...hPos, amplitudePosDeg: hPos.amplitudeDeg, amplitudeNegDeg: hNeg.amplitudeDeg },
                    vertical: { ...vPos, amplitudePosDeg: vPos.amplitudeDeg, amplitudeNegDeg: vNeg.amplitudeDeg },
                    diagonals: {
                        ur: dUR.amplitudeDeg,
                        ul: dUL.amplitudeDeg,
                        dr: dDR.amplitudeDeg,
                        dl: dDL.amplitudeDeg,
                        details: { ur: dUR, ul: dUL, dr: dDR, dl: dDL }
                    }
                };
            }
        }
        if (!calibration) {
            const dFb = Math.hypot(GYRO_FALLBACK_AMPLITUDE_DEG.horizontal, GYRO_FALLBACK_AMPLITUDE_DEG.vertical);
            calibration = {
                source: 'fallback',
                preset: this.preset,
                riskTier: 'fallback',
                anchorDepth: this.basePose.distance,
                targetParallax: { ...T, diagonal: diagTarget },
                sampleCount: this.samples ? Math.floor(this.samples.length / 3) : 0,
                metric: 'fallback-fixed-amplitude',
                horizontal: {
                    axis: 'horizontal', amplitudeDeg: GYRO_FALLBACK_AMPLITUDE_DEG.horizontal,
                    amplitudePosDeg: GYRO_FALLBACK_AMPLITUDE_DEG.horizontal, amplitudeNegDeg: GYRO_FALLBACK_AMPLITUDE_DEG.horizontal,
                    targetParallax: T.horizontal, achievedParallax: null, clamped: false, metric: 'fallback-fixed-amplitude', peakMeasure: null
                },
                vertical: {
                    axis: 'vertical', amplitudeDeg: GYRO_FALLBACK_AMPLITUDE_DEG.vertical,
                    amplitudePosDeg: GYRO_FALLBACK_AMPLITUDE_DEG.vertical, amplitudeNegDeg: GYRO_FALLBACK_AMPLITUDE_DEG.vertical,
                    targetParallax: T.vertical, achievedParallax: null, clamped: false, metric: 'fallback-fixed-amplitude', peakMeasure: null
                },
                diagonals: { ur: dFb, ul: dFb, dr: dFb, dl: dFb }
            };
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

    setSamples(samples, extras = null) {
        this.samples = samples || null;
        this.sampleExtras = extras || null;
        this.anchorInfo = null;
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
        this._refreshViewIfIdle();
    }

    setPreset(name) {
        if (!AUTO_PRESETS.includes(name) || name === this.preset) return;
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

    setTouchActive(active) { this.touchActive = !!active; this._syncInteraction(); }
    setWheelActive(active) { this.wheelActive = !!active; this._syncInteraction(); }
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
        this.rawSample = { yawTilt: -ub * sin + ug * cos, pitchTilt: ub * cos + ug * sin, screenAngle: angle };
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
        this.recenterState = { active: true, elapsed: 0, from: clonePose(this.basePose) };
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
        this._applyManualSoftGuard();
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
    }

    panByPixels(dx, dy, viewportHeight) {
        if (this.recenterState.active) this.cancelRecenter();
        const height = Math.max(1, Number(viewportHeight) || 1);
        const fov = this.basePose.fov > 0 ? this.basePose.fov : 50;
        const tan = viewTans({ aspect: this.aspect, fov, horizontalFov: this.horizontalFov });
        const upp = 2 * Math.max(MIN_DIST, this.basePose.distance) * tan.tanV / height;
        const f = forwardVec(this.basePose.angles);
        const r = rightVec(this.basePose.angles);
        const u = upVec(f, r);
        this.basePose.position.x += (-r[0] * dx + u[0] * dy) * upp;
        this.basePose.position.y += (-r[1] * dx + u[1] * dy) * upp;
        this.basePose.position.z += (-r[2] * dx + u[2] * dy) * upp;
        this._applyManualSoftGuard();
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
        this._applyManualSoftGuard();
        this.calibrationDirty = true;
        this.gyroCalibrationDirty = true;
    }

    _moveBase(step) {
        const f = forwardVec(this.basePose.angles);
        const r = rightVec(this.basePose.angles);
        const baseSpeed = this.manualSoftGuard
            ? clamp(Math.min(this.basePose.distance, this.anchorDepthApplied || this.basePose.distance) * 0.35, 0.25, 8)
            : clamp(Math.abs(this.basePose.distance) * 0.55, 0.4, 18);
        const speed = baseSpeed * step;
        const fwd = -this.joyY;
        const strafe = this.joyX;
        this.basePose.position.x += (f[0] * fwd + r[0] * strafe) * speed;
        this.basePose.position.y += (f[1] * fwd) * speed;
        this.basePose.position.z += (f[2] * fwd + r[2] * strafe) * speed;
        this._applyManualSoftGuard();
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
        if (wanted) this.gyroIntensity = Math.min(1, this.gyroIntensity + step / GYRO_RESUME_RAMP_SEC);
        else this.gyroIntensity = Math.max(0, this.gyroIntensity - step / GYRO_PAUSE_RAMP_SEC);
    }

    _polarGyroRadius(ny, np) {
        const cal = this.gyroCalibration;
        const r = Math.hypot(ny, np);
        if (!(r > 1e-12)) return 0;
        if (!cal || this.gyroMotionMode !== 'orbit') return GYRO_CAMERA_LIMIT_DEG;

        const rH = Math.max(0, ny >= 0
            ? (cal.horizontal.amplitudePosDeg ?? cal.horizontal.amplitudeDeg)
            : (cal.horizontal.amplitudeNegDeg ?? cal.horizontal.amplitudeDeg));
        const rV = Math.max(0, np >= 0
            ? (cal.vertical.amplitudePosDeg ?? cal.vertical.amplitudeDeg)
            : (cal.vertical.amplitudeNegDeg ?? cal.vertical.amplitudeDeg));
        const qKey = ny >= 0 ? (np >= 0 ? 'ur' : 'dr') : (np >= 0 ? 'ul' : 'dl');
        const diags = cal.diagonals;
        const rD = diags && Number.isFinite(diags[qKey]) ? Math.max(0, diags[qKey]) : Math.min(rH, rV);

        const phi = Math.atan2(Math.abs(np), Math.abs(ny)); // [0, pi/2]
        const quarter = Math.PI * 0.25;
        if (phi <= quarter) {
            return lerp(rH, rD, smoothstep01(phi / quarter));
        }
        return lerp(rD, rV, smoothstep01((phi - quarter) / quarter));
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
            let ny = clamp(dy / denom, -1, 1);
            let np = clamp(dp / denom, -1, 1);
            let rad = Math.hypot(ny, np);
            if (rad > 1) {
                ny /= rad;
                np /= rad;
                rad = 1;
            }
            if (rad > 1e-12) {
                if (mode === 'orbit' && this.gyroCalibration) {
                    const maxRadDeg = this._polarGyroRadius(ny, np);
                    yaw = (ny / rad) * rad * maxRadDeg * env;
                    pitch = (np / rad) * rad * maxRadDeg * env;
                } else {
                    yaw = ny * GYRO_CAMERA_LIMIT_DEG * env;
                    pitch = np * GYRO_CAMERA_LIMIT_DEG * env;
                }
            }
        }
        this.gyroOut.yaw = yaw;
        this.gyroOut.pitch = pitch;
        this.gyroOut.mode = mode;
        if (mode === 'orbit' && (Math.abs(yaw) > 1e-12 || Math.abs(pitch) > 1e-12)) {
            const gp = this.trajectoryMode === 'T4' || this.trajectoryMode === 'T3'
                ? buildHybridTrajectoryPose(this.basePose, yaw, pitch, this.anchorDepthApplied, this.orbitBlendApplied)
                : orbitPoseAroundAnchor(this.basePose, yaw, pitch, this.anchorDepthApplied);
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
        const applyMotion = (y, p) => {
            if (Math.abs(y) <= 1e-12 && Math.abs(p) <= 1e-12) return clonePose(this.basePose);
            if (this.trajectoryMode === 'T4' || this.trajectoryMode === 'T3') {
                return buildHybridTrajectoryPose(this.basePose, y, p, this.anchorDepthApplied, this.orbitBlendApplied);
            }
            if (this.trajectoryMode === 'T1') {
                return orbitPoseAroundAnchor(this.basePose, y, p, this.anchorDepthApplied);
            }
            return orbitPoseAroundAnchor(this.basePose, y, p, this.basePose.distance);
        };

        if (gyro.mode === 'orbit') {
            return applyMotion(theta + gyro.yaw, gyro.pitch);
        }
        const pose = applyMotion(theta, 0);
        if (hasGyro) {
            pose.angles.y += gyro.yaw;
            pose.angles.x = clamp(pose.angles.x + gyro.pitch, -MAX_PITCH, MAX_PITCH);
        }
        return pose;
    }

    update(dt) {
        const step = clamp(Number(dt) || 0, 0, MAX_STEP_SEC);
        if (this.background || step <= 0) return this.currentPose;

        if (this.recenterState.active) {
            const rs = this.recenterState;
            rs.elapsed += step;
            const k = Math.min(1, rs.elapsed / RECENTER_DURATION_SEC);
            this._lerpBase(rs.from, this.initialPose, smoothstep01(k));
            if (k >= 1) this._finishRecenter();
        }
        if (this.joystickActive && !this.recenterState.active) {
            this._moveBase(step);
            this.calibrationDirty = true;
            this.gyroCalibrationDirty = true;
        }
        if (this.autoAmpBlend) {
            const blend = this.autoAmpBlend;
            blend.t += step;
            const k = Math.min(1, blend.t / blend.duration);
            this.autoAmpApplied = lerp(blend.from, blend.to, smoothstep01(k));
            if (k >= 1) { this.autoAmpApplied = blend.to; this.autoAmpBlend = null; }
        }
        if (this.anchorBlend) {
            const ab = this.anchorBlend;
            ab.t += step;
            const k = Math.min(1, ab.t / ab.duration);
            this.anchorDepthApplied = lerp(ab.from, ab.to, smoothstep01(k));
            if (k >= 1) { this.anchorDepthApplied = ab.to; this.anchorBlend = null; }
        }
        if (!this.interacting && !this.recenterState.active) {
            if (this.calibrationDirty) this._recalculateCalibration();
            if (this.gyroCalibrationDirty) this._recalculateGyroCalibration();
        }

        const autoWanted = this.autoEnabled && !this.gyroEnabled && !this.background &&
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
            this.autoIdleTimer = 0;
        }

        this._updateGyro(step);
        this.currentPose = this._computeOutput();
        return this.currentPose;
    }

    getState() {
        const baseFocus = focusPoint(this.basePose);
        const adaptiveFocus = focusPoint(this.basePose, this.anchorDepthApplied);
        const initialFocus = focusPoint(this.initialPose);
        const wrap = wrapAngleDeg(this.basePose.angles.y - this.initialPose.angles.y);
        return {
            mode: this.gyroEnabled ? 'gyro' : (this.autoEnabled ? 'auto' : 'manual'),
            trajectoryMode: this.trajectoryMode,
            manualSoftGuard: this.manualSoftGuard,
            autoEnabled: this.autoEnabled,
            gyroEnabled: this.gyroEnabled,
            preset: this.preset,
            targetParallax: AUTO_TARGET_PARALLAX[this.preset],
            initialPose: clonePose(this.initialPose),
            basePose: clonePose(this.basePose),
            currentPose: clonePose(this.currentPose),
            anchor: baseFocus,
            adaptiveAnchor: adaptiveFocus,
            anchorDepthApplied: this.anchorDepthApplied,
            initialAnchor: initialFocus,
            auto: {
                clockSec: this.autoClock,
                periodSec: AUTO_PERIOD_SEC,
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
                intensity: this.gyroIntensity,
                env: smoothstep01(this.gyroIntensity),
                out: { ...this.gyroOut },
                motionMode: this.gyroMotionMode,
                positionDelta: this.gyroPositionDelta,
                calibration: this.gyroCalibration
            },
            recenter: { active: this.recenterState.active, elapsed: this.recenterState.elapsed },
            interacting: this.interacting,
            background: this.background,
            pathLimits: {
                auto: 'solver_clamped',
                gyroOrbit: 'solver_clamped_polar_8dir',
                gyroRotate: 'fixed_angle_3deg_unbounded_crop',
                manualDragPanZoom: this.manualSoftGuard ? 'soft_guard_bounded' : 'unclamped',
                fixedJoystick: this.manualSoftGuard ? 'soft_guard_bounded' : 'unclamped'
            },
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
            view: { aspect: this.aspect, horizontalFov: this.horizontalFov, fov: this.basePose.fov }
        };
    }

    writeToCamera(camera) {
        writePoseToCamera(this.currentPose, camera);
    }
}
