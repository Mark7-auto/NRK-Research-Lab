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

const routes={10:['glide'],14:['rush'],4:['portrait']};
function pathPose(base,kind,i){
 const t=i/95, u=t*t*(3-2*t), q=Math.sin(Math.PI*u), sway=Math.sin(2*Math.PI*u);
 let x,y,z,pitch,yaw,roll;
  if(kind==='glide') [x,y,z,pitch,yaw,roll]=[-.7*u,1.3*u,5.4*u,2*u,1.5*u,-2.4*q];
 if(kind==='rush') [x,y,z,pitch,yaw,roll]=[-.16*u,-.049*u+.02*q,.45*u,-4*u,-2*q,-5*q];
 if(kind==='portrait') [x,y,z,pitch,yaw,roll]=[-.107*u,.242*u,.67*u,3.6*u,1.4*u,1.8*q];
 if(kind==='rise') [x,y,z,pitch,yaw,roll]=[-1.4*u,3.4*u,9*u,-5*u,2*u,-1.4*q];
 if(kind==='pass') [x,y,z,pitch,yaw,roll]=[-4.6*u,-1.0*q,13.2*u,1.8*q,6*u,-3.5*sway];
 if(kind==='push') [x,y,z,pitch,yaw,roll]=[0,0,.235*u,0,0,0];
 if(kind==='bank') [x,y,z,pitch,yaw,roll]=[-.118*u+.018*sway,.043*q,.315*u,-3*q,7*u,-4*sway];
 if(kind==='low') [x,y,z,pitch,yaw,roll]=[-.047*u,-.058*u,.184*u,4*u,3*u,2*sway];
 return {position:{x,y,z},angles:{x:base.angles.x+pitch,y:base.angles.y+yaw,z:roll},distance:base.distance,fov:base.fov};
}
try {
 for(const id of ['10','14','4']){
  await captureGroup('I'+id,576,768,true,init=>{
   let jobs=[];
   for(const kind of routes[id])for(let i=0;i<96;i++){
    const tag=kind+'_'+i;
    jobs.push({tag,group:id,kind,pose:pathPose(init.basePose,kind,i)});
   }
   return jobs;
  });
  console.log(id);
  fs.writeFileSync(path.join(expDir,'data','extra.json'),JSON.stringify(manifest,null,2));
 }
} finally {serverProc.kill();}
process.exit(0);

