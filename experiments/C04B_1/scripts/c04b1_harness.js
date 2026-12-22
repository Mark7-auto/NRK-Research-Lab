// C-04B.1 browser harness: synchronous PlayCanvas render + dual-background coverage mask.
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitFor(pred, timeoutMs = 120000, intervalMs = 50) {
    const start = performance.now();
    while (performance.now() - start < timeoutMs) {
        try {
            const v = pred();
            if (v) return v;
        } catch (e) {}
        await sleep(intervalMs);
    }
    throw new Error('timeout waiting for viewer');
}

function clonePose(pose) {
    return {
        position: { x: pose.position.x, y: pose.position.y, z: pose.position.z },
        angles: { x: pose.angles.x, y: pose.angles.y, z: pose.angles.z },
        distance: pose.distance,
        fov: pose.fov,
    };
}

function writePoseRaw(cam, pose) {
    cam.position.x = pose.position.x;
    cam.position.y = pose.position.y;
    cam.position.z = pose.position.z;
    cam.angles.x = pose.angles.x;
    cam.angles.y = pose.angles.y;
    cam.angles.z = pose.angles.z;
    cam.distance = pose.distance;
    cam.fov = pose.fov;
}

async function init(options = {}) {
    await waitFor(
        () => window.__nrkControls && window.__nrkControls.sampleInfo && window.__nrkControls.sampleInfo().status === 'ready' && window.__nrkControls.cameraManager,
        120000
    );
    const api = window.__nrkControls;
    const viewer = window.__viewer || api.viewer;
    const app = viewer.global.app;
    const cm = viewer.cameraManager || api.cameraManager;
    const cam = cm.camera;
    const canvas = app.graphicsDevice.canvas || api.canvas;
    const device = app.graphicsDevice;
    const gl = device.gl;
    const cameraEntity = app.root.findByName('camera');

    if (!options.keepControllerActive) {
        cm.update = () => {};
    }
    if (!options.keepUI) {
        for (const id of ['nrk-controls', 'ui', 'tooltip']) {
            const el = document.getElementById(id);
            if (el) el.style.display = 'none';
        }
    }

    const basePose = clonePose(api.controller.initialPose);
    writePoseRaw(cam, basePose);
    app.renderNextFrame = true;
    await new Promise((resolve) => app.once('frameend', resolve));

    const origClear = cameraEntity && cameraEntity.camera && cameraEntity.camera.clearColor
        ? cameraEntity.camera.clearColor.clone()
        : null;

    window.__c04b1 = { api, viewer, app, cm, cam, canvas, device, gl, cameraEntity, origClear, basePose, baseUncovered: null };

    return {
        canvas: { width: canvas.width, height: canvas.height, clientWidth: canvas.clientWidth, clientHeight: canvas.clientHeight, dpr: window.devicePixelRatio },
        horizontalFov: cameraEntity && cameraEntity.camera ? cameraEntity.camera.horizontalFov : api.controller.horizontalFov,
        aspect: api.controller.aspect,
        fov: cam.fov,
        sampleCount: api.controller.samples ? api.controller.samples.length / 3 : 0,
        vertexCount: api.sampleInfo().vertexCount,
        jsAnchorDepth: api.controller.anchorDepthApplied,
        jsRiskTier: api.controller.calibration ? api.controller.calibration.riskTier : null,
        jsCalibration: api.controller.calibration,
        jsGyroCalibration: api.controller.gyroCalibration,
    };
}

function setClearColorRgb(r, g, b, a = 1) {
    const s = window.__c04b1;
    const cc = s.cameraEntity && s.cameraEntity.camera && s.cameraEntity.camera.clearColor;
    if (!cc) return false;
    cc.set(r, g, b, a);
    return true;
}

function restoreClearColor() {
    const s = window.__c04b1;
    if (s.origClear && s.cameraEntity && s.cameraEntity.camera) {
        s.cameraEntity.camera.clearColor.copy(s.origClear);
    }
}

async function renderFrameWithBg(pose, r, g, b) {
    const s = window.__c04b1;
    writePoseRaw(s.cam, pose);
    if (r !== undefined) setClearColorRgb(r, g, b, 1);
    const prevAuto = s.app.autoRender;
    s.app.autoRender = false;
    try {
        s.app.render();
        s.gl.finish();
        const w = s.canvas.width;
        const h = s.canvas.height;
        const buf = new Uint8Array(w * h * 4);
        s.gl.readPixels(0, 0, w, h, s.gl.RGBA, s.gl.UNSIGNED_BYTE, buf);
        return { w, h, buf };
    } finally {
        s.app.autoRender = prevAuto;
    }
}

async function uploadBlob(dir, name, blob) {
    const res = await fetch(`/c04b1/save?dir=${encodeURIComponent(dir)}&name=${encodeURIComponent(name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: blob,
    });
    if (!res.ok) throw new Error(`upload failed ${res.status}`);
    return await res.json();
}

async function capturePose(name, pose, dir = 'renders', measureMask = false) {
    const s = window.__c04b1;
    restoreClearColor();
    writePoseRaw(s.cam, pose);
    await new Promise((resolve) => {
        s.app.once('frameend', resolve);
        s.app.renderNextFrame = true;
    });
    const blob = await new Promise((resolve) => {
        s.app.once('frameend', () => s.canvas.toBlob(resolve, 'image/png'));
        s.app.renderNextFrame = true;
    });
    const up = await uploadBlob(dir, name, blob);

    let maskStats = null;
    if (measureMask) {
        const black = await renderFrameWithBg(pose, 0, 0, 0);
        const mag = await renderFrameWithBg(pose, 1, 0, 1);
        restoreClearColor();
        const w = black.w, h = black.h, n = w * h;
        const b = black.buf, m = mag.buf;
        let uncovered05 = 0;
        let uncovered15 = 0;
        let lowAlpha = 0;
        let edgeExposed = 0;
        const covZero = new Uint8Array(n);
        for (let i = 0; i < n; i++) {
            const o = i * 4;
            const dR = Math.max(0, m[o] - b[o]);
            const dB = Math.max(0, m[o + 2] - b[o + 2]);
            const alpha = 1.0 - ((dR + dB) * 0.5) / 255.0;
            if (alpha < 0.05) {
                uncovered05++;
                covZero[i] = 1;
            } else if (alpha < 0.5) {
                lowAlpha++;
            }
            if (alpha < 0.15) uncovered15++;
        }
        const visited = new Uint8Array(n);
        const queue = new Int32Array(n);
        let qh = 0, qt = 0;
        for (let x = 0; x < w; x++) {
            const top = x;
            const bot = (h - 1) * w + x;
            if (covZero[top] && !visited[top]) { visited[top] = 1; queue[qt++] = top; }
            if (covZero[bot] && !visited[bot]) { visited[bot] = 1; queue[qt++] = bot; }
        }
        for (let y = 1; y < h - 1; y++) {
            const l = y * w;
            const r = y * w + (w - 1);
            if (covZero[l] && !visited[l]) { visited[l] = 1; queue[qt++] = l; }
            if (covZero[r] && !visited[r]) { visited[r] = 1; queue[qt++] = r; }
        }
        while (qh < qt) {
            const idx = queue[qh++];
            edgeExposed++;
            const y = (idx / w) | 0;
            const x = idx - y * w;
            if (x > 0) { const nb = idx - 1; if (covZero[nb] && !visited[nb]) { visited[nb] = 1; queue[qt++] = nb; } }
            if (x + 1 < w) { const nb = idx + 1; if (covZero[nb] && !visited[nb]) { visited[nb] = 1; queue[qt++] = nb; } }
            if (y > 0) { const nb = idx - w; if (covZero[nb] && !visited[nb]) { visited[nb] = 1; queue[qt++] = nb; } }
            if (y + 1 < h) { const nb = idx + w; if (covZero[nb] && !visited[nb]) { visited[nb] = 1; queue[qt++] = nb; } }
        }
        const internalHoles = uncovered05 - edgeExposed;
        let newlyExposedTotal = 0;
        let newlyExposedBoundary = 0;
        let newlyExposedHoles = 0;
        if (!s.baseUncovered && dir === 'renders' && name.endsWith('base_zero.png')) {
            s.baseUncovered = new Uint8Array(covZero);
        }
        if (s.baseUncovered && s.baseUncovered.length === n) {
            for (let i = 0; i < n; i++) {
                if (covZero[i] && !s.baseUncovered[i]) {
                    newlyExposedTotal++;
                    if (visited[i]) newlyExposedBoundary++;
                    else newlyExposedHoles++;
                }
            }
        }
        maskStats = {
            width: w,
            height: h,
            totalPixels: n,
            uncovered05Pct: (uncovered05 / n) * 100,
            uncovered15Pct: (uncovered15 / n) * 100,
            boundaryExposedPct: (edgeExposed / n) * 100,
            internalHolePct: (internalHoles / n) * 100,
            newlyExposedTotalPct: (newlyExposedTotal / n) * 100,
            newlyExposedBoundaryPct: (newlyExposedBoundary / n) * 100,
            newlyExposedHolePct: (newlyExposedHoles / n) * 100,
            semiTransparentPct: (lowAlpha / n) * 100,
        };
    }

    return { name, bytes: up.bytes, maskStats };
}

window.__c04b1Api = {
    init,
    capturePose,
    renderFrameWithBg,
    restoreClearColor,
    uploadBlob,
    clonePose,
    writePoseRaw,
};
