import fs from 'node:fs';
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
const id='4',depths=JSON.parse(fs.readFileSync('../C04I/data/depth.json')),init={basePose:JSON.parse(fs.readFileSync('data/adaptive.json')).captures[0].pose};
            const base=init.basePose, r=depths[id], jobs=[];
            for(const kind of [6,8,10]){
                const N=64;
                for(let i=0;i<=N;i++){
                    const angle=(i%(N/2)===0?0:Math.sin(2*Math.PI*i/N))*kind;
                    const pose=orbitAroundAnchor(base,r,angle);
                    jobs.push({tag:id+'_'+kind+'_'+i,group:id,kind,pose:pose});
                }
            }
for(const j of jobs)if(!fs.existsSync('renders/'+j.tag+'__p0.png')) throw Error(j.tag);fs.writeFileSync('data/poses.json', JSON.stringify({source:'regenerated from capture.mjs, timings omitted',captures:jobs},null,2));