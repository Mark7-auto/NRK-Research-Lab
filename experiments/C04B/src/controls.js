// Experimental C-04B controls.js (isolated in experiments/C04B/src; production file untouched).
// Adds PLY opacity + scale_0..2 streaming extraction for adaptive anchor & macro risk detection.
import {
    VirtualCamera,
    poseFromCamera,
    AUTO_PRESETS,
    AUTO_PRESET_LABELS,
    AUTO_TARGET_PARALLAX
} from './virtual-camera.js';

const LS_JOY = 'nrk_joystick_hidden';
const LS_MODE = 'nrk_single_mode';
const PLY_SAMPLE_POINTS = 4096;
const SENSOR_PROBE_MS = 1800;
const SENSOR_STALE_MS = 1500;
const SENSOR_WATCH_INTERVAL_MS = 400;
const WHEEL_RELEASE_MS = 220;

function loadPref(key, fallback) {
    try {
        const v = localStorage.getItem(key);
        return v === null ? fallback : v;
    } catch (e) {
        return fallback;
    }
}

function savePref(key, value) {
    try {
        localStorage.setItem(key, value);
    } catch (e) { /* ignore */ }
}

export function initControls(viewer) {
    let attempts = 0;
    const start = () => {
        const cameraManager = viewer && viewer.cameraManager;
        const canvas = viewer?.global?.app?.graphicsDevice?.canvas || document.querySelector('canvas');
        if (!cameraManager || !canvas) {
            if (++attempts > 600) return;
            setTimeout(start, 100);
            return;
        }
        setupControls(viewer, cameraManager, canvas);
    };
    start();
}

function orientationAngle() {
    try {
        if (window.screen && screen.orientation && Number.isFinite(screen.orientation.angle)) {
            return screen.orientation.angle;
        }
        if (Number.isFinite(window.orientation)) return window.orientation;
    } catch (e) { /* ignore */ }
    return 0;
}

function sigmoid(x) {
    if (x >= 0) return 1 / (1 + Math.exp(-Math.min(x, 80)));
    const ex = Math.exp(Math.max(x, -80));
    return ex / (1 + ex);
}

function setupControls(viewer, cameraManager, canvas) {
    const cam = cameraManager.camera;
    const cameraEntity = (() => {
        try { return viewer?.global?.app?.root?.findByName?.('camera'); } catch (e) { return null; }
    })();

    const root = document.createElement('div');
    root.id = 'nrk-controls';
    root.innerHTML = [
        '<div id="nrk-dock">',
        '  <div id="nrk-tools">',
        '    <button id="nrk-auto-toggle" type="button"></button>',
        '    <button id="nrk-gyro-toggle" type="button"></button>',
        '    <button id="nrk-intensity-toggle" type="button"></button>',
        '    <button id="nrk-recenter" type="button"></button>',
        '    <button id="nrk-gyro-calibrate" type="button">重新校准</button>',
        '    <button id="nrk-gyro-mode" type="button"></button>',
        '    <button id="nrk-joystick-toggle" type="button"></button>',
        '    <button id="nrk-mode-toggle" type="button"></button>',
        '  </div>',
        '  <div id="nrk-joystick-base" aria-label="移动摇杆"><div id="nrk-knob"></div></div>',
        '</div>',
        '<div id="nrk-hint"></div>'
    ].join('\n');
    document.body.appendChild(root);

    const joystickToggle = document.getElementById('nrk-joystick-toggle');
    const modeToggle = document.getElementById('nrk-mode-toggle');
    const autoToggle = document.getElementById('nrk-auto-toggle');
    const gyroToggle = document.getElementById('nrk-gyro-toggle');
    const intensityToggle = document.getElementById('nrk-intensity-toggle');
    const recenterButton = document.getElementById('nrk-recenter');
    const gyroCalibrateButton = document.getElementById('nrk-gyro-calibrate');
    const gyroModeButton = document.getElementById('nrk-gyro-mode');
    const joyBase = document.getElementById('nrk-joystick-base');
    const joyKnob = document.getElementById('nrk-knob');
    const hint = document.getElementById('nrk-hint');

    let singleMode = loadPref(LS_MODE, 'rotate');
    let joyHidden = loadPref(LS_JOY, '0') === '1';
    if (singleMode !== 'rotate' && singleMode !== 'pan') singleMode = 'rotate';

    const supportSensor = typeof window.DeviceOrientationEvent !== 'undefined';
    const controller = new VirtualCamera({
        pose: poseFromCamera(cam),
        aspect: Math.max(1e-3, (canvas.clientWidth || canvas.width || 1) / Math.max(1, canvas.clientHeight || canvas.height || 1)),
        horizontalFov: (() => {
            try {
                const hf = cameraEntity?.camera?.horizontalFov;
                if (typeof hf === 'boolean') return hf;
            } catch (e) {}
            return (canvas.clientWidth || 0) > (canvas.clientHeight || 0);
        })(),
        autoEnabled: true,
        gyroEnabled: false,
        sensorAvailable: supportSensor
    });
    if (!supportSensor) controller.setSensorAvailability(false, 'unsupported');

    function syncView() {
        const width = canvas.clientWidth || canvas.width || window.innerWidth || 1;
        const height = canvas.clientHeight || canvas.height || window.innerHeight || 1;
        const aspect = Math.max(1e-3, width / Math.max(1, height));
        let horizontalFov = aspect > 1;
        try {
            const hf = cameraEntity?.camera?.horizontalFov;
            if (typeof hf === 'boolean') horizontalFov = hf;
        } catch (e) {}
        controller.setView(aspect, horizontalFov);
    }
    syncView();

    const joy = { x: 0, y: 0, active: false };
    let joyPointerId = null;
    let joyCenter = { x: 0, y: 0 };
    let joyMax = 34;

    function showHint(ms, text) {
        hint.textContent = text || 'C-04B 自适应空间摄影机';
        hint.classList.add('show');
        window.clearTimeout(showHint._t);
        showHint._t = window.setTimeout(() => hint.classList.remove('show'), ms || 3600);
    }

    function refreshButtons() {
        root.classList.toggle('nrk-joy-hidden', joyHidden);
        joystickToggle.textContent = joyHidden ? '显示摇杆' : '隐藏摇杆';
        modeToggle.textContent = singleMode === 'rotate' ? '单指: 旋转' : '单指: 平移';
        autoToggle.textContent = controller.autoEnabled ? '自动运镜: 开' : '自动运镜: 关';
        autoToggle.classList.toggle('nrk-on', controller.autoEnabled);
        gyroToggle.textContent = !controller.sensorAvailable ? '陀螺仪: 不可用' : (controller.gyroEnabled ? '陀螺仪: 开' : '陀螺仪: 关');
        gyroToggle.classList.toggle('nrk-on', controller.gyroEnabled);
        const gyroMode = controller.gyroPendingMode || controller.gyroMotionMode;
        gyroModeButton.textContent = gyroMode === 'orbit' ? '陀螺: 空间环绕' : '陀螺: 原地旋转';
        intensityToggle.textContent = `强度: ${AUTO_PRESET_LABELS[controller.preset] || controller.preset}`;
        recenterButton.textContent = controller.recenterState.active ? '回中…' : '回中';
        root.classList.toggle('nrk-gyro-off', !controller.gyroEnabled);
    }

    function resetJoystick() {
        joy.x = 0; joy.y = 0; joy.active = false; joyPointerId = null;
        joyKnob.style.transform = 'translate(0px, 0px)';
        controller.setJoystick(0, 0, false);
    }

    joystickToggle.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        joyHidden = !joyHidden;
        savePref(LS_JOY, joyHidden ? '1' : '0');
        if (joyHidden) resetJoystick();
        refreshButtons();
    });
    modeToggle.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        singleMode = singleMode === 'rotate' ? 'pan' : 'rotate';
        savePref(LS_MODE, singleMode);
        refreshButtons();
    });
    autoToggle.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        controller.setAutoEnabled(!controller.autoEnabled);
        refreshButtons();
    });
    intensityToggle.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        const idx = AUTO_PRESETS.indexOf(controller.preset);
        controller.setPreset(AUTO_PRESETS[(idx + 1) % AUTO_PRESETS.length]);
        refreshButtons();
    });
    recenterButton.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        controller.recenter();
        refreshButtons();
    });

    // Pointer / wheel handlers
    const pointers = new Map();
    let lastSingle = null, lastMid = null, lastDist = 0, wheelTimer = 0;
    const midpointAndDist = () => {
        const pts = Array.from(pointers.values()).slice(0, 2);
        return {
            mid: { x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 },
            dist: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y)
        };
    };
    canvas.addEventListener('pointerdown', (e) => {
        if (e.pointerType === 'mouse' && e.button !== 0 && e.button !== 2) return;
        e.preventDefault(); e.stopImmediatePropagation();
        pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, button: e.button });
        if (pointers.size === 1) {
            lastSingle = { x: e.clientX, y: e.clientY, button: e.button };
            controller.setTouchActive(true);
        } else {
            const g = midpointAndDist(); lastMid = g.mid; lastDist = g.dist; lastSingle = null;
        }
    }, { capture: true, passive: false });
    canvas.addEventListener('pointermove', (e) => {
        const p = pointers.get(e.pointerId); if (!p) return;
        e.preventDefault(); e.stopImmediatePropagation();
        p.x = e.clientX; p.y = e.clientY;
        if (pointers.size === 1 && lastSingle) {
            const dx = p.x - lastSingle.x, dy = p.y - lastSingle.y;
            const panBtn = e.pointerType === 'mouse' && (lastSingle.button === 2 || (e.buttons & 2) === 2);
            if (panBtn || singleMode === 'pan') controller.panByPixels(dx, dy, canvas.clientHeight || window.innerHeight);
            else controller.rotateByPixels(dx, dy);
            lastSingle = { x: p.x, y: p.y, button: p.button };
        } else if (pointers.size >= 2) {
            const g = midpointAndDist();
            if (lastMid && lastDist > 0 && g.dist > 0) {
                controller.panByPixels(g.mid.x - lastMid.x, g.mid.y - lastMid.y, canvas.clientHeight || window.innerHeight);
                controller.zoomByScale(g.dist / lastDist);
            }
            lastMid = g.mid; lastDist = g.dist;
        }
    }, { capture: true, passive: false });
    const onUp = (e) => {
        if (!pointers.has(e.pointerId)) return;
        e.preventDefault(); e.stopImmediatePropagation();
        pointers.delete(e.pointerId);
        if (pointers.size === 1) {
            const p = Array.from(pointers.values())[0];
            lastSingle = { x: p.x, y: p.y, button: p.button };
        } else if (pointers.size === 0) {
            lastSingle = null; lastMid = null; lastDist = 0;
            controller.setTouchActive(false);
        }
    };
    canvas.addEventListener('pointerup', onUp, { capture: true, passive: false });
    canvas.addEventListener('pointercancel', onUp, { capture: true, passive: false });
    canvas.addEventListener('wheel', (e) => {
        e.preventDefault(); e.stopImmediatePropagation();
        controller.setWheelActive(true);
        controller.zoomByScale(Math.exp(-e.deltaY * 0.0015));
        window.clearTimeout(wheelTimer);
        wheelTimer = window.setTimeout(() => controller.setWheelActive(false), WHEEL_RELEASE_MS);
    }, { capture: true, passive: false });

    if (viewer.inputController) viewer.inputController.update = () => {};

    const sampleInfo = { status: 'idle', url: '', pointCount: 0, vertexCount: 0, source: 'fallback', calibrationMs: 0 };
    window.__nrkControls = {
        controller, viewer, cameraManager, canvas,
        getState: () => controller.getState(),
        sampleInfo: () => sampleInfo,
        refreshUI: refreshButtons,
        resetJoystick,
        simulateOrientation(b, g, a) { return controller.sensorOrientation(b, g, a === undefined ? orientationAngle() : a); }
    };

    cameraManager.update = (dt) => {
        const externalFov = Number(cam.fov);
        if (Number.isFinite(externalFov) && Math.abs(externalFov - controller.basePose.fov) > 1e-4) {
            controller.setFov(externalFov);
        }
        controller.update(dt);
        controller.writeToCamera(cam);
    };

    window.addEventListener('resize', () => { syncView(); refreshButtons(); });

    async function loadPlySamples(url, maxPoints) {
        const res = await fetch(url, { cache: 'no-store' });
        if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
        const reader = res.body.getReader();
        let headerBytes = new Uint8Array(0), headerEnd = -1, pre = [];
        const markerBytes = [101, 110, 100, 95, 104, 101, 97, 100, 101, 114];
        while (headerEnd < 0) {
            const { value, done } = await reader.read();
            if (done) throw new Error('PLY header not found');
            pre.push(value);
            let total = 0; for (const c of pre) total += c.length;
            headerBytes = new Uint8Array(total);
            let off = 0; for (const c of pre) { headerBytes.set(c, off); off += c.length; }
            for (let i = 0; i <= headerBytes.length - markerBytes.length - 1; i++) {
                let match = true;
                for (let j = 0; j < markerBytes.length; j++) if (headerBytes[i + j] !== markerBytes[j]) { match = false; break; }
                if (!match) continue;
                let k = i + markerBytes.length;
                while (k < headerBytes.length && headerBytes[k] !== 10) k++;
                if (k < headerBytes.length && headerBytes[k] === 10) { headerEnd = k + 1; break; }
            }
        }
        const headerText = new TextDecoder('ascii').decode(headerBytes.subarray(0, headerEnd));
        const elements = []; let current = null;
        for (const raw of headerText.split(/\r?\n/)) {
            const parts = raw.trim().split(/\s+/);
            if (!parts[0]) continue;
            if (parts[0] === 'element') { current = { name: parts[1], count: parseInt(parts[2], 10), props: [], stride: 0 }; elements.push(current); }
            else if (parts[0] === 'property' && current) {
                const sz = ({ char: 1, int8: 1, uchar: 1, uint8: 1, short: 2, int16: 2, ushort: 2, uint16: 2, int: 4, int32: 4, uint: 4, uint32: 4, float: 4, float32: 4, double: 8, float64: 8 })[parts[1]];
                current.props.push({ name: parts[2], offset: current.stride });
                current.stride += sz;
            }
        }
        const vertex = elements.find((el) => el.name === 'vertex');
        const findP = (n) => vertex.props.find((p) => p.name === n);
        const xp = findP('x'), yp = findP('y'), zp = findP('z'), op = findP('opacity'),
            s0 = findP('scale_0'), s1 = findP('scale_1'), s2 = findP('scale_2');
        let vertexStart = headerEnd;
        for (const el of elements) { if (el === vertex) break; vertexStart += el.count * el.stride; }
        const vCount = vertex.count;
        const desired = Math.min(maxPoints, vCount);
        const sampleIndices = new Int32Array(desired);
        for (let i = 0; i < desired; i++) sampleIndices[i] = Math.floor((i + 0.5) * vCount / desired);

        let buf = headerBytes.length > headerEnd ? headerBytes.slice(headerEnd) : new Uint8Array(0);
        let bufAbs = headerEnd, readerDone = false;
        async function fillTo(absEnd) {
            while (bufAbs + buf.length < absEnd && !readerDone) {
                const { value, done } = await reader.read();
                if (done) { readerDone = true; break; }
                const next = new Uint8Array(buf.length + value.length);
                next.set(buf, 0); next.set(value, buf.length); buf = next;
            }
        }
        function trimBelow(absStart) {
            const drop = Math.min(buf.length, Math.max(0, absStart - bufAbs));
            if (drop > 0) { buf = buf.subarray(drop); bufAbs += drop; }
        }

        const out = new Float32Array(desired * 3);
        const alphas = new Float32Array(desired);
        const ratios = new Float32Array(desired);
        let count = 0;
        const needBytes = vertex.stride;
        for (let i = 0; i < desired; i++) {
            const base = vertexStart + sampleIndices[i] * vertex.stride;
            await fillTo(base + needBytes);
            if (base < bufAbs || bufAbs + buf.length < base + needBytes) continue;
            const view = new DataView(buf.buffer, buf.byteOffset + (base - bufAbs), needBytes);
            const x = view.getFloat32(xp.offset, true), y = view.getFloat32(yp.offset, true), z = view.getFloat32(zp.offset, true);
            if (Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(z)) {
                out[count * 3] = x; out[count * 3 + 1] = y; out[count * 3 + 2] = z;
                alphas[count] = op ? sigmoid(view.getFloat32(op.offset, true)) : 1;
                if (s0 && s1 && s2) {
                    const a0 = Math.exp(Math.max(-25, Math.min(25, view.getFloat32(s0.offset, true))));
                    const a1 = Math.exp(Math.max(-25, Math.min(25, view.getFloat32(s1.offset, true))));
                    const a2 = Math.exp(Math.max(-25, Math.min(25, view.getFloat32(s2.offset, true))));
                    ratios[count] = Math.max(a0, a1, a2) / Math.max(Math.min(a0, a1, a2), 1e-12);
                } else ratios[count] = 1;
                count++;
            }
            trimBelow(base + vertex.stride);
        }
        try { await reader.cancel(); } catch (e) {}

        const mat = (() => {
            try { return viewer?.global?.app?.root?.findByName?.('gsplat')?.getWorldTransform?.()?.data; } catch (e) { return null; }
        })();
        if (mat && mat.length >= 16) {
            for (let i = 0; i < count; i++) {
                const x = out[i * 3], y = out[i * 3 + 1], z = out[i * 3 + 2];
                out[i * 3] = mat[0] * x + mat[4] * y + mat[8] * z + mat[12];
                out[i * 3 + 1] = mat[1] * x + mat[5] * y + mat[9] * z + mat[13];
                out[i * 3 + 2] = mat[2] * x + mat[6] * y + mat[10] * z + mat[14];
            }
        } else {
            for (let i = 0; i < count; i++) { out[i * 3] = -out[i * 3]; out[i * 3 + 1] = -out[i * 3 + 1]; }
        }
        return { points: out.subarray(0, count * 3), alpha: alphas.subarray(0, count), ratio: ratios.subarray(0, count), vertexCount: vCount };
    }

    const rawContent = (window.sse && window.sse.config && window.sse.config.contentUrl) || './scene.ply';
    const plyUrl = new URL(rawContent, location.href).href;
    sampleInfo.url = plyUrl; sampleInfo.status = 'loading';
    loadPlySamples(plyUrl, PLY_SAMPLE_POINTS).then(({ points, alpha, ratio, vertexCount }) => {
        const t0 = performance.now();
        sampleInfo.vertexCount = vertexCount;
        sampleInfo.pointCount = points.length / 3;
        sampleInfo.status = 'ready';
        sampleInfo.source = 'ply';
        controller.setSamples(points, { alpha, ratio });
        sampleInfo.calibrationMs = performance.now() - t0;
    }).catch((err) => {
        sampleInfo.status = 'failed';
        sampleInfo.error = String(err?.message || err);
    });

    refreshButtons();
    showHint(3600);
}
