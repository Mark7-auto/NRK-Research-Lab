const DEG = Math.PI / 180;
const ROT_DEG_PER_PX = 0.16;
const MAX_PITCH = 85;
const MIN_DIST = 0.05;
const MAX_DIST = 5000;
const LS_JOY = 'nrk_joystick_hidden';
const LS_MODE = 'nrk_single_mode';

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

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
    } catch (e) {
        // ignore storage failures
    }
}

export function initControls(viewer) {
    let attempts = 0;
    const start = () => {
        const cameraManager = viewer && viewer.cameraManager;
        const canvas = viewer?.global?.app?.graphicsDevice?.canvas || document.querySelector('canvas');
        if (!cameraManager || !canvas) {
            if (++attempts > 600) {
                console.warn('[nrk] viewer camera or canvas not found');
                return;
            }
            setTimeout(start, 100);
            return;
        }
        setupControls(viewer, cameraManager, canvas);
    };
    start();
}

function setupControls(viewer, cameraManager, canvas) {
    const cam = cameraManager.camera;

    const root = document.createElement('div');
    root.id = 'nrk-controls';
    root.innerHTML = [
        '<div id="nrk-dock">',
        '  <div id="nrk-tools">',
        '    <button id="nrk-joystick-toggle" type="button"></button>',
        '    <button id="nrk-mode-toggle" type="button"></button>',
        '  </div>',
        '  <div id="nrk-joystick-base" aria-label="移动摇杆"><div id="nrk-knob"></div></div>',
        '</div>',
        '<div id="nrk-hint"></div>'
    ].join('\n');
    document.body.appendChild(root);

    const tools = document.getElementById('nrk-tools');
    const joystickToggle = document.getElementById('nrk-joystick-toggle');
    const modeToggle = document.getElementById('nrk-mode-toggle');
    const joyBase = document.getElementById('nrk-joystick-base');
    const joyKnob = document.getElementById('nrk-knob');
    const hint = document.getElementById('nrk-hint');

    let singleMode = loadPref(LS_MODE, 'rotate');
    let joyHidden = loadPref(LS_JOY, '0') === '1';
    if (singleMode !== 'rotate' && singleMode !== 'pan') singleMode = 'rotate';

    const joy = { x: 0, y: 0, active: false };
    let joyPointerId = null;
    let joyCenter = { x: 0, y: 0 };
    let joyMax = 34;

    function hintText() {
        if (singleMode === 'pan') {
            return '单指拖动：平移 · 双指捏合：缩放 · 双指拖动：平移 · 摇杆：前后左右移动';
        }
        return '单指拖动：旋转 · 双指捏合：缩放 · 双指拖动：平移 · 摇杆：前后左右移动';
    }

    let hintTimer = 0;
    function showHint(ms) {
        hint.textContent = hintText();
        hint.classList.add('show');
        window.clearTimeout(hintTimer);
        hintTimer = window.setTimeout(() => hint.classList.remove('show'), ms || 4200);
    }

    function refreshButtons() {
        root.classList.toggle('nrk-joy-hidden', joyHidden);
        joystickToggle.textContent = joyHidden ? '显示摇杆' : '隐藏摇杆';
        modeToggle.textContent = singleMode === 'rotate' ? '单指: 旋转' : '单指: 平移';
        hint.textContent = hintText();
    }

    function resetJoystick() {
        joy.x = 0;
        joy.y = 0;
        joy.active = false;
        joyPointerId = null;
        joyKnob.style.transform = 'translate(0px, 0px)';
    }

    joystickToggle.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        joyHidden = !joyHidden;
        savePref(LS_JOY, joyHidden ? '1' : '0');
        if (joyHidden) resetJoystick();
        refreshButtons();
        showHint();
    });

    modeToggle.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        singleMode = singleMode === 'rotate' ? 'pan' : 'rotate';
        savePref(LS_MODE, singleMode);
        refreshButtons();
        showHint();
    });

    refreshButtons();

    function updateJoyCenter() {
        const r = joyBase.getBoundingClientRect();
        joyCenter = { x: r.left + r.width / 2, y: r.top + r.height / 2 };
        joyMax = Math.max(18, (r.width - joyKnob.offsetWidth) / 2 - 2);
    }

    function joyMove(e) {
        let dx = e.clientX - joyCenter.x;
        let dy = e.clientY - joyCenter.y;
        const d = Math.hypot(dx, dy);
        if (d > joyMax) {
            dx *= joyMax / d;
            dy *= joyMax / d;
        }
        joy.x = clamp(dx / joyMax, -1, 1);
        joy.y = clamp(dy / joyMax, -1, 1);
        joyKnob.style.transform = `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px)`;
    }

    joyBase.addEventListener('pointerdown', (e) => {
        if (joyPointerId !== null) return;
        e.preventDefault();
        e.stopPropagation();
        joyPointerId = e.pointerId;
        try { joyBase.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        joy.active = true;
        updateJoyCenter();
        joyMove(e);
    }, { passive: false });

    joyBase.addEventListener('pointermove', (e) => {
        if (e.pointerId !== joyPointerId) return;
        e.preventDefault();
        e.stopPropagation();
        joyMove(e);
    }, { passive: false });

    function joyEnd(e) {
        if (e.pointerId !== joyPointerId) return;
        e.preventDefault();
        e.stopPropagation();
        resetJoystick();
    }
    joyBase.addEventListener('pointerup', joyEnd, { passive: false });
    joyBase.addEventListener('pointercancel', joyEnd, { passive: false });
    joyBase.addEventListener('lostpointercapture', (e) => {
        if (e.pointerId === joyPointerId) resetJoystick();
    });

    function forwardVec() {
        const cp = Math.cos(cam.angles.x * DEG);
        const sy = Math.sin(cam.angles.y * DEG);
        const cy = Math.cos(cam.angles.y * DEG);
        return [-sy * cp, Math.sin(cam.angles.x * DEG), -cy * cp];
    }

    function rightVec() {
        const sy = Math.sin(cam.angles.y * DEG);
        const cy = Math.cos(cam.angles.y * DEG);
        return [cy, 0, -sy];
    }

    function upVec(f, r) {
        return [
            r[1] * f[2] - r[2] * f[1],
            r[2] * f[0] - r[0] * f[2],
            r[0] * f[1] - r[1] * f[0]
        ];
    }

    function rotateByPixels(dx, dy) {
        cam.angles.y -= dx * ROT_DEG_PER_PX;
        cam.angles.x = clamp(cam.angles.x - dy * ROT_DEG_PER_PX, -MAX_PITCH, MAX_PITCH);
        cam.angles.z = 0;
    }

    function panByPixels(dx, dy) {
        const h = Math.max(1, canvas.clientHeight || window.innerHeight);
        const fov = cam.fov > 0 ? cam.fov : 50;
        const upp = 2 * Math.max(MIN_DIST, cam.distance) * Math.tan(fov * DEG / 2) / h;
        const f = forwardVec();
        const r = rightVec();
        const u = upVec(f, r);
        cam.position.x += (-r[0] * dx + u[0] * dy) * upp;
        cam.position.y += (-r[1] * dx + u[1] * dy) * upp;
        cam.position.z += (-r[2] * dx + u[2] * dy) * upp;
    }

    function zoomByScale(scale) {
        if (!Number.isFinite(scale) || scale <= 0) return;
        const f = forwardVec();
        const oldDist = Math.max(MIN_DIST, cam.distance);
        const newDist = clamp(oldDist / scale, MIN_DIST, MAX_DIST);
        const fx = cam.position.x + f[0] * oldDist;
        const fy = cam.position.y + f[1] * oldDist;
        const fz = cam.position.z + f[2] * oldDist;
        cam.position.x = fx - f[0] * newDist;
        cam.position.y = fy - f[1] * newDist;
        cam.position.z = fz - f[2] * newDist;
        cam.distance = newDist;
    }

    const pointers = new Map();
    let lastSingle = null;
    let lastMid = null;
    let lastDist = 0;

    function midpointAndDist() {
        const pts = Array.from(pointers.values()).slice(0, 2);
        const mid = { x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 };
        const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
        return { mid, dist };
    }

    function onDown(e) {
        if (e.pointerType === 'mouse' && e.button !== 0 && e.button !== 2) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, button: e.button });
        if (pointers.size === 1) {
            lastSingle = { x: e.clientX, y: e.clientY, button: e.button };
            lastMid = null;
            lastDist = 0;
        } else {
            const g = midpointAndDist();
            lastMid = g.mid;
            lastDist = g.dist;
            lastSingle = null;
        }
    }

    function onMove(e) {
        const p = pointers.get(e.pointerId);
        if (!p) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        p.x = e.clientX;
        p.y = e.clientY;
        if (pointers.size === 1) {
            if (lastSingle) {
                const dx = p.x - lastSingle.x;
                const dy = p.y - lastSingle.y;
                const panButton = e.pointerType === 'mouse' && (lastSingle.button === 2 || (e.buttons & 2) === 2);
                if (panButton || singleMode === 'pan') panByPixels(dx, dy);
                else rotateByPixels(dx, dy);
            }
            lastSingle = { x: p.x, y: p.y, button: p.button };
        } else if (pointers.size >= 2) {
            const g = midpointAndDist();
            if (lastMid && lastDist > 0 && g.dist > 0) {
                panByPixels(g.mid.x - lastMid.x, g.mid.y - lastMid.y);
                zoomByScale(g.dist / lastDist);
            }
            lastMid = g.mid;
            lastDist = g.dist;
        }
    }

    function onUp(e) {
        if (!pointers.has(e.pointerId)) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        try { canvas.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        pointers.delete(e.pointerId);
        if (pointers.size === 1) {
            const p = Array.from(pointers.values())[0];
            lastSingle = { x: p.x, y: p.y, button: p.button };
            lastMid = null;
            lastDist = 0;
        } else if (pointers.size >= 2) {
            const g = midpointAndDist();
            lastMid = g.mid;
            lastDist = g.dist;
            lastSingle = null;
        } else {
            lastSingle = null;
            lastMid = null;
            lastDist = 0;
        }
    }

    function onWheel(e) {
        e.preventDefault();
        e.stopImmediatePropagation();
        zoomByScale(Math.exp(-e.deltaY * 0.0015));
    }

    const pointerOpts = { capture: true, passive: false };
    canvas.addEventListener('pointerdown', onDown, pointerOpts);
    canvas.addEventListener('pointermove', onMove, pointerOpts);
    canvas.addEventListener('pointerup', onUp, pointerOpts);
    canvas.addEventListener('pointercancel', onUp, pointerOpts);
    canvas.addEventListener('wheel', onWheel, pointerOpts);
    canvas.addEventListener('contextmenu', (e) => e.preventDefault());

    if (viewer.inputController) {
        viewer.inputController.update = () => {};
    }

    cameraManager.update = (dt) => {
        if (!joy.active) return;
        const step = Math.max(0, Math.min(Number(dt) || 0, 0.1));
        if (step <= 0) return;
        const f = forwardVec();
        const r = rightVec();
        const speed = clamp(Math.abs(cam.distance) * 0.55, 0.4, 18) * step;
        const fwd = -joy.y;
        const strafe = joy.x;
        cam.position.x += (f[0] * fwd + r[0] * strafe) * speed;
        cam.position.y += (f[1] * fwd) * speed;
        cam.position.z += (f[2] * fwd + r[2] * strafe) * speed;
    };

    // Update the built-in help panel to match the custom controls.
    const touchInfo = document.getElementById('touchInfoPanel');
    if (touchInfo) {
        touchInfo.innerHTML = [
            '<div class="control-spacer"></div>',
            '<h1>预览操作</h1>',
            '<div class="control-item"><span class="control-action">单指拖动（旋转模式）</span><span class="control-key">旋转视角</span></div>',
            '<div class="control-item"><span class="control-action">单指拖动（平移模式）</span><span class="control-key">平移视角</span></div>',
            '<div class="control-item"><span class="control-action">双指捏合</span><span class="control-key">缩放</span></div>',
            '<div class="control-item"><span class="control-action">双指拖动</span><span class="control-key">平移</span></div>',
            '<div class="control-item"><span class="control-action">左下角摇杆</span><span class="control-key">前后左右移动</span></div>',
            '<div class="control-item"><span class="control-action">摇杆显示</span><span class="control-key">左下角按钮切换</span></div>',
            '<div class="control-item"><span class="control-action">单指模式</span><span class="control-key">左下角按钮切换旋转/平移</span></div>'
        ].join('');
    }
    const desktopInfo = document.getElementById('desktopInfoPanel');
    if (desktopInfo) {
        desktopInfo.innerHTML = [
            '<div class="control-spacer"></div>',
            '<h1>预览操作</h1>',
            '<div class="control-item"><span class="control-action">左键拖动</span><span class="control-key">旋转视角</span></div>',
            '<div class="control-item"><span class="control-action">右键拖动</span><span class="control-key">平移视角</span></div>',
            '<div class="control-item"><span class="control-action">滚轮</span><span class="control-key">缩放</span></div>',
            '<div class="control-item"><span class="control-action">左下角摇杆</span><span class="control-key">W/A/S/D 移动</span></div>'
        ].join('');
    }

    showHint(5200);
}
