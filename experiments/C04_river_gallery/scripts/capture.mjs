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

const batch=process.argv[2];
const routes=batch==='water'?{river:['cruise','sprint']}:{statue:['statue'],hall:['hall'],art:['art']};
function poseFor(b,k,t){
 const u=t*t*(3-2*t),q=Math.sin(Math.PI*u);let x,y,z,p,yaw,r;
 if(k==='cruise') [x,y,z,p,yaw,r]=[-.45*u+.23*q,-.46*u,6.6*u,-1.4*u,1.15*u,-1.15*q];
 if(k==='sprint') [x,y,z,p,yaw,r]=[-.82*u-.2*q,-.82*u,10.8*u,-1.6*u,1.65*u,-2.4*q];
 if(k==='statue') [x,y,z,p,yaw,r]=[-.11*u,.09*u,1.48*u,1.65*u,1.15*u,.8*q];
 if(k==='hall') [x,y,z,p,yaw,r]=[-.17*u,.035*q,.78*u,-1.6*u,-.9*u,-1.5*q];
 if(k==='art') [x,y,z,p,yaw,r]=[.09*u,0,.42*u,0,-3*u,.7*q];
 return {position:{x,y,z},angles:{x:b.angles.x+p,y:b.angles.y+yaw,z:r},distance:b.distance,fov:b.fov};
}
try{
 for(const [key,ks] of Object.entries(routes)){
 await captureGroup(key,648,864,true,init=>ks.flatMap(kind=>Array.from({length:120},(_,i)=>({tag:kind+'_'+i,group:key,kind,pose:poseFor(init.basePose,kind,i/119)}))));
 console.log(key);
 fs.writeFileSync(path.join(expDir,'data',batch+'.json'),JSON.stringify(manifest));
 }
}finally{serverProc.kill();}
process.exit(0);

