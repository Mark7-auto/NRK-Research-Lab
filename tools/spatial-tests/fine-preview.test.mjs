import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import {
    VirtualCamera, passiveReference, boundedSwing, viewTans, AUTO_MAX_SWING_DEG,
    GYRO_CAMERA_LIMIT_DEG, projectPoint, orbitPoseAroundAnchor
} from '../../ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/virtual-camera.js';

const pose = { position: {x:0,y:0,z:0}, angles: {x:0,y:180,z:0}, distance:5, fov:17 };
function scene(near, multiplier = 1.6, width = 1) {
    const {tanH, tanV} = viewTans({fov:pose.fov, aspect:1.5, horizontalFov:true});
    const points = [];
    for (let i=0; i<48; ++i) for (let j=0; j<48; ++j) {
        const z = (i+j)%2 ? near : near*multiplier;
        points.push(z*tanH*((i+.5)/24-1)*width, z*tanV*((j+.5)/24-1), z);
    }
    return new VirtualCamera({pose, aspect:1.5, samples:points, preset:'strong'});
}

test('distant anchor requires broad support and leaves the manual focus intact', () => {
    const broad = scene(200);
    assert.equal(passiveReference(broad).distance, 200);
    assert.equal(broad.basePose.distance, 5);
    assert.equal(passiveReference(scene(200, 1.6, .1)).distance, 5);
    assert.equal(passiveReference(scene(6)).distance, 5);
});

test('long lens displacement is limited at both peaks and on both axes', () => {
    const c = scene(200, 1.04);
    const base = passiveReference(c);
    for (const [axis,limit] of [['horizontal',AUTO_MAX_SWING_DEG],['vertical',GYRO_CAMERA_LIMIT_DEG]]) {
        const swing = boundedSwing(c, .01, axis, limit);
        assert.ok(swing && swing.amplitudeDeg > 0 && swing.amplitudeDeg <= limit);
        for (const sign of [-1,1]) {
            const end = orbitPoseAroundAnchor(base, sign*swing.yawDeg, sign*swing.pitchDeg);
            const displacements = [];
            for (let i=0; i<c.samples.length; i+=3) {
                const pt = c.samples.slice(i,i+3);
                const p = projectPoint(base,c.view,...pt);
                const q = projectPoint(end,c.view,...pt);
                displacements.push(Math.abs(axis==='vertical' ? q.v-p.v : q.u-p.u)/2);
            }
            displacements.sort((a,b) => a-b);
            assert.ok(displacements[Math.floor(.95*displacements.length)] <= swing.budget + 1e-6);
        }
    }
});

// Exercise the scripts actually embedded in the preview, including the ready-state barrier.
const source = readFileSync(new URL('../../ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/java/com/sharp/qnn/ui/preview/PreviewPose.kt',import.meta.url),'utf8');
const scripts = Object.fromEntries([...source.matchAll(/private val (\w+) = """([\s\S]+?)"""/g)].map(m => [m[1],m[2]]));
for (const route of ['orbit','push','low','rise','slide']) {
    test('compensation switch preserves the displayed pose and releases on touch: '+route, () => {
        const original = scene(5);
        original.setRoute(route);
        original.scrub(.27,.09);
        for (let i=0;i<48;i++) original.update(1/60);
        const expected = structuredClone(original.currentPose);
        const snapshot = runInNewContext(scripts.snapshot, {window:{__nrkControls:{controller:original}}});
        assert.equal(snapshot.length,14);
        const controller = scene(5.4);
        const camera = structuredClone(pose);
        const handlers = new Map();
        let status = 'loading';
        const win = {
            __nrkControls:{controller,cameraManager:{camera},sampleInfo:()=>({status}),
                viewer:{global:{app:{}}},refreshUI(){}},
            addEventListener:(event,fn)=>handlers.set(event,fn),
            removeEventListener:event=>handlers.delete(event)
        };
        const restore = () => runInNewContext(scripts.restore.replace('__POSE__',JSON.stringify(snapshot)),{window:win});
        assert.equal(restore(),0);
        status='ready';
        assert.equal(restore(),1);
        assert.equal(restore(),1);
        assert.equal(controller.route,route);
        assert.equal(controller.preset,'strong');
        assert.deepEqual(camera,expected);
        assert.equal(JSON.stringify(controller.update(.1)),JSON.stringify(expected));
        handlers.get('pointerdown')();
        assert.equal(handlers.size,0);
        assert.equal(controller.autoEnabled,true);
        assert.ok(Number.isFinite(controller.update(1/60).position.z));
    });
}
