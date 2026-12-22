import test from 'node:test';
import assert from 'node:assert/strict';
import {VirtualCamera,flightDepth} from '../../ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/virtual-camera.js';
const pose={position:{x:0,y:0,z:0},angles:{x:0,y:-180,z:0},distance:5,fov:50};
const cloud=z=>Array.from({length:100},()=>[0,0,z]).flat();
const cam=(z=10)=>new VirtualCamera({pose,samples:cloud(z),aspect:.6});
const tick=(c,s=1,hz=60)=>{for(let i=0;i<s*hz;i++)c.update(1/hz);return c.currentPose};
test('unsupported data keeps orbit',()=>{
 const c=new VirtualCamera({pose});c.setRoute('low');assert.equal(c.route,'orbit');
 assert.equal(flightDepth([...cloud(-1),NaN,2,3],pose,{}),0);
});
test('flight scale follows model, rejects isolated close outlier',()=>{
 const c=cam();c.setSamples([0,0,.01,...cloud(10)]);assert.equal(c.nearDepth,10);
 for(const z of [.1,1,10,300]){let v=cam(z);v.setRoute('push');v.setAutoEnabled(false);v.scrub(2);assert(Math.abs(tick(v).position.z/z-.4)<1e-6)}
});
test('routes up and down, freeze, limits and recenter',()=>{
 for(const [route,sign] of [['low',-1],['push',0],['rise',1]]){
 const c=cam();c.setRoute(route);c.setAutoEnabled(false);c.scrub(5,2);
 const p=tick(c);assert.equal(Math.sign(p.position.y),sign);assert.equal(p.fov,50);assert.equal(c.progress,1);
 assert.deepEqual(tick(c,5),p);c.recenter();assert.deepEqual(tick(c),pose);
 }});
test('touch takeover and background freeze',()=>{
 const c=cam();c.setRoute('low');tick(c,4);assert(c.progress>0);
 c.setTouchActive(true);c.scrub(.1);const f=c.progress;tick(c,3);assert.equal(c.progress,f);
 c.setTouchActive(false);tick(c);assert.equal(c.progress,f);
 c.setBackground(true);tick(c,3);assert.equal(c.progress,f);
 c.setBackground(false);tick(c,1);assert(c.progress>f);
});
test('frame rate, no accumulated movement',()=>{
 for(const hz of [30,60,120]){const c=cam();c.setRoute('push');tick(c,10,hz);const z=c.progress;tick(c,50,hz);assert(Math.abs(c.progress-z)<1e-7);assert.deepEqual(c.basePose,pose)}
});
test('gyro exits flight, joystick moves within limit',()=>{
 const c=cam();c.setRoute('rise');c.setJoystick(.5,-1,true);tick(c,4);assert.equal(c.progress,1);c.setJoystick(0,0,false);
 c.setGyroEnabled(true);tick(c);assert.equal(c.route,'orbit');assert.equal(c.progress,0);assert(c.gyroEnabled);
});
