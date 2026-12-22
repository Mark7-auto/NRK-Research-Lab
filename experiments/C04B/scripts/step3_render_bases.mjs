// Capture base renders for all 5 samples at 1264x805 (F0 and F1_cover_exact)
// and also verify panByPixels F0 vs F2 screen displacement in Chrome.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchCdpChrome } from './c04b_cdp.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const expDir = path.resolve(here, '..');
const harnessCode = fs.readFileSync(path.join(here, 'c04b_harness.js'), 'utf8');
const auditData = JSON.parse(fs.readFileSync(path.join(expDir, 'data', 'c04b_inputs_audit.json'), 'utf8'));

const DEG = Math.PI / 180;
function f1Exact(cam, vpW, vpH) {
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
const summary = {};
try {
    for (const sample of Object.keys(auditData)) {
        const camMeta = auditData[sample].camera;
        await chrome.setViewport(1264, 805, false);
        await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&noanim`);
        await chrome.evaluate(harnessCode);
        const initInfo = await chrome.evaluate('window.__c04bApi.init()');
        const rF0 = await chrome.evaluate(`window.__c04bApi.capturePose('${sample}__base_F0_1264x805.png', window.__c04b.basePose, 'renders', true)`);
        const fovExact = Number(f1Exact(camMeta, 1264, 805).toFixed(4));
        const rF1 = await chrome.evaluate(`(() => {
            const p = window.__c04bApi.clonePose(window.__c04b.basePose);
            p.fov = ${fovExact};
            return window.__c04bApi.capturePose('${sample}__base_F1exact_1264x805.png', p, 'renders', true);
        })()`);
        summary[sample] = { initInfo, F0: rF0.maskStats, F1exact: rF1.maskStats, fovExact };
        console.log(sample, 'F0 edge=', rF0.maskStats.boundaryExposedPct.toFixed(2), 'F1exact edge=', rF1.maskStats.boundaryExposedPct.toFixed(2));
    }
    fs.writeFileSync(path.join(expDir, 'data', 'c04b01_all5_base_masks.json'), JSON.stringify(summary, null, 2));
} finally {
    await chrome.close();
    serverProc.kill();
}
process.exit(0);
