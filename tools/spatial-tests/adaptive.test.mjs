import test from 'node:test';
import assert from 'node:assert/strict';
import { VirtualCamera, sceneLimits } from '../../ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/virtual-camera.js';
const pose={position:{x:0,y:0,z:0},angles:{x:0,y:180,z:0},distance:5,fov:90};
function plane(split=false) {
    const a=[];
    for(let i=0;i<48;i++)for(let j=0;j<48;j++){
        const z=split&&i<12&&j%2?3:1;
        a.push((1-(i+.5)/24)*z,((j+.5)/24-1)*z,z);
    }
    return a;
}
function setup(){
    const c=new VirtualCamera({pose,aspect:1,samples:plane(true)});
    c.setPreset('strong');c.setAutoEnabled(false);c.setRoute('slide');
    return c;
}
test('depth spread constrains the affected edge only',()=>{
    const v=sceneLimits(plane(true),pose,{aspect:1});
    assert.ok(v.left<v.right && v.push<.5);
    assert.equal(v.right,.09);
});
test('empty model remains in orbit',()=>{
    const c=new VirtualCamera({pose});
    c.setRoute('slide');assert.equal(c.route,'orbit');
});
test('slide has no axial travel or camera rotation',()=>{
    const c=setup();
    for(const turn of [-2,2]){
        c.scrub(0,turn);
        for(let i=0;i<60;i++) c.update(1/60);
        const p=c.currentPose;
        assert.ok(Math.abs(p.position.z)<1e-7 && Math.abs(p.position.y)<1e-7);
        assert.ok(Math.abs(p.position.x-(turn<0?c.limits.left:-c.limits.right))<1e-6);
        assert.equal(p.angles.x,0);
        assert.equal(Math.abs(p.angles.y),180);
    }
});
test('changing route resets travel and bounds the push',()=>{
    const c=setup(); c.scrub(1);c.setRoute('push');assert.equal(c.progress,0);
    c.scrub(1);
    for(let i=0;i<90;i++)c.update(1/60);
    assert.ok(Math.abs(c.currentPose.position.z-c.nearDepth*c.limits.push)<1e-6);
});
test('verified scene budget limits push and does not leak into next model',()=>{
    const c=setup();
    c.setSamples(plane(),.18);
    c.setRoute('push');c.scrub(1);
    for(let i=0;i<60;i++)c.update(1/60);
    assert.ok(Math.abs(c.currentPose.position.z-.18)<1e-6);
    c.setSamples(plane());
    for(let i=0;i<60;i++)c.update(1/60);
    assert.ok(Math.abs(c.currentPose.position.z-.5)<1e-6);
});
