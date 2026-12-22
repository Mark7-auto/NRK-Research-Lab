"""Strict TRAIN/HOLD frame isolation guard for NRK Spatial C-04N.

Matches the shared AG-02E protocol in 协作/工单/C-04N.md verbatim.
Zero clamping: out-of-range candidate indices are dropped BEFORE reading seq[idx].
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, List, Set

# 0-indexed, inclusive endpoints.
SPLITS = {
    "4": {
        "name": "黑衣人像",
        "center": 45,
        "train": (9, 80),
        "hold": ((0, 6), (83, 89)),
        "gap": ((7, 8), (81, 82)),
        "total": 90,
    },
    "14": {
        "name": "耳机",
        "center": 38,
        "train": (9, 67),
        "hold": ((0, 6), (70, 76)),
        "gap": ((7, 8), (68, 69)),
        "total": 77,
    },
    "17": {
        "name": "台灯",
        "center": 37,
        "train": (9, 65),
        "hold": ((0, 6), (68, 74)),
        "gap": ((7, 8), (66, 67)),
        "total": 75,
    },
    "10": {
        "name": "建筑",
        "center": 42,
        "train": (9, 75),
        "hold": ((0, 6), (78, 84)),
        "gap": ((7, 8), (76, 77)),
        "total": 85,
    },
}

IDS = ["4", "14", "17", "10"]

C04N_DIR = Path(__file__).resolve().parent
EXPERIMENTS_DIR = C04N_DIR.parent
C04I_DIR = EXPERIMENTS_DIR / "C04I"
C04J_DIR = EXPERIMENTS_DIR / "C04J"
C04M_DIR = EXPERIMENTS_DIR / "C04M"
C04L_DIR = EXPERIMENTS_DIR / "C04L"
FFMPEG_PATH = EXPERIMENTS_DIR.parent / "tools" / "ffmpeg-win-x86_64-v7.1.exe"

for sub in ("data", "figures", "videos", "logs"):
    (C04N_DIR / sub).mkdir(parents=True, exist_ok=True)


def hold_indices(k: str) -> Set[int]:
    s = SPLITS[str(k)]
    out: Set[int] = set()
    for lo, hi in s["hold"]:
        out.update(range(lo, hi + 1))
    return out


def gap_indices(k: str) -> Set[int]:
    s = SPLITS[str(k)]
    out: Set[int] = set()
    for lo, hi in s["gap"]:
        out.update(range(lo, hi + 1))
    return out


def forbidden_indices(k: str) -> Set[int]:
    return hold_indices(k) | gap_indices(k)


def filter_train_candidates(k: str, raw_candidates: Iterable[int]) -> tuple[List[int], List[int]]:
    """Filter raw candidate indices strictly to TRAIN range. NEVER clamp!

    Returns (allowed_sorted_unique, dropped_sorted_unique).
    """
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
            f"ISOLATION VIOLATION [{k}] {context}: "
            f"hold={bad_hold}, gap={bad_gap}, oob={bad_oob}, allowed=[{lo},{hi}]"
        )
    return vals


class IsolatedSequenceReader:
    """Wrapper around read-only .npy mmap that logs and enforces TRAIN-only reads."""

    def __init__(self, k: str, npy_path: Path | None = None):
        import numpy as np

        self.k = str(k)
        self.path = npy_path or (C04I_DIR / "data" / f"{self.k}.npy")
        self._arr = np.load(self.path, mmap_mode="r")
        expected = SPLITS[self.k]["total"]
        if len(self._arr) != expected:
            raise AssertionError(
                f"Frame count mismatch for {self.k}: got {len(self._arr)}, expected {expected}"
            )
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
            "total_frames": int(len(self._arr)),
            "train_range": list(SPLITS[self.k]["train"]),
            "hold_ranges": [list(r) for r in SPLITS[self.k]["hold"]],
            "gap_ranges": [list(r) for r in SPLITS[self.k]["gap"]],
            "read_indices": used,
            "read_count": len(used),
            "hold_overlap": sorted(set(used) & hold_indices(self.k)),
            "gap_overlap": sorted(set(used) & gap_indices(self.k)),
        }


def audit_c04i_edge_cache() -> dict:
    """Verify whether C04I outer-edge compensation caches touched any HOLD/GAP frames."""
    import numpy as np

    report = {}
    for k in IDS:
        bank_path = C04I_DIR / "data" / f"{k}_bank.npz"
        z = np.load(bank_path)
        idx = [int(x) for x in z["indices"]]
        hold_hit = sorted(set(idx) & hold_indices(k))
        gap_hit = sorted(set(idx) & gap_indices(k))
        report[k] = {
            "bank_path": str(bank_path),
            "indices": idx,
            "train_range": list(SPLITS[k]["train"]),
            "hold_overlap": hold_hit,
            "gap_overlap": gap_hit,
            "clean": len(hold_hit) == 0 and len(gap_hit) == 0,
        }
    return report


def audit_c04m_history() -> dict:
    """Document which historical C04M fit indices violated the new C-04N TRAIN split."""
    report = {}
    for k in IDS:
        jpath = C04M_DIR / "data" / f"{k}.json"
        recs = json.loads(jpath.read_text(encoding="utf-8"))
        frames = sorted({int(f["frame"]) for r in recs for f in r.get("fits", [])})
        hold_hit = sorted(set(frames) & hold_indices(k))
        gap_hit = sorted(set(frames) & gap_indices(k))
        report[k] = {
            "center": SPLITS[k]["center"],
            "train_range": list(SPLITS[k]["train"]),
            "historical_fit_frames": frames,
            "hold_overlap": hold_hit,
            "gap_overlap": gap_hit,
            "clean": len(hold_hit) == 0 and len(gap_hit) == 0,
        }
    return report


if __name__ == "__main__":
    audit = {
        "c04i_edge_bank": audit_c04i_edge_cache(),
        "c04m_historical_fits": audit_c04m_history(),
    }
    out = C04N_DIR / "logs" / "isolation_audit.json"
    out.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(audit, ensure_ascii=False, indent=2))
