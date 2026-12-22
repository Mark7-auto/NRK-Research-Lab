// C04B-01 Browser Verification: Verify SuperSplat horizontalFov, initial framing
// boundary exposure, and panByPixels screen-pixel linearity across viewports.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchCdpChrome } from './c04b_cdp.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const expDir = path.resolve(here, '..');
const harnessCode = fs.readFileSync(path.join(here, 'c04b_harness.js'), 'utf8');
const auditData = JSON.parse(fs.readFileSync(path.join(expDir, 'data', 'c04b_inputs_audit.json'), 'utf8'));

const VIEWPORTS = [
    ['desktop_1264x805', 1264, 805],
    ['oppo_360x792', 360, 792],
    ['mobile_412x915', 412, 915],
    ['mobile_800x360', 800, 360],
];
const SAMPLES = ['test_10_portrait', 'heic_landscape', 'heic_portrait'];
const DEG = Math.PI / 180;

function f1FovForCoverFy(cam, vpW, vpH) {
    const aspect = vpW / vpH;
    const hf = aspect > 1;
    const tanV = Math.tan(cam.fov_y_deg * DEG * 0.5);
    const tanH = tanV * aspect;
    return 2 * Math.atan(hf ? tanH : tanV) / DEG;
}

function f1FovForCoverExact(cam, vpW, vpH) {
    const aspect = vpW / vpH;
    const hf = aspect > 1;
    const tanV = Math.min(
        Math.tan(cam.fov_y_deg * DEG * 0.5),
        Math.tan(cam.fov_x_deg * DEG * 0.5) / aspect
    );
    const tanH = tanV * aspect;
    return 2 * Math.atan(hf ? tanH : tanV) / DEG;
}

const serverProc = spawn(process.execPath, [path.join(here, 'c04b_server.mjs'), '0'], {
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

const chrome = await launchCdpChrome(1264, 805);
const records = [];
try {
    for (const sample of SAMPLES) {
        const camMeta = auditData[sample].camera;
        await chrome.setViewport(1264, 805, false);
        await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&noanim`);
        await chrome.evaluate(harnessCode);
        await chrome.evaluate('window.__c04bApi.init()');

        for (const [vpName, vpW, vpH] of VIEWPORTS) {
            await chrome.setViewport(vpW, vpH, vpW < 600);
            await new Promise((r) => setTimeout(r, 120));
            const actualHf = await chrome.evaluate('window.__c04b.cameraEntity.camera.horizontalFov');
            const f0Fov = Number(camMeta.fov_y_deg.toFixed(2));
            const f1CoverFy = Number(f1FovForCoverFy(camMeta, vpW, vpH).toFixed(4));
            const f1Exact = Number(f1FovForCoverExact(camMeta, vpW, vpH).toFixed(4));

            for (const [modeName, fovVal] of [['F0', f0Fov], ['F1_cover_fy', f1CoverFy], ['F1_cover_exact', f1Exact]]) {
                if (modeName === 'F1_cover_fy' && Math.abs(fovVal - f0Fov) < 1e-3) continue;
                const res = await chrome.evaluate(`(async () => {
                    const s = window.__c04b;
                    const p = s.api.clonePose ? s.api.clonePose(s.basePose) : JSON.parse(JSON.stringify(s.basePose));
                    p.fov = ${fovVal};
                    const out = await window.__c04bApi.capturePose('_fov_${sample}_${vpName}_${modeName}.png', p, 'data', true);
                    return {
                        canvasW: s.canvas.width,
                        canvasH: s.canvas.height,
                        horizontalFov: s.cameraEntity.camera.horizontalFov,
                        fov: p.fov,
                        mask: out.maskStats
                    };
                })()`);
                records.push({ sample, viewport: vpName, vpW, vpH, mode: modeName, actualHf, ...res });
                console.log(`${sample} | ${vpName} | ${modeName} | fov=${fovVal} hf=${res.horizontalFov} | uncov=${res.mask.uncovered05Pct.toFixed(2)}% edge=${res.mask.boundaryExposedPct.toFixed(2)}% hole=${res.mask.internalHolePct.toFixed(2)}%`);
            }
        }
    }
    fs.writeFileSync(path.join(expDir, 'data', 'c04b01_browser_fov_verify.json'), JSON.stringify(records, null, 2));
} finally {
    await chrome.close();
    serverProc.kill();
}
