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
        await chrome.evaluate("new Promise(r=>setTimeout(()=>r(true),400))");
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
    const kind=process.argv[2];
    if (!['raw','auto','safe','wide'].includes(kind)) throw Error('mode');
    const depths=JSON.parse(fs.readFileSync(path.join(expDir,'data','depths.json')));
    for (const id of Object.keys(depths)){
        if(kind!=='raw' && !fs.existsSync(path.join(expDir,'data',id+kind+'.ply'))) continue;
        if(kind==='auto' && !JSON.parse(fs.readFileSync(path.join(expDir,'data','changes.json')))[id].n) continue;
        const sample=id+kind;
        await captureGroup(sample,768,1024,true, init=>{
            const base=init.basePose;
            const dx=.035*depths[id]*2*Math.tan(base.fov*DEG/2)*.75;
            const positions=kind==='auto'?[0]:Array.from({length:25},(_,i)=>i%12===0?0:Math.sin(Math.PI*2*i/24));
            return positions.map((v,i)=>({tag:sample+'_'+i,group:id,kind,pose:translatePose(base,v*dx,0,0)}));
        });
        console.log('Done',sample);
    }
    fs.mkdirSync(path.join(expDir, 'data'), { recursive: true });
    fs.writeFileSync(path.join(expDir, 'data', kind+'.json'), JSON.stringify(manifest, null, 2));
    console.log('Color space audit:', JSON.stringify(manifest.colorSpaceAudit, null, 2));
} finally {
    try { fs.rmSync(path.join(expDir, 'capture_cache'), { recursive: true, force: true }); } catch {}
    serverProc.kill();
}
process.exit(0);


