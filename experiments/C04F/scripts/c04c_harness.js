// C-04C browser harness: captures fixed-pose RGB PNG + exact multi-background raw RGBA buffers
// (black, magenta, green, white) for exact blending color-space verification & alpha matte extraction.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(pred, timeoutMs = 120000) {
    const t0 = performance.now();
    while (performance.now() - t0 < timeoutMs) {
        try { const v = pred(); if (v) return v; } catch (e) {}
        await sleep(50);
    }
    throw new Error('timeout waiting for viewer');
}
function clonePose(p) {
    return { position: { ...p.position }, angles: { ...p.angles }, distance: p.distance, fov: p.fov };
}
function writePoseRaw(cam, p) {
    cam.position.x = p.position.x; cam.position.y = p.position.y; cam.position.z = p.position.z;
    cam.angles.x = p.angles.x; cam.angles.y = p.angles.y; cam.angles.z = p.angles.z;
    cam.distance = p.distance; cam.fov = p.fov;
}

async function init(options = {}) {
    await waitFor(() => window.__nrkControls && window.__nrkControls.sampleInfo && window.__nrkControls.sampleInfo().status === 'ready' && window.__nrkControls.cameraManager);
    const api = window.__nrkControls;
    const viewer = window.__viewer || api.viewer;
    const app = viewer.global.app;
    const cm = viewer.cameraManager || api.cameraManager;
    const cam = cm.camera;
    const canvas = app.graphicsDevice.canvas || api.canvas;
    const gl = app.graphicsDevice.gl;
    const cameraEntity = app.root.findByName('camera');
    if (!options.keepControllerActive) cm.update = () => {};
    if (!options.keepUI) {
        for (const id of ['nrk-controls', 'ui', 'tooltip']) {
            const el = document.getElementById(id);
            if (el) el.style.display = 'none';
        }
    }
    const basePose = clonePose(api.controller.initialPose);
    writePoseRaw(cam, basePose);
    await new Promise((res) => { app.once('frameend', res); app.renderNextFrame = true; });
    const origClear = cameraEntity?.camera?.clearColor?.clone?.() || null;
    window.__c04c = { api, viewer, app, cm, cam, canvas, gl, cameraEntity, origClear, basePose };
    return {
        width: canvas.width, height: canvas.height,
        horizontalFov: cameraEntity?.camera?.horizontalFov ?? api.controller.horizontalFov,
        fov: cam.fov, aspect: api.controller.aspect,
        toneMapping: app.scene ? app.scene.toneMapping : null,
        gammaCorrection: app.scene ? app.scene.gammaCorrection : null,
        basePose,
        antialias: gl.getContextAttributes ? gl.getContextAttributes().antialias : null,
        preserveDrawingBuffer: gl.getContextAttributes ? gl.getContextAttributes().preserveDrawingBuffer : null,
    };
}

function renderRawRgba(pose, r, g, b) {
    const s = window.__c04c;
    const t0 = performance.now();
    writePoseRaw(s.cam, pose);
    const cc = s.cameraEntity?.camera?.clearColor;
    if (r !== undefined && cc) cc.set(r, g, b, 1);
    const prevAuto = s.app.autoRender;
    s.app.autoRender = false;
    try {
        s.app.render();
        s.gl.finish();
        const tRender = performance.now();
        const w = s.canvas.width, h = s.canvas.height;
        const buf = new Uint8Array(w * h * 4);
        s.gl.readPixels(0, 0, w, h, s.gl.RGBA, s.gl.UNSIGNED_BYTE, buf);
        const tRead = performance.now();
        // Flip Y from WebGL bottom-left to PNG top-left
        const out = new Uint8Array(w * h * 4);
        const row = w * 4;
        for (let y = 0; y < h; y++) {
            out.set(buf.subarray((h - 1 - y) * row, (h - y) * row), y * row);
        }
        return { w, h, rgba: out, renderMs: tRender - t0, readMs: tRead - tRender };
    } finally {
        s.app.autoRender = prevAuto;
    }
}

async function uploadBin(dir, name, buf) {
    const res = await fetch(`/c04c/save?dir=${encodeURIComponent(dir)}&name=${encodeURIComponent(name)}`, {
        method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: buf,
    });
    if (!res.ok) throw new Error(`upload failed ${res.status}`);
    return await res.json();
}

async function rgbaToPngAndSave(dir, name, w, h, rgba) {
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    const ctx = c.getContext('2d');
    ctx.putImageData(new ImageData(new Uint8ClampedArray(rgba), w, h), 0, 0);
    const blob = await new Promise((res) => c.toBlob(res, 'image/png'));
    for(let i=0;i<4;i++){
        try { return await uploadBin(dir,name,blob); }
        catch(e) { if(i===3) throw e; await sleep(250*(i+1)); }
    }
}

async function capturePoseBundle(tag, pose, saveExtraBgs = false) {
    const s = window.__c04c;
    // Wait for logical camera -> entity update and stable transform before readback.
    writePoseRaw(s.cam, pose);
    const matrix = () => [...s.cameraEntity.getWorldTransform().data,
        ...s.cameraEntity.camera.projectionMatrix.data].join(',');
    let last = '', stable = 0;
    for (let i=0; i<12 && stable<2; i++) {
        await new Promise(resolve => {
            s.app.once('frameend', resolve);
            s.app.renderNextFrame = true;
        });
        const now = matrix();
        stable = now === last ? stable+1 : 0;
        last = now;
    }
    if (stable<2) throw Error('unstable camera '+tag);
    const cc = s.cameraEntity.camera.clearColor;
    cc.copy(s.origClear);
    // Capture every background before yielding for PNG encoding.
    const def = renderRawRgba(pose);
    const blk = renderRawRgba(pose, 0, 0, 0);
    const mag = renderRawRgba(pose, 1, 0, 1);
    const grn = saveExtraBgs && renderRawRgba(pose, 0, 1, 0);
    const wht = saveExtraBgs && renderRawRgba(pose, 1, 1, 1);
    cc.copy(s.origClear);
    if (last !== matrix()) throw Error('pose changed '+tag);
    await rgbaToPngAndSave('renders', tag+'__p0.png', def.w, def.h, def.rgba);
    await rgbaToPngAndSave('masks', tag+'__blk.png', blk.w, blk.h, blk.rgba);
    await rgbaToPngAndSave('masks', tag+'__mag.png', mag.w, mag.h, mag.rgba);
    let extraStats = null;
    if (saveExtraBgs) {
        await rgbaToPngAndSave('masks', `${tag}__grn.png`, grn.w, grn.h, grn.rgba);
        await rgbaToPngAndSave('masks', `${tag}__wht.png`, wht.w, wht.h, wht.rgba);
        // Check color-space consistency on semi-transparent pixels in-browser
        const srgbToLin = (v) => v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
        let semiCount = 0, errSrgb = 0, errLin = 0, maxMagGrnDiff = 0;
        for (let i = 0; i < blk.w * blk.h; i++) {
            const o = i * 4;
            const dRw = (wht.rgba[o] - blk.rgba[o]) / 255;
            const dGw = (wht.rgba[o + 1] - blk.rgba[o + 1]) / 255;
            const dBw = (wht.rgba[o + 2] - blk.rgba[o + 2]) / 255;
            const tAvg = (dRw + dGw + dBw) / 3;
            if (tAvg > 0.15 && tAvg < 0.85) {
                semiCount++;
                const tMagR = (mag.rgba[o] - blk.rgba[o]) / 255;
                const tGrnG = (grn.rgba[o + 1] - blk.rgba[o + 1]) / 255;
                const diffMG = Math.abs(tMagR - tGrnG);
                if (diffMG > maxMagGrnDiff) maxMagGrnDiff = diffMG;
                // Compare white channel transparency vs magenta/green in sRGB vs linear
                const tLinW = srgbToLin(wht.rgba[o] / 255) - srgbToLin(blk.rgba[o] / 255);
                const tLinM = srgbToLin(mag.rgba[o] / 255) - srgbToLin(blk.rgba[o] / 255);
                const tLinG = srgbToLin(grn.rgba[o + 1] / 255) - srgbToLin(blk.rgba[o + 1] / 255);
                errSrgb += Math.abs(dRw - tMagR) + Math.abs(dGw - tGrnG);
                errLin += Math.abs(tLinW - tLinM) + Math.abs(tLinW - tLinG);
            }
        }
        extraStats = { semiCount, meanErrSrgb: semiCount ? errSrgb / semiCount : 0, meanErrLin: semiCount ? errLin / semiCount : 0, maxMagGrnDiff };
    }
    if (s.origClear) s.cameraEntity.camera.clearColor.copy(s.origClear);
    return {
        width: def.w, height: def.h,
        renderMs: def.renderMs, readMs: def.readMs,
        extraStats,
    };
}

window.__c04cApi = { init, renderRawRgba, capturePoseBundle, writePoseRaw, clonePose };
