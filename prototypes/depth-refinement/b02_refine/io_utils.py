import ctypes
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from . import config


def sha256_file(path, chunk=8 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def load_json(path):
    with open(Path(path), "r", encoding="utf-8") as f:
        return json.load(f)


def prepare_run_dir(root, run_id):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    run_dir = root / run_id
    if run_dir.exists() and any(run_dir.iterdir()):
        raise FileExistsError(f"run directory already exists and is not empty: {run_dir}")
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def disk_free_gb(path):
    total, used, free = shutil.disk_usage(str(path))
    return free / (1024 ** 3)


class _ProcessMemoryCounters(ctypes.Structure):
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


def memory_mb():
    """Return (current_working_set_mb, peak_working_set_mb) from the Windows process."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.GetCurrentProcess.argtypes = []
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(_ProcessMemoryCounters)
        handle = k32.GetCurrentProcess()
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return counters.WorkingSetSize / (1024 * 1024), counters.PeakWorkingSetSize / (1024 * 1024)
    except Exception:
        return None, None


def roi_boxes(sample_id, aligned_h, aligned_w):
    out = []
    for spec in config.ROI_SPECS[sample_id]:
        size = spec["size"]
        cx = int(round(spec["center"][0] * aligned_w))
        cy = int(round(spec["center"][1] * aligned_h))
        x0 = cx - size // 2
        y0 = cy - size // 2
        x0 = max(0, min(x0, aligned_w - size))
        y0 = max(0, min(y0, aligned_h - size))
        x1 = min(aligned_w, x0 + size)
        y1 = min(aligned_h, y0 + size)
        out.append({
            "roi_id": spec["roi_id"],
            "focus": spec["focus"],
            "box_xyxy": [x0, y0, x1, y1],
            "width": x1 - x0,
            "height": y1 - y0,
        })
    return out


def load_sample(sample_id, b01_run_dir):
    sample_dir = Path(b01_run_dir) / config.SAMPLE_DIRS[sample_id]
    run = load_json(sample_dir / "run.json")
    raw_path = sample_dir / "depth_raw.npy"
    aligned_path = sample_dir / "depth_aligned.npy"
    if not raw_path.exists() or not aligned_path.exists():
        raise FileNotFoundError(f"missing B-01 depth files in {sample_dir}")
    raw = np.load(raw_path).astype(np.float32)
    aligned = np.load(aligned_path).astype(np.float32)
    if raw.ndim != 2 or aligned.ndim != 2:
        raise ValueError(f"unexpected depth rank: raw={raw.shape}, aligned={aligned.shape}")
    return {
        "sample_id": sample_id,
        "sample_dir": sample_dir,
        "run": run,
        "raw": raw,
        "aligned": aligned,
        "raw_path": raw_path,
        "aligned_path": aligned_path,
        "input_path": config.LIBRARY_DIR / run["sample_file"],
    }


def load_rgb(input_path, width, height):
    with Image.open(input_path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if im.size != (width, height):
            raise ValueError(f"RGB size {im.size} != manifest ({width}, {height}) for {input_path}")
        arr = np.asarray(im, dtype=np.uint8)
    return np.ascontiguousarray(arr)
