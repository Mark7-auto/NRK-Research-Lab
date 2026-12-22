/**
 * Step 2: Run C-04B.1 JS VirtualCamera solver (solveTrajectoryParallax + estimateAdaptiveAnchor)
 * across all 5 samples x viewports x 8 directions x targets + over-cap + intermediate frame checks.
 * Outputs exact JS poses to drive Step 3 WebGL rendering and Step 2b Python alignment checks.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
    buildHybridTrajectoryPose,
    estimateAdaptiveAnchor,
    measurePoseRobust,
    orbitPoseAroundAnchor,
    resolveDirectionSpec,
    solveTrajectoryParallax,
} from '../src/virtual-camera.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const expDir = path.resolve(here, '..');
const dataDir = path.join(expDir, 'data');

const samplesPayload = JSON.parse(fs.readFileSync(path.join(dataDir, 'c04b1_samples_for_js.json'), 'utf8'));

const VIEWPORTS = {
    oppo_360x792: { width: 360, height: 792, hf: false },
    mobile_412x915: { width: 412, height: 915, hf: false },
    mobile_800x360: { width: 800, height: 360, hf: true },
    desktop_1264x805: { width: 1264, height: 805, hf: true },
};

const INV_SQRT2 = Math.SQRT1_2;
const ALL_8_DIRS = [
    { name: 'h_right', yawDir: 1, pitchDir: 0, axisMode: 'horizontal' },
    { name: 'h_left', yawDir: -1, pitchDir: 0, axisMode: 'horizontal' },
    { name: 'v_up', yawDir: 0, pitchDir: 1, axisMode: 'vertical' },
    { name: 'v_down', yawDir: 0, pitchDir: -1, axisMode: 'vertical' },
    { name: 'diag_ur', yawDir: INV_SQRT2, pitchDir: INV_SQRT2, axisMode: 'diagonal' },
    { name: 'diag_ul', yawDir: -INV_SQRT2, pitchDir: INV_SQRT2, axisMode: 'diagonal' },
    { name: 'diag_dr', yawDir: INV_SQRT2, pitchDir: -INV_SQRT2, axisMode: 'diagonal' },
    { name: 'diag_dl', yawDir: -INV_SQRT2, pitchDir: -INV_SQRT2, axisMode: 'diagonal' },
];

const ALL_RECORDS = [];
const RENDER_PLAN = {
    oppo_360x792: {},
    mobile_412x915: {},
    mobile_800x360: {},
    desktop_1264x805_spot: {},
};

function makePose(fov) {
    return {
        position: { x: 0, y: 0, z: 0 },
        angles: { x: 0, y: -180, z: 0 },
        distance: 5,
        fov,
    };
}

function checkIntermediateFrames(basePose, sol, anchorInfo) {
    const spec = resolveDirectionSpec({ yawDir: sol.yawDir, pitchDir: sol.pitchDir });
    let minKept = 100;
    let maxCrop = 0;
    let prevP = -1e-9;
    let monotonicOk = true;
    const frames = [];
    for (const frac of [0.25, 0.5, 0.75, 1.0]) {
        const s = sol.amplitudeDeg * frac;
        const yawS = sol.yawDir * s;
        const pitchS = sol.pitchDir * s;
        const p = sol.trajectory === 'T0'
            ? orbitPoseAroundAnchor(basePose, yawS, pitchS, basePose.distance)
            : buildHybridTrajectoryPose(basePose, yawS, pitchS, sol.anchorDepth, sol.orbitBlend);
        const m = measurePoseRobust(basePose, anchorInfo.prepared, p, spec);
        if (!m.valid || m.parallax + 1e-6 < prevP) monotonicOk = false;
        prevP = m.parallax;
        if (m.keptPct < minKept) minKept = m.keptPct;
        if (m.cropEstPct > maxCrop) maxCrop = m.cropEstPct;
        frames.push({ frac, parallax: m.parallax, keptPct: m.keptPct, cropEstPct: m.cropEstPct });
    }
    return { monotonicOk, minKept, maxCrop, frames };
}

function solveAndRecord(sampleKey, vpKey, vpCfg, base, pts, extras, anchorInfo, d, target, regime, traj, opts) {
    const view = { aspect: vpCfg.width / vpCfg.height, horizontalFov: vpCfg.hf };
    const sol = solveTrajectoryParallax(base, view, pts, target, {
        yawDir: d.yawDir,
        pitchDir: d.pitchDir,
        trajectory: traj,
        anchorInfo,
        extras,
        ...opts,
    });
    const interp = checkIntermediateFrames(base, sol, anchorInfo);
    const isOverCap = target > anchorInfo.maxParallaxCap + 1e-9;
    const rec = {
        sample: sampleKey,
        viewport: vpKey,
        width: vpCfg.width,
        height: vpCfg.height,
        aspect: vpCfg.width / vpCfg.height,
        horizontalFov: vpCfg.hf,
        fov: base.fov,
        regime,
        trajectory: traj,
        direction: d.name,
        axisMode: d.axisMode,
        yawDir: d.yawDir,
        pitchDir: d.pitchDir,
        riskTier: anchorInfo.riskTier,
        anchorDepth: anchorInfo.depth,
        maxAngleDegCap: opts.maxAngleDeg !== undefined ? opts.maxAngleDeg : anchorInfo.maxAngleDeg,
        maxParallaxCap: opts.maxParallaxCap !== undefined ? opts.maxParallaxCap : anchorInfo.maxParallaxCap,
        requestedParallax: target,
        cappedParallax: sol.cappedTarget,
        overCapRequested: target > anchorInfo.maxParallaxCap + 1e-9,
        overCapExplore: regime === 'overcap_explore',
        achievedParallax: sol.achievedParallax,
        ndcNorm: sol.ndcNorm,
        targetMet: sol.targetMet,
        amplitudeDeg: sol.amplitudeDeg,
        yawDeg: sol.yawDeg,
        pitchDeg: sol.pitchDeg,
        rotDeg: sol.effectiveRotDeg,
        translationM: sol.translationM,
        orbitBlend: sol.orbitBlend,
        keptPct: sol.keptPct,
        cropEstPct: sol.cropEstPct,
        stopReason: sol.stopReason,
        interpMonotonicOk: interp.monotonicOk,
        interpMinKept: interp.minKept,
        interpMaxCrop: interp.maxCrop,
        pose: sol.pose,
    };
    ALL_RECORDS.push(rec);
    return rec;
}

const SPOT_DIRS_4 = ALL_8_DIRS.filter((d) => ['h_right', 'v_up', 'diag_ur', 'diag_dl'].includes(d.name));
const SPOT_SAMPLES = ['test_02_macro', 'test_10_portrait', 'heic_portrait', 'heic_landscape'];

for (const [sampleKey, sdata] of Object.entries(samplesPayload)) {
    const pts = Float32Array.from(sdata.xyz_flat);
    const extras = {
        alpha: Float32Array.from(sdata.alpha),
        ratio: Float32Array.from(sdata.ratio),
    };
    const fovF0 = Number(sdata.camera.fov_y_deg.toFixed(2));
    const base = makePose(fovF0);

    // 1. Primary viewport: oppo_360x792 (ALL 5 samples x ALL 8 dirs x 2% & 3% x T0 & T4_safe + over-cap 6%)
    {
        const vpKey = 'oppo_360x792';
        const vp = VIEWPORTS[vpKey];
        const anchorInfo = estimateAdaptiveAnchor(base, { aspect: vp.width / vp.height, horizontalFov: vp.hf }, pts, extras);
        const items = [{ name: 'base_zero', pose: base, traj: 'base', regime: 'base', direction: 'zero', requestedParallax: 0, cappedParallax: 0, achievedParallax: 0, yawDeg: 0, pitchDeg: 0, translationM: 0, stopReason: 'zero_pose' }];

        for (const d of ALL_8_DIRS) {
            for (const target of [0.02, 0.03]) {
                const tag = `${Math.round(target * 100)}pct`;
                const r0 = solveAndRecord(sampleKey, vpKey, vp, base, pts, extras, anchorInfo, d, target, 'prod_T0_6deg', 'T0', {
                    maxAngleDeg: 6.0, minKeptPct: 0.0, maxCropPct: 100.0, maxParallaxCap: 1.0,
                });
                items.push({ name: `T0_${d.name}_${tag}`, ...r0 });

                const r4 = solveAndRecord(sampleKey, vpKey, vp, base, pts, extras, anchorInfo, d, target, 'adaptive_safe', 'T4', {});
                items.push({ name: `T4safe_${d.name}_${tag}`, ...r4 });
            }
        }

        // Explicit over-cap test on h_right, diag_ur, diag_dl requesting 6% (0.06)
        // A: Safe clamped (must clamp to 3% on macro, 4% on portrait, 6% on landscape)
        // B: Single-listed unconstrained overcap_explore (never labeled T4safe!)
        for (const d of [ALL_8_DIRS[0], ALL_8_DIRS[4], ALL_8_DIRS[7]]) {
            const rClamp = solveAndRecord(sampleKey, vpKey, vp, base, pts, extras, anchorInfo, d, 0.06, 'overcap_clamped_safe', 'T4', {});
            items.push({ name: `T4clamped_overcap6_${d.name}`, ...rClamp });
            if (anchorInfo.maxParallaxCap < 0.06 - 1e-9) {
                const rExplore = solveAndRecord(sampleKey, vpKey, vp, base, pts, extras, anchorInfo, d, 0.06, 'overcap_explore', 'T4', {
                    maxAngleDeg: 5.5, minKeptPct: 80.0, maxCropPct: 20.0, maxParallaxCap: 0.06,
                });
                items.push({ name: `T4explore_overcap6_${d.name}`, ...rExplore });
            }
        }
        RENDER_PLAN.oppo_360x792[sampleKey] = { riskTier: anchorInfo.riskTier, anchorDepth: anchorInfo.depth, maxParallaxCap: anchorInfo.maxParallaxCap, items };
    }

    // 2. Spot-check viewports: mobile_412x915 & mobile_800x360 across risk tiers
    for (const vpKey of ['mobile_412x915', 'mobile_800x360']) {
        const vp = VIEWPORTS[vpKey];
        const anchorInfo = estimateAdaptiveAnchor(base, { aspect: vp.width / vp.height, horizontalFov: vp.hf }, pts, extras);
        // Solve full 8 directions for CSV completeness across all 5 samples
        for (const d of ALL_8_DIRS) {
            for (const target of [0.02, 0.03, 0.04, 0.06]) {
                solveAndRecord(sampleKey, vpKey, vp, base, pts, extras, anchorInfo, d, target, 'adaptive_safe', 'T4', {});
                solveAndRecord(sampleKey, vpKey, vp, base, pts, extras, anchorInfo, d, target, 'prod_T0_6deg', 'T0', {
                    maxAngleDeg: 6.0, minKeptPct: 0.0, maxCropPct: 100.0, maxParallaxCap: 1.0,
                });
            }
        }
        if (SPOT_SAMPLES.includes(sampleKey)) {
            const items = [{ name: 'base_zero', pose: base, traj: 'base', regime: 'base', direction: 'zero', requestedParallax: 0, cappedParallax: 0, achievedParallax: 0, yawDeg: 0, pitchDeg: 0, translationM: 0, stopReason: 'zero_pose' }];
            for (const d of SPOT_DIRS_4) {
                const r0 = ALL_RECORDS.find((x) => x.sample === sampleKey && x.viewport === vpKey && x.regime === 'prod_T0_6deg' && x.direction === d.name && x.requestedParallax === 0.03);
                const r4 = ALL_RECORDS.find((x) => x.sample === sampleKey && x.viewport === vpKey && x.regime === 'adaptive_safe' && x.direction === d.name && x.requestedParallax === 0.03);
                items.push({ name: `T0_${d.name}_3pct`, ...r0 });
                items.push({ name: `T4safe_${d.name}_3pct`, ...r4 });
            }
            const overR = ALL_RECORDS.find((x) => x.sample === sampleKey && x.viewport === vpKey && x.regime === 'adaptive_safe' && x.direction === 'h_right' && x.requestedParallax === 0.06);
            items.push({ name: 'T4clamped_overcap6_h_right', ...overR });
            RENDER_PLAN[vpKey][sampleKey] = { riskTier: anchorInfo.riskTier, anchorDepth: anchorInfo.depth, maxParallaxCap: anchorInfo.maxParallaxCap, items };
        }
    }

    // 3. Desktop 1264x805 solver grid (all 8 dirs x {2%, 3%, 4%, 6%}) + spot render for old-T4 failure vs fixed-T4 comparison
    {
        const vpKey = 'desktop_1264x805';
        const vp = VIEWPORTS[vpKey];
        const anchorInfo = estimateAdaptiveAnchor(base, { aspect: vp.width / vp.height, horizontalFov: vp.hf }, pts, extras);
        for (const d of ALL_8_DIRS) {
            for (const target of [0.02, 0.03, 0.04, 0.06]) {
                solveAndRecord(sampleKey, vpKey, vp, base, pts, extras, anchorInfo, d, target, 'adaptive_safe', 'T4', {});
                solveAndRecord(sampleKey, vpKey, vp, base, pts, extras, anchorInfo, d, target, 'prod_T0_6deg', 'T0', {
                    maxAngleDeg: 6.0, minKeptPct: 0.0, maxCropPct: 100.0, maxParallaxCap: 1.0,
                });
            }
        }
        const items = [{ name: 'base_zero', pose: base, traj: 'base', regime: 'base', direction: 'zero', requestedParallax: 0, cappedParallax: 0, achievedParallax: 0, yawDeg: 0, pitchDeg: 0, translationM: 0, stopReason: 'zero_pose' }];
        for (const d of [ALL_8_DIRS[4], ALL_8_DIRS[7]]) {
            const r4 = ALL_RECORDS.find((x) => x.sample === sampleKey && x.viewport === vpKey && x.regime === 'adaptive_safe' && x.direction === d.name && x.requestedParallax === 0.03);
            const r0 = ALL_RECORDS.find((x) => x.sample === sampleKey && x.viewport === vpKey && x.regime === 'prod_T0_6deg' && x.direction === d.name && x.requestedParallax === 0.03);
            items.push({ name: `T0_${d.name}_3pct`, ...r0 });
            items.push({ name: `T4safe_${d.name}_3pct`, ...r4 });
        }
        RENDER_PLAN.desktop_1264x805_spot[sampleKey] = { riskTier: anchorInfo.riskTier, anchorDepth: anchorInfo.depth, maxParallaxCap: anchorInfo.maxParallaxCap, items };
    }
}

fs.writeFileSync(path.join(dataDir, 'c04b1_js_solver_all.json'), JSON.stringify(ALL_RECORDS, null, 2));
fs.writeFileSync(path.join(dataDir, 'c04b1_js_render_plan.json'), JSON.stringify(RENDER_PLAN, null, 2));

const oppoSafe3 = ALL_RECORDS.filter((r) => r.viewport === 'oppo_360x792' && r.regime === 'adaptive_safe' && r.requestedParallax === 0.03);
const byDir = {};
for (const d of ALL_8_DIRS) {
    const sub = oppoSafe3.filter((r) => r.direction === d.name);
    byDir[d.name] = `${sub.filter((r) => r.targetMet).length}/${sub.length}`;
}
const totalPlanPoses = ['oppo_360x792', 'mobile_412x915', 'mobile_800x360', 'desktop_1264x805_spot']
    .reduce((acc, k) => acc + Object.values(RENDER_PLAN[k]).reduce((a, v) => a + v.items.length, 0), 0);

console.log(`Solved ${ALL_RECORDS.length} JS records.`);
console.log('OPPO 360x792 adaptive_safe @ 3%:', byDir);
console.log(`JS render plan poses: ${totalPlanPoses}`);
