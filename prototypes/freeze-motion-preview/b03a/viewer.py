"""Build the self-contained offline B-03A HTML viewer."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from . import config as C
from .core import crop_result, load_prepared_sample, load_b026_params, load_b02_params, to_u8


def build_viewer_manifest(samples: dict, out_root: Path) -> dict:
    items = []
    for key in C.ALL_SAMPLES:
        variants = []
        for vid_name, info in C.VARIANTS.items():
            if key not in info["samples"]:
                continue
            item_id = f"{key}_{vid_name}_{info['code']}"
            variants.append({
                "id": vid_name,
                "label": info["label"],
                "video": f"videos/{item_id}.mp4",
                "contact": f"contact_sheets/{item_id}_contact_sheet.png",
            })
        items.append({
            "key": key,
            "name": C.SAMPLE_NAMES[key],
            "file": C.SAMPLE_FILES[key],
            "reference": f"reference_images/{key}.jpg",
            "variants": variants,
        })
    manifest = {
        "title": "B-03A Freeze Motion Preview",
        "fps": C.FPS,
        "frames": C.FRAME_COUNT,
        "duration_s": C.DURATION_S,
        "crop_factor": C.CROP_FACTOR,
        "samples": items,
    }
    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / "viewer_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def write_reference_images(samples: dict, out_root: Path) -> None:
    ref_dir = out_root / "reference_images"
    ref_dir.mkdir(parents=True, exist_ok=True)
    for key, sample in samples.items():
        out = crop_result({"rgb": sample["rgb_pre"]}, sample["crop"])["rgb"]
        Image.fromarray(to_u8(out)).save(ref_dir / f"{key}.jpg", quality=92)


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>B-03A Freeze Motion Preview</title>
<style>
:root { color-scheme: dark; --bg:#0f1117; --panel:#171a22; --line:#2a2f3a; --text:#e8eaf0; --muted:#98a0b3; --accent:#f5a623; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font-family: "Segoe UI", "Microsoft YaHei", sans-serif; }
header { padding: 14px 20px 8px; border-bottom: 1px solid var(--line); }
header h1 { margin: 0; font-size: 18px; font-weight: 600; }
header p { margin: 4px 0 0; color: var(--muted); font-size: 12px; }
main { display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 16px; padding: 14px 20px 28px; }
.side { display: flex; flex-direction: column; gap: 12px; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 10px; }
.card h2 { margin: 0 0 8px; font-size: 13px; font-weight: 600; color: var(--muted); }
.row { display: flex; flex-wrap: wrap; gap: 6px; }
.btn { background: #222735; border: 1px solid var(--line); color: var(--text); border-radius: 6px; padding: 6px 10px; cursor: pointer; font-size: 12px; }
.btn:hover { border-color: #4b556b; }
.btn.active { background: var(--accent); color: #19140a; border-color: var(--accent); font-weight: 600; }
.btn:disabled { opacity: .35; cursor: default; }
#refWrap img { width: 100%; border-radius: 6px; display: block; }
#refCaption { font-size: 11px; color: var(--muted); margin-top: 6px; }
.timeline { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
.timeline input[type=range] { flex: 1; min-width: 160px; accent-color: var(--accent); }
#frameLabel { font-variant-numeric: tabular-nums; font-size: 12px; color: var(--muted); min-width: 120px; }
.videoGrid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.videoCard { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
.videoCard video { width: 100%; display: block; background: #000; }
.videoMeta { font-size: 12px; padding: 6px 8px; color: var(--muted); }
.legend { font-size: 11px; color: var(--muted); margin-top: 8px; line-height: 1.5; }
@media (max-width: 820px) { main { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header>
  <h1>B-03A Freeze Motion Preview（本地离线对照）</h1>
  <p>固定 B-02.6 基线：A1 / D3_LOG / P1 Bilinear Splatting · 30 FPS · 90 帧 · 3 秒 · 1.05× 固定居中裁切 · 无音轨</p>
</header>
<main>
  <section class="side">
    <div class="card">
      <h2>样本</h2>
      <div id="sampleButtons" class="row"></div>
    </div>
    <div class="card">
      <h2>目标视差档位</h2>
      <div id="variantButtons" class="row"></div>
      <div class="legend">核心样本 10 / 19 / 06：M1=0.5%，M2=1.0%，M3=1.5%，M4=2.0%。<br>补充样本 02 / 09 / 20：仅 M2=1.0%。<br>目标值按全幅 720p 工作画布定义；观看画面经 1.05× 居中裁切后相对视差≈目标×1.05。</div>
    </div>
    <div class="card">
      <h2>原图对照（裁切后中心参考）</h2>
      <div id="refWrap"><img id="refImg" alt="reference"></div>
      <div id="refCaption"></div>
    </div>
    <div class="card">
      <h2>播放控制</h2>
      <div class="row">
        <button id="playBtn" class="btn">播放</button>
        <button id="prevBtn" class="btn">上一帧</button>
        <button id="nextBtn" class="btn">下一帧</button>
        <button id="pingBtn" class="btn">往返播放</button>
      </div>
      <div class="legend">逐帧定位 0–89 帧；播放时全部可见视频同步到同一帧。若浏览器对本地 file:// 视频有限制，可用本地静态服务打开本页面。</div>
    </div>
  </section>
  <section>
    <div class="card">
      <div class="timeline">
        <input id="frameSlider" type="range" min="0" max="89" step="1" value="45">
        <span id="frameLabel">frame 45 / 89 · 1.500 s</span>
      </div>
      <div id="videoGrid" class="videoGrid"></div>
      <div class="legend">说明：空洞沿用 B-02.5/B-02.6 的 P1 足迹与 Z-buffer 规则，不在观看视频中补全；诊断图另存于 diagnostics/。</div>
    </div>
  </section>
</main>
<script>
const MANIFEST = __MANIFEST__;
const FPS = MANIFEST.fps;
const FRAMES = MANIFEST.frames;
const state = { sampleKey: MANIFEST.samples[0].key, variants: new Set(["M2"]), frame: 45, playing: false, pingpong: false, direction: 1, videos: [], lastTick: 0, acc: 0 };

const sampleButtons = document.getElementById("sampleButtons");
const variantButtons = document.getElementById("variantButtons");
const refImg = document.getElementById("refImg");
const refCaption = document.getElementById("refCaption");
const grid = document.getElementById("videoGrid");
const slider = document.getElementById("frameSlider");
const frameLabel = document.getElementById("frameLabel");
const playBtn = document.getElementById("playBtn");
const pingBtn = document.getElementById("pingBtn");

function currentSample() { return MANIFEST.samples.find(s => s.key === state.sampleKey); }
function visibleVariants() {
  const s = currentSample();
  const sel = s.variants.filter(v => state.variants.has(v.id));
  if (sel.length) return sel;
  const fallback = s.variants.find(v => v.id === "M2") || s.variants[0];
  state.variants.add(fallback.id);
  return [fallback];
}

function buildButtons() {
  sampleButtons.innerHTML = "";
  for (const s of MANIFEST.samples) {
    const b = document.createElement("button");
    b.className = "btn" + (s.key === state.sampleKey ? " active" : "");
    b.textContent = s.key + " · " + s.name;
    b.onclick = () => { state.sampleKey = s.key; stopPlayback(); buildAll(); };
    sampleButtons.appendChild(b);
  }
  const s = currentSample();
  variantButtons.innerHTML = "";
  for (const v of s.variants) {
    const b = document.createElement("button");
    b.className = "btn" + (state.variants.has(v.id) ? " active" : "");
    b.textContent = v.id + " · " + v.label;
    b.onclick = () => {
      if (state.variants.has(v.id)) {
        if (state.variants.size > 1) state.variants.delete(v.id);
      } else state.variants.add(v.id);
      buildButtons(); buildVideos();
    };
    variantButtons.appendChild(b);
  }
}

function buildRef() {
  const s = currentSample();
  refImg.src = s.reference;
  refCaption.textContent = s.file + " · 固定 1.05× 居中裁切（720 短边）· 精确中心参考帧（0° 位姿）";
}

function buildVideos() {
  grid.innerHTML = "";
  state.videos = [];
  const s = currentSample();
  for (const v of visibleVariants()) {
    const card = document.createElement("div");
    card.className = "videoCard";
    const vid = document.createElement("video");
    vid.muted = true; vid.playsInline = true; vid.preload = "auto"; vid.loop = false;
    vid.setAttribute("muted", ""); vid.setAttribute("playsinline", "");
    vid.src = v.video;
    vid.addEventListener("loadedmetadata", () => seekAll(state.frame));
    const meta = document.createElement("div");
    meta.className = "videoMeta";
    meta.textContent = s.key + " · " + v.id + " · " + v.label + " · " + v.video;
    card.appendChild(vid); card.appendChild(meta); grid.appendChild(card);
    state.videos.push(vid);
  }
  seekAll(state.frame);
}

function seekAll(frame) {
  const t = Math.min(FRAMES - 1, Math.max(0, frame)) / FPS;
  for (const v of state.videos) {
    try { v.currentTime = t; } catch (e) {}
  }
}

function updateLabel() {
  slider.value = String(state.frame);
  frameLabel.textContent = "frame " + String(state.frame).padStart(2, "0") + " / " + (FRAMES - 1) + " · " + (state.frame / FPS).toFixed(3) + " s";
}

function setFrame(f, fromPlayback = false) {
  state.frame = Math.max(0, Math.min(FRAMES - 1, Math.round(f)));
  updateLabel();
  if (!fromPlayback) seekAll(state.frame);
}

function stopPlayback() {
  state.playing = false;
  playBtn.textContent = "播放";
  playBtn.classList.remove("active");
}

function tick(ts) {
  if (!state.playing) return;
  if (!state.lastTick) state.lastTick = ts;
  const dt = Math.min(0.1, (ts - state.lastTick) / 1000);
  state.lastTick = ts;
  state.acc += dt;
  const step = 1 / FPS;
  while (state.acc >= step) {
    state.acc -= step;
    let next = state.frame + state.direction;
    if (next >= FRAMES - 1) {
      next = FRAMES - 1;
      if (state.pingpong) state.direction = -1; else { setFrame(next, true); seekAll(next); stopPlayback(); return; }
    } else if (next <= 0) {
      next = 0;
      if (state.pingpong) state.direction = 1; else { setFrame(next, true); seekAll(next); stopPlayback(); return; }
    }
    setFrame(next, true);
  }
  seekAll(state.frame);
  requestAnimationFrame(tick);
}

playBtn.onclick = () => {
  if (state.playing) { stopPlayback(); return; }
  state.playing = true; state.lastTick = 0; state.acc = 0;
  playBtn.textContent = "暂停"; playBtn.classList.add("active");
  if (state.frame >= FRAMES - 1) { state.frame = 0; state.direction = 1; }
  seekAll(state.frame);
  requestAnimationFrame(tick);
};
pingBtn.onclick = () => {
  state.pingpong = !state.pingpong;
  pingBtn.classList.toggle("active", state.pingpong);
  pingBtn.textContent = state.pingpong ? "往返播放：开" : "往返播放";
};
document.getElementById("prevBtn").onclick = () => { stopPlayback(); setFrame(state.frame - 1); };
document.getElementById("nextBtn").onclick = () => { stopPlayback(); setFrame(state.frame + 1); };
slider.oninput = () => { stopPlayback(); setFrame(parseInt(slider.value, 10)); };

function buildAll() { buildButtons(); buildRef(); buildVideos(); updateLabel(); }
buildAll();
</script>
</body>
</html>
"""


def write_viewer(samples: dict, out_root: Path) -> Path:
    write_reference_images(samples, out_root)
    manifest = build_viewer_manifest(samples, out_root)
    html = HTML_TEMPLATE.replace("__MANIFEST__", json.dumps(manifest, ensure_ascii=False))
    out_path = out_root / "viewer.html"
    out_path.write_text(html, encoding="utf-8")
    return out_path
