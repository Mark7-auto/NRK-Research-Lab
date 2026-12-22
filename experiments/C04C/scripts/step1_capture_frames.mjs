/**
 * Step 1: Capture exact C04A/C04B_1 seam reproductions, 5-model 360x792 manual/joystick/auto/T4 frames,
 * multi-background color-space audit (black/magenta/green/white), and 3 continuous sequences
 * (with hold, reversal, recenter) directly from real Chrome WebGL2 SuperSplat viewer.
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchCdpChrome } from './c04c_cdp.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const expDir = path.resolve(here, '..');
const harnessCode = fs.readFileSync(path.join(here, 'c04c_harness.js'), 'utf8');

const serverProc = spawn(process.execPath, [path.join(here, 'c04c_server.mjs'), '0'], { stdio: ['ignore', 'pipe', 'pipe'] });
const port = await new Promise((resolve, reject) => {
    let out = '';
    serverProc.stdout.on('data', (c) => {
        out += c.toString();
        const m = out.match(/C04C_SERVER_PORT=(\d+)/);
        if (m) resolve(Number(m[1]));
    });
    setTimeout(() => reject(new Error('server timeout')), 10000);
});

const DEG = Math.PI / 180;
function orbitAroundAnchor(base, anchorZ, yawDeg, pitchDeg = 0) {
    const yaw = (base.angles.y + yawDeg) * DEG;
    const pitch = (base.angles.x + pitchDeg) * DEG;
    const f1 = [-Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), -Math.cos(yaw) * Math.cos(pitch)];
    return {
        position: { x: -f1[0] * anchorZ, y: -f1[1] * anchorZ, z: anchorZ - f1[2] * anchorZ },
        angles: { x: base.angles.x + pitchDeg, y: base.angles.y + yawDeg, z: 0 },
        distance: base.distance,
        fov: base.fov,
    };
}
function translatePose(base, dx, dy, dz) {
    return {
        position: { x: base.position.x + dx, y: base.position.y + dy, z: base.position.z + dz },
        angles: { ...base.angles },
        distance: base.distance,
        fov: base.fov,
    };
}

const EXACT_C04A_PORTRAIT_L5 = {
    position: { x: 0.4357787137382903, y: 0.0, z: 0.019026509541272496 },
    angles: { x: 0.0, y: -185.0, z: 0 },
    distance: 5, fov: 20.31,
};
const EXACT_C04A_MACRO_R3 = {
    position: { x: -0.2616797812147184, y: 0.0, z: 0.006852326227130945 },
    angles: { x: 0.0, y: -177.0, z: 0 },
    distance: 5, fov: 8.61,
};
const EXACT_C04B1_KAYAK_800x360_T0_R3 = {
    position: { x: -0.36572300279945497, y: 0, z: 0.013393269444305744 },
    angles: { x: 0, y: -175.805377110189, z: 0 },
    distance: 5, fov: 27.77,
};
const EXACT_C04B1_KAYAK_800x360_T4_R3 = {
    position: { x: -0.3620227099577262, y: 0, z: 4.4334995296837997e-17 },
    angles: { x: 0, y: -179.79002467782266, z: 0 },
    distance: 5, fov: 27.77,
};

const manifest = { captures: [], sequences: {}, colorSpaceAudit: {}, timings: [] };

async function captureGroup(sample, width, height, mobile, jobs) {
    const chrome = await launchCdpChrome(width, height);
    try {
        await chrome.setViewport(width, height, mobile);
        await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&mode=t4&noanim`);
        await chrome.evaluate(harnessCode);
        const initInfo = await chrome.evaluate('window.__c04cApi.init()');
        const list = typeof jobs === 'function' ? jobs(initInfo) : jobs;
        for (const j of list) {
            const r = await chrome.evaluate(`window.__c04cApi.capturePoseBundle(${JSON.stringify(j.tag)}, ${JSON.stringify(j.pose)}, ${!!j.extraBgs})`);
            manifest.captures.push({
                sample, tag: j.tag, group: j.group, kind: j.kind,
                width: r.width, height: r.height,
                horizontalFov: initInfo.horizontalFov,
                fov: j.pose.fov,
                pose: j.pose,
                renderMs: r.renderMs,
                readMs: r.readMs,
            });
            if (j.extraBgs && r.extraStats) {
                manifest.colorSpaceAudit[j.tag] = { initInfo: { toneMapping: initInfo.toneMapping, gammaCorrection: initInfo.gammaCorrection, antialias: initInfo.antialias, horizontalFov: initInfo.horizontalFov }, ...r.extraStats };
            }
        }
        return initInfo;
    } finally {
        await chrome.close();
    }
}

try {
    // 1. Exact C04A/C04B_1 seam reproductions + color-space audit (black/mag/green/white)
    await captureGroup('test_10_portrait', 1264, 805, false, (init) => [
        { tag: 'repro_portrait_1264x805__base', group: 'repro_c04a', kind: 'base', pose: init.basePose },
        { tag: 'repro_portrait_1264x805__L5', group: 'repro_c04a', kind: 'stress_drag', pose: EXACT_C04A_PORTRAIT_L5, extraBgs: true },
        { tag: 'repro_portrait_1264x805__R5', group: 'repro_c04a', kind: 'stress_drag', pose: orbitAroundAnchor(init.basePose, 5.0, 5.0) },
    ]);
    console.log('[C04C Cap] C04A portrait 1264x805 done.');

    await captureGroup('test_02_macro', 1264, 805, false, (init) => [
        { tag: 'repro_macro_1264x805__base', group: 'repro_c04a', kind: 'base', pose: init.basePose },
        { tag: 'repro_macro_1264x805__R3', group: 'repro_c04a', kind: 'stress_drag', pose: EXACT_C04A_MACRO_R3, extraBgs: true },
        { tag: 'repro_macro_1264x805__L2', group: 'repro_c04a', kind: 'small_motion', pose: orbitAroundAnchor(init.basePose, 5.0, -2.0) },
    ]);
    console.log('[C04C Cap] C04A macro 1264x805 done.');

    await captureGroup('heic_portrait', 800, 360, true, (init) => [
        { tag: 'repro_kayak_800x360__base', group: 'repro_c04b1', kind: 'base', pose: init.basePose },
        { tag: 'repro_kayak_800x360__T0_R3', group: 'repro_c04b1', kind: 'stress_wide_border', pose: EXACT_C04B1_KAYAK_800x360_T0_R3, extraBgs: true },
        { tag: 'repro_kayak_800x360__T4_R3', group: 'repro_c04b1', kind: 'small_t4', pose: EXACT_C04B1_KAYAK_800x360_T4_R3 },
    ]);
    console.log('[C04C Cap] C04B_1 kayak 800x360 done.');

    // 2. All 5 models @ 360x792 portrait: base + manual drag (small 2° & stress 5°) + joystick push/strafe + auto/T4
    const FIVE_SAMPLES = ['test_10_portrait', 'test_02_macro', '06_architecture_blue_sky', 'heic_landscape', 'heic_portrait'];
    for (const s of FIVE_SAMPLES) {
        const joyStep = s === '06_architecture_blue_sky' ? 1.2 : (s.startsWith('heic_') ? 0.8 : 0.25);
        await captureGroup(s, 360, 792, true, (init) => [
            { tag: `p360_${s}__base`, group: 'mobile_360x792', kind: 'base', pose: init.basePose },
            { tag: `p360_${s}__manual_L2`, group: 'mobile_360x792', kind: 'small_manual_drag', pose: orbitAroundAnchor(init.basePose, 5.0, -2.0) },
            { tag: `p360_${s}__manual_R5`, group: 'mobile_360x792', kind: 'stress_manual_drag', pose: orbitAroundAnchor(init.basePose, 5.0, 5.0) },
            { tag: `p360_${s}__joy_strafe_push`, group: 'mobile_360x792', kind: 'stress_joystick', pose: translatePose(init.basePose, -joyStep, 0.0, -joyStep * 0.6) },
            { tag: `p360_${s}__auto_T4`, group: 'mobile_360x792', kind: 'small_t4', pose: orbitAroundAnchor(init.basePose, 5.0, s === 'test_02_macro' ? 0.45 : 1.0) },
        ]);
        console.log(`[C04C Cap] 360x792 ${s} done.`);
    }

    // 3. Three continuous sequences (48 frames each) with Hold, Reversal, Recenter for P3 reprojection & MP4s!
    const buildSeqFrames = (seqName, base, fn, n = 48) => {
        const list = [];
        for (let i = 0; i < n; i++) list.push({ idx: i, tag: `${seqName}_f${String(i).padStart(3, '0')}`, pose: fn(i, n, base) });
        return list;
    };
    const ramp = (t) => t * t * (3 - 2 * t);

    // Seq 1: portrait 1264x805 left 5° -> hold -> reverse right 3.5° -> recenter
    const seqDefs = [
        {
            name: 'seq1_portrait_L5_1264x805', sample: 'test_10_portrait', w: 1264, h: 805, mob: false,
            fn: (i, n, base) => {
                let yaw = 0;
                if (i < 12) yaw = -5.0 * ramp(i / 11);
                else if (i < 20) yaw = -5.0; // hold
                else if (i < 34) yaw = -5.0 + 8.5 * ramp((i - 20) / 13); // reverse to +3.5°
                else if (i < 40) yaw = 3.5; // hold
                else yaw = 3.5 * (1 - ramp((i - 40) / 7)); // recenter to 0°
                return orbitAroundAnchor(base, 5.0, yaw);
            },
        },
        {
            name: 'seq2_macro_R3_1264x805', sample: 'test_02_macro', w: 1264, h: 805, mob: false,
            fn: (i, n, base) => {
                let yaw = 0;
                if (i < 12) yaw = 3.0 * ramp(i / 11);
                else if (i < 20) yaw = 3.0; // hold
                else if (i < 34) yaw = 3.0 - 5.0 * ramp((i - 20) / 13); // reverse to -2.0°
                else if (i < 40) yaw = -2.0; // hold
                else yaw = -2.0 * (1 - ramp((i - 40) / 7)); // recenter
                return orbitAroundAnchor(base, 5.0, yaw);
            },
        },
        {
            name: 'seq3_kayak_800x360', sample: 'heic_portrait', w: 800, h: 360, mob: true,
            fn: (i, n, base) => {
                let yaw = 0, tx = 0;
                if (i < 12) { const u = ramp(i / 11); yaw = 4.1946 * u; tx = -0.3657 * u; }
                else if (i < 20) { yaw = 4.1946; tx = -0.3657; } // hold wide border
                else if (i < 34) { const u = ramp((i - 20) / 13); yaw = 4.1946 - 7.0 * u; tx = -0.3657 + 0.62 * u; } // reverse past center
                else if (i < 40) { yaw = -2.8054; tx = 0.2543; }
                else { const u = 1 - ramp((i - 40) / 7); yaw = -2.8054 * u; tx = 0.2543 * u; } // recenter
                // Exact anchor orbit blended with lateral shift matching C04B_1 T0 R3 at i=12
                return {
                    position: { x: tx, y: 0, z: 0.01339 * Math.abs(tx / 0.3657) },
                    angles: { x: 0, y: base.angles.y + yaw, z: 0 },
                    distance: 5, fov: base.fov,
                };
            },
        },
    ];

    for (const sd of seqDefs) {
        const chrome = await launchCdpChrome(sd.w, sd.h);
        try {
            await chrome.setViewport(sd.w, sd.h, sd.mob);
            await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sd.sample}&settings=/settings.json?sample=${sd.sample}&mode=t4&noanim`);
            await chrome.evaluate(harnessCode);
            const init = await chrome.evaluate('window.__c04cApi.init()');
            const frames = buildSeqFrames(sd.name, init.basePose, sd.fn, 48);
            const seqRec = [];
            for (const fr of frames) {
                const r = await chrome.evaluate(`window.__c04cApi.capturePoseBundle(${JSON.stringify(fr.tag)}, ${JSON.stringify(fr.pose)}, false)`);
                seqRec.push({ idx: fr.idx, tag: fr.tag, pose: fr.pose, renderMs: r.renderMs, readMs: r.readMs });
            }
            manifest.sequences[sd.name] = {
                sample: sd.sample, width: sd.w, height: sd.h,
                horizontalFov: init.horizontalFov, fov: init.fov,
                basePose: init.basePose, frames: seqRec,
            };
            console.log(`[C04C Seq] ${sd.name}: captured ${frames.length} frames.`);
        } finally {
            await chrome.close();
        }
    }

    fs.mkdirSync(path.join(expDir, 'data'), { recursive: true });
    fs.writeFileSync(path.join(expDir, 'data', 'c04c_capture_manifest.json'), JSON.stringify(manifest, null, 2));
    console.log('Color space audit:', JSON.stringify(manifest.colorSpaceAudit, null, 2));
} finally {
    try { fs.rmSync(path.join(expDir, 'tmp_cache'), { recursive: true, force: true }); } catch {}
    serverProc.kill();
}
process.exit(0);
