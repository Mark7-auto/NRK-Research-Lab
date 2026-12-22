/**
 * Step 3: Drive real Chrome WebGL2 rendering directly with JS-solved poses
 * from c04b1_js_render_plan.json across:
 * - oppo_360x792 (primary, all 5 samples x zero + 8 dirs x 2%/3% x T0/T4 + overcap)
 * - mobile_412x915 & mobile_800x360 (spot check across risk tiers)
 * - desktop_1264x805_spot & old_t4_repro (diagonal bug vs fixed comparison)
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchCdpChrome } from './c04b1_cdp.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const expDir = path.resolve(here, '..');
const harnessCode = fs.readFileSync(path.join(here, 'c04b1_harness.js'), 'utf8');
const plan = JSON.parse(fs.readFileSync(path.join(expDir, 'data', 'c04b1_js_render_plan.json'), 'utf8'));

const serverProc = spawn(process.execPath, [path.join(here, 'c04b1_server.mjs'), '0', '--c04b1'], {
    stdio: ['ignore', 'pipe', 'pipe'],
});
const port = await new Promise((resolve, reject) => {
    let out = '';
    serverProc.stdout.on('data', (c) => {
        out += c.toString();
        const m = out.match(/C04B1_SERVER_PORT=(\d+)/);
        if (m) resolve(Number(m[1]));
    });
    setTimeout(() => reject(new Error('server timeout')), 10000);
});

const outPath = path.join(expDir, 'data', 'c04b1_render_masks.json');
const results = fs.existsSync(outPath)
    ? JSON.parse(fs.readFileSync(outPath, 'utf8'))
    : { oppo_360x792: {}, mobile_412x915: {}, mobile_800x360: {}, desktop_1264x805_spot: {}, old_t4_repro: {} };

async function renderBatch(vpKey, width, height, mobile, sample, items, tagPrefix) {
    const chrome = await launchCdpChrome(width, height);
    try {
        await chrome.setViewport(width, height, mobile);
        await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=${sample}&settings=/settings.json?sample=${sample}&mode=c04b1&noanim`);
        await chrome.evaluate(harnessCode);
        const initInfo = await chrome.evaluate('window.__c04b1Api.init()');
        const outItems = [];
        for (const item of items) {
            const fname = `${sample}__${tagPrefix}__${item.name}.png`;
            const res = await chrome.evaluate(`window.__c04b1Api.capturePose(${JSON.stringify(fname)}, ${JSON.stringify(item.pose)}, 'renders', true)`);
            outItems.push({ ...item, viewport: vpKey, width, height, file: fname, bytes: res.bytes, mask: res.maskStats });
        }
        return { initInfo, items: outItems };
    } finally {
        await chrome.close();
    }
}

try {
    const batches = [
        ['oppo_360x792', 360, 792, true, '360x792'],
        ['mobile_412x915', 412, 915, true, '412x915'],
        ['mobile_800x360', 800, 360, true, '800x360'],
        ['desktop_1264x805_spot', 1264, 805, false, '1264x805'],
    ];

    for (const [vpKey, w, h, mob, tag] of batches) {
        if (!results[vpKey]) results[vpKey] = {};
        for (const [sample, sObj] of Object.entries(plan[vpKey] || {})) {
            const items = sObj.items;
            if (results[vpKey][sample]?.items?.length === items.length) {
                console.log(`[${tag}] ${sample}: cached (${items.length})`);
                continue;
            }
            const r = await renderBatch(vpKey, w, h, mob, sample, items, tag);
            results[vpKey][sample] = { riskTier: sObj.riskTier, anchorDepth: sObj.anchorDepth, maxParallaxCap: sObj.maxParallaxCap, ...r };
            fs.writeFileSync(outPath, JSON.stringify(results, null, 2));
            const bm = r.items[0].mask;
            console.log(`[${tag}] ${sample}: rendered ${r.items.length}, baseEdge=${bm.boundaryExposedPct.toFixed(2)}% hole=${bm.internalHolePct.toFixed(2)}%`);
        }
    }

    // Minimal old broken T4 repro points on 1264x805
    if (!results.old_t4_repro) results.old_t4_repro = {};
    for (const [sample, items] of Object.entries(plan.old_t4_repro || {})) {
        if (results.old_t4_repro[sample]?.items?.length === items.length) {
            console.log(`[old_t4_repro] ${sample}: cached (${items.length})`);
            continue;
        }
        const r = await renderBatch('desktop_1264x805', 1264, 805, false, sample, items, '1264x805_oldbug');
        results.old_t4_repro[sample] = r;
        fs.writeFileSync(outPath, JSON.stringify(results, null, 2));
        console.log(`[old_t4_repro] ${sample}: rendered ${r.items.length}`);
    }
} finally {
    serverProc.kill();
}
process.exit(0);
