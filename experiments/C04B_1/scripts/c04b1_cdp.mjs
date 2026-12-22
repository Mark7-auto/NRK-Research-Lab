// Lightweight Node v26 Chrome DevTools Protocol (CDP) helper for C-04B.1.
// Keeps Chrome profile cache strictly inside experiments/C04B_1/tmp_cache/ and cleans up on close.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const CHROME_PATH = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const here = path.dirname(fileURLToPath(import.meta.url));
const cacheBase = path.resolve(here, '..', 'tmp_cache');

export async function launchCdpChrome(width = 360, height = 792) {
    fs.mkdirSync(cacheBase, { recursive: true });
    const userDataDir = fs.mkdtempSync(path.join(cacheBase, 'chrome-'));
    const proc = spawn(CHROME_PATH, [
        '--headless=new',
        '--remote-debugging-port=0',
        `--user-data-dir=${userDataDir}`,
        `--window-size=${width},${height}`,
        '--use-gl=angle',
        '--use-angle=d3d11',
        '--enable-webgl',
        '--ignore-gpu-blocklist',
        '--no-first-run',
        '--no-default-browser-check',
        '--disable-background-timer-throttling',
        '--disable-renderer-backgrounding',
        'about:blank',
    ], { stdio: ['ignore', 'pipe', 'pipe'] });

    const devUrl = await new Promise((resolve, reject) => {
        let buf = '';
        const timer = setTimeout(() => reject(new Error('Chrome DevTools timeout: ' + buf)), 15000);
        const onData = (chunk) => {
            buf += chunk.toString();
            const m = buf.match(/DevTools listening on (ws:\/\/[^\s]+)/);
            if (m) {
                clearTimeout(timer);
                proc.stderr.off('data', onData);
                resolve(m[1]);
            }
        };
        proc.stderr.on('data', onData);
        proc.once('exit', (code) => {
            clearTimeout(timer);
            reject(new Error(`Chrome exited ${code}: ${buf}`));
        });
    });

    const httpBase = devUrl.replace(/^ws:/, 'http:').replace(/\/devtools\/browser\/.*$/, '');
    const targets = await (await fetch(`${httpBase}/json/list`)).json();
    const pageTarget = targets.find((t) => t.type === 'page') || targets[0];
    if (!pageTarget) throw new Error('No page target found');

    const ws = new WebSocket(pageTarget.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
        ws.addEventListener('open', resolve, { once: true });
        ws.addEventListener('error', reject, { once: true });
    });

    let msgId = 1;
    const pending = new Map();
    const listeners = new Map();
    ws.addEventListener('message', (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.id && pending.has(msg.id)) {
            const { resolve, reject } = pending.get(msg.id);
            pending.delete(msg.id);
            if (msg.error) reject(new Error(JSON.stringify(msg.error)));
            else resolve(msg.result);
        } else if (msg.method && listeners.has(msg.method)) {
            for (const fn of listeners.get(msg.method)) fn(msg.params);
        }
    });

    function call(method, params = {}) {
        const id = msgId++;
        return new Promise((resolve, reject) => {
            pending.set(id, { resolve, reject });
            ws.send(JSON.stringify({ id, method, params }));
        });
    }

    function on(method, fn) {
        if (!listeners.has(method)) listeners.set(method, new Set());
        listeners.get(method).add(fn);
        return () => listeners.get(method)?.delete(fn);
    }

    await call('Page.enable');
    await call('Runtime.enable');
    await call('Emulation.setDeviceMetricsOverride', {
        width,
        height,
        deviceScaleFactor: 1,
        mobile: width < 600,
    });

    async function evaluate(expression) {
        const res = await call('Runtime.evaluate', {
            expression,
            awaitPromise: true,
            returnByValue: true,
        });
        if (res.exceptionDetails) {
            throw new Error(`JS error: ${JSON.stringify(res.exceptionDetails)}`);
        }
        return res.result ? res.result.value : undefined;
    }

    async function navigate(url) {
        const loaded = new Promise((resolve) => {
            const off = on('Page.loadEventFired', () => { off(); resolve(); });
        });
        await call('Page.navigate', { url });
        await loaded;
    }

    async function setViewport(w, h, mobile = w < 600) {
        await call('Emulation.setDeviceMetricsOverride', {
            width: w,
            height: h,
            deviceScaleFactor: 1,
            mobile,
        });
    }

    async function close() {
        try { ws.close(); } catch {}
        try { proc.kill(); } catch {}
        await new Promise((r) => setTimeout(r, 200));
        try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch {}
    }

    return { call, on, evaluate, navigate, setViewport, close };
}
