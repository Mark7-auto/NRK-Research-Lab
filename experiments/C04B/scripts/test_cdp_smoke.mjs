// Smoke test for dual-background alpha coverage mask & F0/F1/F2 browser check
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchCdpChrome } from './c04b_cdp.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const harnessCode = fs.readFileSync(path.join(here, 'c04b_harness.js'), 'utf8');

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
    serverProc.stderr.on('data', (c) => console.error('SRV:', c.toString()));
    setTimeout(() => reject(new Error('server timeout: ' + out)), 10000);
});

const chrome = await launchCdpChrome(1264, 805);
try {
    await chrome.navigate(`http://127.0.0.1:${port}/index.html?content=/scene.ply?sample=test_10_portrait&settings=/settings.json?sample=test_10_portrait&noanim`);
    await chrome.evaluate(harnessCode);
    const info = await chrome.evaluate('window.__c04bApi.init()');
    console.log('INIT:', JSON.stringify(info));
    const basePose = await chrome.evaluate('window.__c04b.basePose');
    const r0 = await chrome.evaluate(`window.__c04bApi.capturePose('_smoke_base.png', ${JSON.stringify(basePose)}, 'renders', true)`);
    console.log('BASE MASK:', JSON.stringify(r0));
    const tilted = JSON.parse(JSON.stringify(basePose));
    tilted.angles.y += 5.0;
    const r5 = await chrome.evaluate(`window.__c04bApi.capturePose('_smoke_yaw5.png', ${JSON.stringify(tilted)}, 'renders', true)`);
    console.log('YAW5 MASK:', JSON.stringify(r5));
} finally {
    await chrome.close();
    serverProc.kill();
}
