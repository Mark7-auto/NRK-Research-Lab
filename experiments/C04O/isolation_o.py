"""Strict TRAIN/HOLD/GAP isolation guard for NRK Spatial C-04O.

Only writes inside experiments/C04O/. Read-only references to C04I, C04J, C04N, AG02E config.
Zero clamping: out-of-range indices are dropped BEFORE reading.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable, List, Set

SPLITS = {
    "4": {"name": "黑衣人像", "center": 45, "train": (9, 80), "hold": ((0, 6), (83, 89)), "gap": ((7, 8), (81, 82)), "total": 90},
    "14": {"name": "耳机", "center": 38, "train": (9, 67), "hold": ((0, 6), (70, 76)), "gap": ((7, 8), (68, 69)), "total": 77},
    "17": {"name": "台灯", "center": 37, "train": (9, 65), "hold": ((0, 6), (68, 74)), "gap": ((7, 8), (66, 67)), "total": 75},
    "10": {"name": "建筑", "center": 42, "train": (9, 75), "hold": ((0, 6), (78, 84)), "gap": ((7, 8), (76, 77)), "total": 85},
}

IDS = ["4", "14", "17", "10"]

C04O_DIR = Path(__file__).resolve().parent
EXPERIMENTS_DIR = C04O_DIR.parent
ROOT_DIR = EXPERIMENTS_DIR.parent
C04I_DIR = EXPERIMENTS_DIR / "C04I"
C04J_DIR = EXPERIMENTS_DIR / "C04J"
C04L_DIR = EXPERIMENTS_DIR / "C04L"
C04N_DIR = EXPERIMENTS_DIR / "C04N"
AG02E_CONFIG_PATH = ROOT_DIR / "ResearchLab" / "research" / "spatial" / "live-multiframe" / "antigravity" / "AG02E" / "frozen_eval_config.json"
FFMPEG_PATH = ROOT_DIR / "tools" / "ffmpeg-win-x86_64-v7.1.exe"

for sub in ("data", "figures", "videos", "logs", "tests"):
    (C04O_DIR / sub).mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hold_indices(k: str) -> Set[int]:
    out: Set[int] = set()
    for lo, hi in SPLITS[str(k)]["hold"]:
        out.update(range(lo, hi + 1))
    return out


def gap_indices(k: str) -> Set[int]:
    out: Set[int] = set()
    for lo, hi in SPLITS[str(k)]["gap"]:
        out.update(range(lo, hi + 1))
    return out


def forbidden_indices(k: str) -> Set[int]:
    return hold_indices(k) | gap_indices(k)


def filter_train_candidates(k: str, raw_candidates: Iterable[int]) -> tuple[List[int], List[int]]:
    k = str(k)
    lo, hi = SPLITS[k]["train"]
    forb = forbidden_indices(k)
    allowed: Set[int] = set()
    dropped: Set[int] = set()
    for idx in raw_candidates:
        i = int(idx)
        if lo <= i <= hi and i not in forb:
            allowed.add(i)
        else:
            dropped.add(i)
    return sorted(allowed), sorted(dropped)


def assert_train_only(k: str, indices: Iterable[int], context: str = "") -> List[int]:
    k = str(k)
    lo, hi = SPLITS[k]["train"]
    hold = hold_indices(k)
    gap = gap_indices(k)
    vals = sorted({int(i) for i in indices})
    bad_hold = [i for i in vals if i in hold]
    bad_gap = [i for i in vals if i in gap]
    bad_oob = [i for i in vals if not (lo <= i <= hi)]
    if bad_hold or bad_gap or bad_oob:
        raise AssertionError(
            f"ISOLATION VIOLATION [{k}] {context}: hold={bad_hold}, gap={bad_gap}, oob={bad_oob}, train=[{lo},{hi}]"
        )
    return vals


class IsolatedSequenceReader:
    def __init__(self, k: str, npy_path: Path | None = None):
        import numpy as np

        self.k = str(k)
        self.path = npy_path or (C04I_DIR / "data" / f"{self.k}.npy")
        self._arr = np.load(self.path, mmap_mode="r")
        expected = SPLITS[self.k]["total"]
        if len(self._arr) != expected:
            raise AssertionError(f"Frame count mismatch for {self.k}: got {len(self._arr)}, expected {expected}")
        self.read_log: Set[int] = set()

    def __getitem__(self, idx):
        if isinstance(idx, (list, tuple)):
            vals = assert_train_only(self.k, idx, "batch_read")
            self.read_log.update(vals)
            return self._arr[idx]
        i = int(idx)
        assert_train_only(self.k, [i], "single_read")
        self.read_log.add(i)
        return self._arr[i]

    def summary(self) -> dict:
        used = assert_train_only(self.k, self.read_log, "summary")
        return {
            "sample": self.k,
            "path": str(self.path),
            "train_range": list(SPLITS[self.k]["train"]),
            "read_indices": used,
            "read_count": len(used),
            "hold_overlap": sorted(set(used) & hold_indices(self.k)),
            "gap_overlap": sorted(set(used) & gap_indices(self.k)),
        }


def audit_c04n_existing() -> dict:
    """Read-only verification of C04N NPZs & logs per C-04O requirement."""
    import numpy as np

    out = {}
    n_auto_log = json.loads((C04N_DIR / "logs" / "auto_layer_isolation.json").read_text(encoding="utf-8"))
    for k in IDS:
        npz_path = C04N_DIR / "data" / f"{k}_N.npz"
        d = np.load(npz_path)
        donors = [int(x) for x in d["donor_frames"]]
        src_ix = sorted({int(x) for x in np.unique(d["source_frame"]) if int(x) >= 0})
        log_ix = [int(x) for x in n_auto_log[k]["read_indices"]]
        n_line_log = json.loads((C04N_DIR / "logs" / f"{k}_n_lines.json").read_text(encoding="utf-8"))["isolation"]["read_indices"]
        all_used = sorted(set(donors) | set(src_ix) | set(log_ix) | set(int(x) for x in n_line_log))
        assert_train_only(k, all_used, f"audit_c04n[{k}]")
        out[k] = {
            "npz_path": str(npz_path),
            "npz_sha256": sha256_file(npz_path),
            "depths": [round(float(x), 6) for x in d["depth"]],
            "donor_frames": donors,
            "source_frame_indices": src_ix,
            "auto_layer_read_indices": log_ix,
            "refine_n_read_indices": [int(x) for x in n_line_log],
            "all_clean": True,
        }
    return out
