"""Core pipeline for B-03A: fixed B-02.6 camera, rendering, cropping, encoding."""
from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "prototypes" / "adaptive-camera", ROOT / "prototypes" / "reprojection-benchmark"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from b026.core import (  # noqa: E402
    apply_mapping,
    compute_anchor,
    load_b02_params,
    metric_row,
    motion_stats,
    orbit_pose_about,
    process_memory_peak_mb,
    reference_layers,
    solve_theta_for_parallax,
    _resize_depth,
)
from b025.algorithms import DEFAULT_PARAMS, render_method  # noqa: E402
from b025.camera import make_geometry  # noqa: E402
from b025.metrics import real_metrics  # noqa: E402

from . import config as C  # noqa: E402


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def even_pair(v: float) -> int:
    """Nearest even integer >= 2."""
    n = int(round(float(v) / 2.0) * 2)
    return max(2, n)


def output_dims(orig_w: int, orig_h: int) -> tuple[int, int, int, int]:
    pre_w = even_pair(orig_w * C.PRE_SHORT / orig_h)
    pre_h = int(C.PRE_SHORT)
    out_w = even_pair(orig_w * C.DEPTH_SHORT / orig_h)
    out_h = int(C.DEPTH_SHORT)
    return pre_w, pre_h, out_w, out_h


def load_b026_params() -> dict:
    return json.loads(C.B026_PARAMS_PATH.read_text(encoding="utf-8"))


def load_library_manifest() -> dict:
    return json.loads(C.LIBRARY_MANIFEST.read_text(encoding="utf-8"))


def manifest_by_file(manifest: dict) -> dict:
    return {str(item["file"]).split("/")[-1]: item for item in manifest["images"]}


def load_prepared_sample(key: str, b02_params: dict, b26_params: dict, work_image: Image.Image | None = None) -> dict:
    if key not in C.SAMPLE_FILES:
        raise KeyError(key)
    sample_file = C.SAMPLE_FILES[key]
    sample_path = C.LIBRARY_DIR / sample_file
    with Image.open(sample_path) as im0:
        im = ImageOps.exif_transpose(im0).convert("RGB")
        orig_w, orig_h = im.size
        pre_w, pre_h, out_w, out_h = output_dims(orig_w, orig_h)
        if work_image is None:
            im_pre = im.resize((pre_w, pre_h), Image.Resampling.LANCZOS)
        else:
            im_pre = work_image
        rgb_pre = np.asarray(im_pre, dtype=np.float32) / 255.0
    sample_dir = C.SAMPLE_DIRS[key]
    depth_path = C.B01_RUN_ROOT / sample_dir / "depth_aligned.npy"
    depth = np.load(depth_path)
    depth_pre = _resize_depth(depth, pre_w, pre_h)
    sample_params = b02_params["samples"][key]
    z, map_meta = apply_mapping(depth_pre, C.DEPTH_MAPPING, sample_params)
    geom = make_geometry(pre_w, pre_h, C.VFOV_DEG)
    anchor = compute_anchor(
        z, C.ANCHOR_STRATEGY, key, geom, sample_params,
        raw_depth=depth_pre, z_lo=1.0, z_hi=10.0,
    )
    refs = reference_layers(z)
    x0 = (pre_w - out_w) // 2
    y0 = (pre_h - out_h) // 2
    crop = {"x0": int(x0), "y0": int(y0), "x1": int(x0 + out_w), "y1": int(y0 + out_h),
            "w": int(out_w), "h": int(out_h)}
    return {
        "key": key,
        "name": C.SAMPLE_NAMES[key],
        "file": sample_file,
        "path": sample_path,
        "orig_w": int(orig_w), "orig_h": int(orig_h),
        "pre_w": int(pre_w), "pre_h": int(pre_h),
        "out_w": int(out_w), "out_h": int(out_h),
        "rgb_pre": rgb_pre,
        "depth_pre": depth_pre,
        "depth_raw_shape": list(depth.shape),
        "depth_pre_shape": list(depth_pre.shape),
        "depth_path": depth_path,
        "z": z,
        "mapping_meta": map_meta,
        "geom": geom,
        "anchor": anchor,
        "refs": refs,
        "crop": crop,
        "b26_params": b26_params,
    }


def make_frame_plan(theta_max_deg: float) -> list[dict]:
    frames = []
    for i in range(C.FRAME_COUNT):
        t = i / (C.FRAME_COUNT - 1)
        s = -math.cos(math.pi * t)
        theta = s * float(theta_max_deg)
        frames.append({"frame_index": i, "time_s": i / C.FPS, "t": t, "s": s, "theta_deg": float(theta)})
    return frames


def crop_result(res: dict, crop: dict) -> dict:
    out = dict(res)
    x0, y0, x1, y1 = crop["x0"], crop["y0"], crop["x1"], crop["y1"]
    for k in ("rgb", "depth", "mask", "conflict"):
        if k in out and out[k] is not None:
            out[k] = out[k][y0:y1, x0:x1]
    return out


def resolve_theta_max(sample: dict, target_fraction: float) -> dict:
    sol = solve_theta_for_parallax(
        sample["z"], sample["geom"], np.asarray(sample["anchor"]["anchor_world"], dtype=np.float64),
        float(target_fraction), sample["refs"], stride=2,
    )
    return sol


def render_at_theta(sample: dict, theta_deg: float) -> dict:
    z = sample["z"]
    geom = sample["geom"]
    anchor = sample["anchor"]
    pose = orbit_pose_about(np.asarray(anchor["anchor_world"], dtype=np.float64), theta_deg)
    t0 = time.perf_counter()
    res = render_method(C.RENDER_METHOD, sample["rgb_pre"], z, geom, pose, DEFAULT_PARAMS)
    render_ms = (time.perf_counter() - t0) * 1000.0
    motion = motion_stats(z, geom, pose, sample["refs"], anchor)
    crop_res = crop_result(res, sample["crop"])
    return {
        "pose": pose,
        "res": crop_res,
        "res_full": res,
        "render_ms": render_ms,
        "motion": motion,
        "metrics_full": metric_row(res),
        "metrics_crop": metric_row(crop_res),
    }


def render_center_reference(sample: dict) -> dict:
    out = render_at_theta(sample, 0.0)
    crop = sample["crop"]
    ref = sample["rgb_pre"][crop["y0"]:crop["y1"], crop["x0"]:crop["x1"]]
    rendered = out["res"]["rgb"]
    mask = out["res"]["mask"]
    if mask.any():
        diff = (rendered[mask] - ref[mask]).astype(np.float64)
        mae = float(np.abs(diff).mean())
        mse = float((diff ** 2).mean())
        psnr = float(10.0 * math.log10(1.0 / max(mse, 1e-12)))
    else:
        mae, psnr = float("inf"), float("-inf")
    out.update({
        "reference_rgb": ref,
        "center_mae_rgb": mae,
        "center_psnr_db": psnr,
        "center_coverage": float(mask.mean()),
    })
    return out


def to_u8(rgb: np.ndarray) -> np.ndarray:
    return np.clip(np.asarray(rgb, dtype=np.float32) * 255.0 + 0.5, 0, 255).astype(np.uint8)


def save_rgb_png(rgb: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(to_u8(rgb)).save(path)


def build_ffmpeg_cmd(ffmpeg: Path, out_path: Path, width: int, height: int) -> list[str]:
    vf = (
        "scale=in_range=full:out_range=limited:out_color_matrix=bt709:"
        "flags=bicubic+accurate_rnd+full_chroma_int,format=yuv420p,"
        "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
    )
    return [
        str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
        "-r", str(C.FPS), "-i", "pipe:0",
        "-vf", vf,
        "-c:v", "libx264", "-preset", C.PRESET, "-crf", str(C.CRF),
        "-pix_fmt", "yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        "-r", str(C.FPS), "-an", "-movflags", "+faststart",
        str(out_path),
    ]


def ffmpeg_version(ffmpeg: Path) -> str:
    p = subprocess.run([str(ffmpeg), "-hide_banner", "-version"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return (p.stdout or "").splitlines()[0] if p.stdout else ""


def probe_video(ffmpeg: Path, path: Path) -> dict:
    p = subprocess.run([str(ffmpeg), "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    raw = p.stderr or ""
    info = {
        "raw": raw,
        "duration_s": None, "width": None, "height": None, "fps": None,
        "codec": None, "pix_fmt": None, "color_range": None, "color_primaries": None,
        "color_transfer": None, "color_space": None, "audio_tracks": 0,
    }
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", raw)
    if m:
        info["duration_s"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    info["audio_tracks"] = len(re.findall(r"^\s*Stream .*Audio:", raw, flags=re.M))
    vline = next((ln for ln in raw.splitlines() if "Video:" in ln), "")
    if vline:
        m = re.search(r"Video:\s*([^\s,]+)", vline)
        if m:
            info["codec"] = m.group(1)
        m = re.search(r"(\d{2,5})x(\d{2,5})", vline)
        if m:
            info["width"] = int(m.group(1)); info["height"] = int(m.group(2))
        m = re.search(r"(\d+(?:\.\d+)?)\s*fps", vline)
        if m:
            info["fps"] = float(m.group(1))
        m = re.search(r"(yuvj?\w+)(?:\(([^)]+)\))?", vline)
        if m:
            info["pix_fmt"] = m.group(1)
            if m.group(2):
                parts = [x.strip() for x in m.group(2).split(",")]
                ignored = {"tv", "pc", "progressive", "top first", "bottom first", "left", "right"}
                for part in parts:
                    if part in ("tv", "pc"):
                        info["color_range"] = part
                    elif part in ignored:
                        continue
                    elif "/" in part:
                        cs = part.split("/")
                        info["color_space"] = cs[0]
                        info["color_primaries"] = cs[1] if len(cs) > 1 else None
                        info["color_transfer"] = cs[2] if len(cs) > 2 else None
                    elif part:
                        info["color_space"] = info["color_primaries"] = info["color_transfer"] = part
    return info


def iter_raw_frames(ffmpeg: Path, path: Path, width: int, height: int):
    frame_bytes = width * height * 3
    p = subprocess.Popen(
        [str(ffmpeg), "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        while True:
            buf = p.stdout.read(frame_bytes)
            if not buf:
                break
            if len(buf) != frame_bytes:
                raise RuntimeError(f"truncated raw frame in {path}")
            yield np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 3)
    finally:
        p.stdout.close()
        err = p.stderr.read().decode("utf-8", errors="replace")
        p.stderr.close()
        rc = p.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg decode failed for {path}: rc={rc} {err[:300]}")


def decode_frame_at(ffmpeg: Path, path: Path, width: int, height: int, index: int) -> np.ndarray:
    p = subprocess.run(
        [str(ffmpeg), "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{index})",
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
    )
    need = width * height * 3
    if p.returncode != 0 or len(p.stdout) < need:
        raise RuntimeError(f"failed to decode frame {index}: {p.stderr.decode('utf-8', 'replace')[:200]}")
    return np.frombuffer(p.stdout[:need], dtype=np.uint8).reshape(height, width, 3)


def video_id(key: str, variant: str) -> str:
    return f"{key}_{variant}_{C.VARIANTS[variant]['code']}"


def ensure_fresh_output(out_root: Path) -> None:
    markers = [out_root / "videos", out_root / "B03A_VIDEO_BENCHMARK.csv", out_root / "B03A_FRAME_METRICS.csv"]
    if any(p.exists() for p in markers):
        raise FileExistsError(f"B-03A output already exists (not overwriting history): {out_root}")


def historical_checksums() -> dict:
    paths = [
        ROOT / "research" / "spatial" / "freeze-motion" / "B026_ADAPTIVE_CAMERA_REPORT.md",
        ROOT / "research" / "spatial" / "freeze-motion" / "B026_PARAMETERS.json",
        ROOT / "research" / "spatial" / "freeze-motion" / "B025_DEPTH_REFINEMENT_REPORT.md",
        ROOT / "research" / "spatial" / "freeze-motion" / "B026_TEST_RESULTS.json",
        ROOT / "prototypes" / "adaptive-camera" / "b026" / "core.py",
    ]
    out = {}
    for p in paths:
        if p.exists():
            out[str(p.relative_to(ROOT))] = sha256_file(p)
    return out


def process_memory_peak_mb() -> float:
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.K32GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            ctypes.c_ulong,
        ]
        kernel32.K32GetProcessMemoryInfo.restype = ctypes.c_int
        handle = kernel32.GetCurrentProcess()
        if not kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
            return float("nan")
        return float(pmc.PeakWorkingSetSize) / (1024.0 * 1024.0)
    except Exception:
        return float("nan")
