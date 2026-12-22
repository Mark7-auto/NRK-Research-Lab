// C-04A experiment harness. Injected at runtime after the unmodified production
// viewer is ready; it never edits production viewer files or the source PLY.

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitFor(pred, timeoutMs = 120000, intervalMs = 100) {
    const start = performance.now();
    while (performance.now() - start < timeoutMs) {
        try {
            const v = pred();
            if (v) return v;
        } catch (e) { /* wait */ }
        await sleep(intervalMs);
    }
    throw new Error('timeout waiting for viewer');
}

function clonePose(pose) {
    return {
        position: { x: pose.position.x, y: pose.position.y, z: pose.position.z },
        angles: { x: pose.angles.x, y: pose.angles.y, z: pose.angles.z },
        distance: pose.distance,
        fov: pose.fov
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

function percentile(values, p) {
    if (!values.length) return null;
    const s = values.slice().sort((a, b) => a - b);
    const idx = Math.min(s.length - 1, Math.max(0, Math.floor(p * (s.length - 1))));
    return s[idx];
}

function summarize(values) {
    if (!values.length) return null;
    const sorted = values.slice().sort((a, b) => a - b);
    const sum = sorted.reduce((a, b) => a + b, 0);
    return {
        n: sorted.length,
        mean: sum / sorted.length,
        min: sorted[0],
        p50: percentile(sorted, 0.5),
        p95: percentile(sorted, 0.95),
        p99: percentile(sorted, 0.99),
        max: sorted[sorted.length - 1]
    };
}

async function init() {
    await waitFor(() => window.__nrkControls && window.__nrkControls.sampleInfo && window.__nrkControls.sampleInfo().status === 'ready' && window.__nrkControls.cameraManager, 120000);
    const api = window.__nrkControls;
    const viewer = window.__viewer || api.viewer;
    const app = viewer.global.app;
    const cm = window.__viewer.cameraManager || api.cameraManager;
    const cam = cm.camera;
    const canvas = app.graphicsDevice.canvas || api.canvas;
    const device = app.graphicsDevice;
    const gl = device.gl;

    // Freeze the production controller and take manual control of cameraManager.camera.
    cm.update = () => {};
    const basePose = clonePose(api.controller.initialPose);
    const initialPose = clonePose(api.controller.initialPose);
    const baseBefore = {
        position: { x: cam.position.x, y: cam.position.y, z: cam.position.z },
        angles: { x: cam.angles.x, y: cam.angles.y, z: cam.angles.z },
        distance: cam.distance,
        fov: cam.fov
    };

    // Clean evidence renders: no viewer UI or experiment controls in screenshots.
    for (const id of ['nrk-controls', 'ui', 'tooltip']) {
        const el = document.getElementById(id);
        if (el) el.style.display = 'none';
    }

    writePoseRaw(cam, basePose);
    app.renderNextFrame = true;
    await new Promise((resolve) => app.once('frameend', resolve));
    await sleep(60);
    writePoseRaw(cam, basePose);
    app.renderNextFrame = true;
    await new Promise((resolve) => app.once('frameend', resolve));

    let debugInfo = null;
    try {
        const ext = gl.getExtension('WEBGL_debug_renderer_info');
        debugInfo = {
            vendor: ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR),
            renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
            version: gl.getParameter(gl.VERSION),
            maxTextureSize: gl.getParameter(gl.MAX_TEXTURE_SIZE)
        };
    } catch (e) { /* ignore */ }

    const state = {
        api,
        viewer,
        app,
        cm,
        cam,
        canvas,
        device,
        gl,
        basePose,
        initialPose,
        baseBefore,
        debugInfo,
        defaultAutoRender: !!app.autoRender,
        peakJsHeap: 0,
        memorySamples: [],
        info: {
            url: location.href,
            canvas: { width: canvas.width, height: canvas.height, clientWidth: canvas.clientWidth, clientHeight: canvas.clientHeight, dpr: window.devicePixelRatio },
            basePose,
            baseBefore,
            fov: cam.fov,
            sampleCount: api.controller.samples ? api.controller.samples.length / 3 : 0,
            vertexCount: api.sampleInfo().vertexCount,
            horizontalFov: api.controller.horizontalFov,
            aspect: api.controller.aspect,
            device: debugInfo,
            crossOriginIsolated: !!window.crossOriginIsolated,
            viewerKeys: Object.keys(viewer),
            appKeys: Object.keys(app).slice(0, 80),
            controllerBase: clonePose(api.controller.basePose || basePose)
        }
    };
    window.__c04a = state;
    return state.info;
}

function setPoseRaw(pose) {
    const s = window.__c04a;
    writePoseRaw(s.cam, pose);
    s.app.renderNextFrame = true;
}

async function waitFrameEnd() {
    const s = window.__c04a;
    await new Promise((resolve) => s.app.once('frameend', resolve));
}

async function setPoseSettled(pose, frames = 2) {
    const s = window.__c04a;
    for (let i = 0; i < frames; i++) {
        writePoseRaw(s.cam, pose);
        const p = new Promise((resolve) => s.app.once('frameend', resolve));
        s.app.renderNextFrame = true;
        await p;
    }
}

async function captureCanvasPng() {
    const s = window.__c04a;
    return await new Promise((resolve) => {
        s.app.once('frameend', () => {
            resolve(s.canvas.toDataURL('image/png'));
        });
        s.app.renderNextFrame = true;
    });
}

async function uploadBlob(dir, name, blob) {
    const res = await fetch(`/c04a/save?dir=${encodeURIComponent(dir)}&name=${encodeURIComponent(name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: blob
    });
    if (!res.ok) throw new Error(`upload failed ${res.status} ${await res.text()}`);
    return await res.json();
}

async function uploadDataUrl(dir, name, dataUrl) {
    const blob = await (await fetch(dataUrl)).blob();
    return await uploadBlob(dir, name, blob);
}

async function uploadJson(dir, name, obj) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' });
    return await uploadBlob(dir, name, blob);
}

function readMemory() {
    const s = window.__c04a;
    const m = performance.memory;
    const win = window;
    const sample = {
        t: performance.now(),
        usedJSHeapSize: m ? m.usedJSHeapSize : null,
        totalJSHeapSize: m ? m.totalJSHeapSize : null,
        jsHeapSizeLimit: m ? m.jsHeapSizeLimit : null
    };
    if (sample.usedJSHeapSize !== null) {
        // A separate non-standard Chrome field is not assumed; track max sampled heap.
        if (sample.usedJSHeapSize > s.peakJsHeap) s.peakJsHeap = sample.usedJSHeapSize;
        s.memorySamples.push(sample);
        if (s.memorySamples.length > 2000) s.memorySamples.splice(0, 1000);
    }
    return sample;
}

async function capturePose(name, pose, dir = 'renders') {
    await setPoseSettled(pose, 2);
    const dataUrl = await captureCanvasPng();
    const uploaded = await uploadDataUrl(dir, name, dataUrl);
    return { name, bytes: uploaded.bytes, pose: clonePose(pose) };
}

async function benchmarkPose(pose, frames = 40, syncFrames = 12) {
    const s = window.__c04a;
    await setPoseSettled(pose, 2);
    const memBefore = readMemory();
    const prevAuto = s.app.autoRender;
    const prevForce = s.viewer.forceRenderNextFrame;
    const cpuTimes = [];
    const syncTimes = [];
    const rafIntervals = [];
    let lastRaf = 0;
    let framesSeen = 0;
    let peakHeap = 0;
    let vramStats = [];
    let glError = null;
    const px = new Uint8Array(4);
    const onEnd = () => {
        readMemory();
        try {
            if (s.app.stats && s.app.stats.vram) {
                vramStats.push(JSON.parse(JSON.stringify(s.app.stats.vram)));
            }
        } catch (e) { /* ignore */ }
    };

    s.app.autoRender = false;
    try {
        // Force a real render + GPU synchronization. app.stats.frame fields are
        // timestamps/counters in this build, not usable per-frame durations.
        // No requestAnimationFrame: background tabs throttle rAF, which measures
        // timer cadence rather than render cost.
        const warmup = 2;
        const total = Math.max(syncFrames, 0) + warmup;
        for (let i = 0; i < total; i++) {
            const t0 = performance.now();
            s.app.render();
            const t1 = performance.now();
            s.gl.finish();
            s.gl.readPixels(0, 0, 1, 1, s.gl.RGBA, s.gl.UNSIGNED_BYTE, px);
            const t2 = performance.now();
            if (i >= warmup) {
                cpuTimes.push(t1 - t0);
                syncTimes.push(t2 - t0);
                framesSeen++;
            }
            const m = readMemory();
            if (m.usedJSHeapSize !== null && m.usedJSHeapSize > peakHeap) peakHeap = m.usedJSHeapSize;
        }
        const m = readMemory();
        if (m.usedJSHeapSize !== null && m.usedJSHeapSize > peakHeap) peakHeap = m.usedJSHeapSize;
    } finally {
        if (s.app) {
            s.app.autoRender = prevAuto;
            s.app.off('frameend', onEnd);
        }
        s.viewer.forceRenderNextFrame = prevForce;
        readMemory();
    }
    return {
        label: pose.label || null,
        framesSeen,
        rafIntervalMs: summarize(rafIntervals),
        fpsMeanFromRaf: rafIntervals.length ? 1000 / (rafIntervals.reduce((a, b) => a + b, 0) / rafIntervals.length) : null,
        directRenderCpuMs: summarize(cpuTimes),
        directRenderSyncMs: summarize(syncTimes),
        jsHeapBefore: memBefore.usedJSHeapSize,
        jsHeapPeak: peakHeap,
        jsHeapPeakTracked: s.peakJsHeap,
        vramStats: vramStats.length ? vramStats[vramStats.length - 1] : null,
        glError
    };
}

async function measureMemory() {
    try {
        const m = await performance.measureUserAgentSpecificMemory();
        return { bytes: m.bytes, breakdown: m.breakdown };
    } catch (e) {
        return { error: String(e) };
    }
}

async function runCapturePlan(sample) {
    const s = window.__c04a;
    const planRes = await fetch(`/c04a/data/${sample}_browser_plan.json`, { cache: 'no-store' });
    if (!planRes.ok) throw new Error(`plan fetch failed ${planRes.status}`);
    const plan = await planRes.json();
    const out = { sample, info: s.info, renders: [], benchmarks: [] };
    for (const item of plan.renders || []) {
        const r = await capturePose(item.name, item.pose, item.dir || 'renders');
        out.renders.push(r);
    }
    for (const item of plan.benchmarks || []) {
        const b = await benchmarkPose(item.pose, item.frames || 40, item.syncFrames === undefined ? 10 : item.syncFrames);
        b.name = item.name;
        b.targetPct = item.targetPct;
        b.pose = clonePose(item.pose);
        out.benchmarks.push(b);
    }
    out.peakJsHeap = s.peakJsHeap;
    out.memorySamples = s.memorySamples.slice(-50);
    out.processMemory = await measureMemory();
    await uploadJson('data', `${sample}_browser_results.json`, out);
    return {
        sample,
        renders: out.renders.map((r) => ({ name: r.name, bytes: r.bytes })),
        benchmarkSummary: out.benchmarks.map((b) => ({
            name: b.name, targetPct: b.targetPct,
            rafP50: b.rafIntervalMs && b.rafIntervalMs.p50,
            fpsMean: b.fpsMeanFromRaf,
            directRenderCpuP50: b.directRenderCpuMs && b.directRenderCpuMs.p50,
            directRenderSyncP50: b.directRenderSyncMs && b.directRenderSyncMs.p50,
            jsHeapPeak: b.jsHeapPeak
        })),
        processMemory: out.processMemory,
        peakJsHeap: out.peakJsHeap
    };
}

function interpolatePose(a, b, t) {
    return {
        position: {
            x: a.position.x + (b.position.x - a.position.x) * t,
            y: a.position.y + (b.position.y - a.position.y) * t,
            z: a.position.z + (b.position.z - a.position.z) * t
        },
        angles: {
            x: a.angles.x + (b.angles.x - a.angles.x) * t,
            y: a.angles.y + (b.angles.y - a.angles.y) * t,
            z: a.angles.z + (b.angles.z - a.angles.z) * t
        },
        distance: a.distance + (b.distance - a.distance) * t,
        fov: a.fov + (b.fov - a.fov) * t
    };
}

async function recordSweep(spec) {
    const s = window.__c04a;
    const comp = document.createElement('canvas');
    comp.width = s.canvas.width;
    comp.height = s.canvas.height;
    const ctx = comp.getContext('2d');
    const fps = spec.fps || 24;
    const stream = comp.captureStream(fps);
    let mimeType = 'video/webm;codecs=vp9';
    if (!MediaRecorder.isTypeSupported(mimeType)) mimeType = 'video/webm;codecs=vp8';
    if (!MediaRecorder.isTypeSupported(mimeType)) mimeType = 'video/webm';
    const rec = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: spec.bitrate || 6000000 });
    const chunks = [];
    rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
    const stopped = new Promise((resolve) => { rec.onstop = resolve; });

    const keys = spec.keys;
    const holdMs = spec.holdMs || 1200;
    const transMs = spec.transitionMs || 1500;
    let currentLabel = keys[0].label;
    const totalMs = keys.length * holdMs + (keys.length - 1) * transMs + 500;

    function computePose(elapsed) {
        let cursor = 0;
        let idx = 0;
        while (idx < keys.length - 1) {
            if (elapsed < cursor + holdMs) {
                currentLabel = keys[idx].label;
                return keys[idx].pose;
            }
            cursor += holdMs;
            if (elapsed < cursor + transMs) {
                const t = (elapsed - cursor) / transMs;
                const eased = t * t * (3 - 2 * t);
                currentLabel = `${keys[idx].label} -> ${keys[idx + 1].label} (${(eased * 100).toFixed(0)}%)`;
                return interpolatePose(keys[idx].pose, keys[idx + 1].pose, eased);
            }
            cursor += transMs;
            idx++;
        }
        currentLabel = keys[keys.length - 1].label;
        return keys[keys.length - 1].pose;
    }

    const prevAuto = s.app.autoRender;
    const prevForce = s.viewer.forceRenderNextFrame;
    s.app.autoRender = true;

    const start = performance.now();
    let running = true;
    const onFrameEnd = () => {
        if (!running) return;
        try {
            ctx.drawImage(s.canvas, 0, 0);
            const W = comp.width, H = comp.height;
            const barH = Math.max(54, Math.round(H * 0.078));
            ctx.fillStyle = 'rgba(8, 10, 14, 0.78)';
            ctx.fillRect(0, 0, W, barH);
            ctx.fillStyle = '#ffffff';
            ctx.font = `600 ${Math.round(barH * 0.36)}px "Microsoft YaHei", "Segoe UI", Arial, sans-serif`;
            ctx.textBaseline = 'middle';
            ctx.fillText(spec.title || 'C-04A', Math.round(W * 0.018), Math.round(barH * 0.34));
            ctx.font = `500 ${Math.round(barH * 0.30)}px "Microsoft YaHei", "Segoe UI", Arial, sans-serif`;
            ctx.fillStyle = '#c9e6ff';
            ctx.fillText(currentLabel, Math.round(W * 0.018), Math.round(barH * 0.72));
            ctx.fillStyle = '#9aa4b2';
            ctx.font = `400 ${Math.round(barH * 0.24)}px "Segoe UI", Arial, sans-serif`;
            ctx.textAlign = 'right';
            ctx.fillText('Desktop Chrome  |  unmodified production viewer  |  real PLY  |  P0 anchor orbit', W - Math.round(W * 0.018), Math.round(barH * 0.5));
            ctx.textAlign = 'left';
        } catch (e) { /* ignore draw errors */ }
    };
    s.app.on('frameend', onFrameEnd);

    const drive = () => {
        if (!running) return;
        const elapsed = performance.now() - start;
        const pose = computePose(elapsed);
        writePoseRaw(s.cam, pose);
        s.app.renderNextFrame = true;
        if (elapsed < totalMs) requestAnimationFrame(drive);
        else {
            running = false;
            setTimeout(() => { try { rec.stop(); } catch (e) { /* ignore */ } }, 250);
        }
    };

    ctx.fillStyle = '#0b0b10';
    ctx.fillRect(0, 0, comp.width, comp.height);
    rec.start(250);
    requestAnimationFrame(drive);
    try {
        await stopped;
    } finally {
        running = false;
        s.app.off('frameend', onFrameEnd);
        s.app.autoRender = prevAuto;
        s.viewer.forceRenderNextFrame = prevForce;
        try { stream.getTracks().forEach((t) => t.stop()); } catch (e) { /* ignore */ }
    }
    const blob = new Blob(chunks, { type: mimeType });
    const uploaded = await uploadBlob('videos', spec.name, blob);
    await uploadJson('data', spec.name.replace(/\.webm$/, '.json'), {
        name: spec.name, mimeType, bytes: uploaded.bytes, durationMs: totalMs, keys: keys.map((k) => ({ label: k.label, pose: k.pose })), title: spec.title, fps
    });
    return { name: spec.name, bytes: uploaded.bytes, mimeType, durationMs: totalMs };
}

async function setPoseAndCaptureDebug(pose) {
    await setPoseSettled(pose, 3);
    const dataUrl = await captureCanvasPng();
    return { dataUrlPrefix: dataUrl.slice(0, 32), length: dataUrl.length };
}

async function exportViewerData(sample) {
    const s = window.__c04a;
    const c = s.api.controller;
    const st = s.api.getState();
    const data = {
        sample,
        viewport: { width: s.canvas.width, height: s.canvas.height, dpr: window.devicePixelRatio },
        aspect: c.aspect,
        horizontalFov: c.horizontalFov,
        basePose: clonePose(c.basePose),
        initialPose: clonePose(c.initialPose),
        fov: c.basePose.fov,
        sampleCount: c.samples.length / 3,
        samples: Array.from(c.samples),
        controllerState: st,
        info: s.info
    };
    await uploadJson('data', `${sample}_viewer_data.json`, data);
    return { sample, sampleCount: data.sampleCount, aspect: data.aspect, horizontalFov: data.horizontalFov, fov: data.fov, basePose: data.basePose, calibration: st.auto && st.auto.calibration, gyroCalibration: st.gyro && st.gyro.calibration };
}

async function runPlanChunk(sample, kind, start, end) {
    const planRes = await fetch(`/c04a/data/${sample}_browser_plan.json`, { cache: 'no-store' });
    if (!planRes.ok) throw new Error(`plan fetch failed ${planRes.status}`);
    const plan = await planRes.json();
    const all = kind === 'renders' ? (plan.renders || []) : kind === 'benchmarks' ? (plan.benchmarks || []) : null;
    if (!all) throw new Error(`bad kind ${kind}`);
    const items = all.slice(start, end);
    const out = [];
    for (let j = 0; j < items.length; j++) {
        const item = items[j];
        const index = start + j;
        if (kind === 'renders') {
            const flat = item.name.replace(/\.png$/, '');
            out.push({ index, ...(await capturePose(`${sample}__${flat}.png`, item.pose, 'renders')) });
        } else {
            const b = await benchmarkPose(item.pose, item.frames || 40, item.syncFrames === undefined ? 10 : item.syncFrames);
            out.push({ index, ...b, name: item.name, targetPct: item.targetPct, pose: clonePose(item.pose) });
        }
    }
    const payload = { sample, kind, start, end, total: all.length, items: out, peakJsHeap: window.__c04a.peakJsHeap };
    const uploaded = await uploadJson('data', `${sample}_browser_${kind}_${start}_${end}.json`, payload);
    return {
        sample, kind, start, end, count: out.length, bytes: uploaded.bytes,
        names: out.map((r) => r.name),
        times: kind === 'benchmarks' ? out.map((r) => ({
            name: r.name,
            cpuP50: r.directRenderCpuMs && r.directRenderCpuMs.p50,
            syncP50: r.directRenderSyncMs && r.directRenderSyncMs.p50,
            fps: r.fpsMeanFromRaf,
            heapPeak: r.jsHeapPeak
        })) : undefined
    };
}

window.__c04aApi = {
    init,
    info: () => window.__c04a && window.__c04a.info,
    setPose: async (pose) => { await setPoseSettled(pose, 2); return { pose: clonePose(window.__c04a.cam) }; },
    capturePose,
    benchmarkPose,
    runCapturePlan,
    runPlanChunk,
    recordSweep,
    uploadJson,
    readMemory,
    measureMemory,
    captureCanvasPng,
    setPoseAndCaptureDebug,
    exportViewerData,
    samples: () => Array.from(window.__c04a.api.controller.samples).slice(0, 12)
};
