// Step 5: Render all planned poses across 5 samples (desktop 1264x805 + OPPO 360x792)
// Uses a fresh Chrome instance per sample to guarantee clean WebGL2 memory & zero context leaks.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchCdpChrome } from './c04b_cdp.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const expDir = path.resolve(here, '..');
const harnessCode = fs.readFileSync(path.join(here, 'c04b_harness.js'), 'utf8');
const plan = JSON.parse(fs.readFileSync(path.join(expDir, 'data', 'c04b_render_plan.json'), 'utf8'));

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

const outPath = path.join(expDir, 'data', 'c04b_render_masks.json');
const results = fs.existsSync(outPath)
    ? JSON.parse(fs.readFileSync(outPath, 'utf8'))
    : { desktop_1264x805: {}, oppo_360x792: {} };

async function renderBatch(viewportKey, width, height, mobile, sample, items) {
    const chrome = await launchCdpChrome(width, height);
    try {
        await chrome.setViewport(width, height, mobile);
        await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&noanim`);
        await chrome.evaluate(harnessCode);
        const initInfo = await chrome.evaluate('window.__c04bApi.init()');
        const outItems = [];
        for (const item of items) {
            const fname = `${sample}__${item.name}.png`;
            const res = await chrome.evaluate(`window.__c04bApi.capturePose(${JSON.stringify(fname)}, ${JSON.stringify(item.pose)}, 'renders', true)`);
            outItems.push({ ...item, file: fname, bytes: res.bytes, mask: res.maskStats });
        }
        return { initInfo, items: outItems };
    } finally {
        await chrome.close();
    }
}

try {
    for (const [sample, items] of Object.entries(plan.desktop_1264x805)) {
        if (results.desktop_1264x805[sample]?.items?.length === items.length) {
            console.log(`[1264x805] ${sample}: cached (${items.length})`);
            continue;
        }
        const r = await renderBatch('desktop_1264x805', 1264, 805, false, sample, items);
        results.desktop_1264x805[sample] = r;
        fs.writeFileSync(outPath, JSON.stringify(results, null, 2));
        const bm = r.items[0].mask;
        console.log(`[1264x805] ${sample}: rendered ${r.items.length}, base edge=${bm.boundaryExposedPct.toFixed(2)}% hole=${bm.internalHolePct.toFixed(2)}%`);
    }

    for (const [sample, items] of Object.entries(plan.oppo_360x792)) {
        if (results.oppo_360x792[sample]?.items?.length === items.length) {
            console.log(`[360x792]  ${sample}: cached (${items.length})`);
            continue;
        }
        const r = await renderBatch('oppo_360x792', 360, 792, true, sample, items);
        results.oppo_360x792[sample] = r;
        fs.writeFileSync(outPath, JSON.stringify(results, null, 2));
        console.log(`[360x792]  ${sample}: rendered ${r.items.length}`);
    }
} finally {
    serverProc.kill();
}
process.exit(0);
