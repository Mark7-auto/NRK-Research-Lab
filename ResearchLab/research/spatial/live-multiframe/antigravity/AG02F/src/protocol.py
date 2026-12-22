"""Shared split isolation protocol, raw-index filtering (never clamping), and SHA-256 helpers."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True)
class SampleSplit:
    sample_id: str
    name: str
    name_zh: str
    role: str
    center: int
    total_frames: int
    train_set: frozenset[int]
    holdout_set: frozenset[int]
    buffer_set: frozenset[int]

    @property
    def train_indices(self) -> list[int]:
        return sorted(self.train_set)

    @property
    def holdout_indices(self) -> list[int]:
        return sorted(self.holdout_set)

    @property
    def buffer_indices(self) -> list[int]:
        return sorted(self.buffer_set)

    def assert_valid(self) -> None:
        assert self.center in self.train_set, f"{self.sample_id}: center {self.center} not in train"
        assert self.train_set.isdisjoint(self.holdout_set), f"{self.sample_id}: train/holdout overlap!"
        assert self.train_set.isdisjoint(self.buffer_set), f"{self.sample_id}: train/buffer overlap!"
        assert self.holdout_set.isdisjoint(self.buffer_set), f"{self.sample_id}: holdout/buffer overlap!"
        union = self.train_set | self.holdout_set | self.buffer_set
        expected = frozenset(range(self.total_frames))
        assert union == expected, f"{self.sample_id}: split does not partition 0..{self.total_frames - 1}"

    def filter_train_candidates(self, raw_indices: list[int]) -> tuple[list[int], list[int]]:
        """Filter raw candidate indices strictly to train_set. NEVER clamp out-of-range indices."""
        kept = sorted({int(i) for i in raw_indices if int(i) in self.train_set})
        dropped = sorted({int(i) for i in raw_indices if int(i) not in self.train_set})
        assert set(kept).isdisjoint(self.holdout_set | self.buffer_set), "Leakage after filtering!"
        return kept, dropped

    def assert_train_only(self, indices: list[int], context: str = "") -> None:
        bad = sorted(set(int(i) for i in indices) - self.train_set)
        if bad:
            raise AssertionError(
                f"[{self.sample_id}] Non-train indices used in {context}: {bad} "
                f"(train={min(self.train_set)}..{max(self.train_set)})"
            )

    def assert_holdout_only(self, indices: list[int], context: str = "") -> None:
        bad = sorted(set(int(i) for i in indices) - self.holdout_set)
        if bad:
            raise AssertionError(
                f"[{self.sample_id}] Non-holdout indices used in {context}: {bad}"
            )


def load_splits(cfg: dict[str, Any]) -> dict[str, SampleSplit]:
    out: dict[str, SampleSplit] = {}
    for sid, spec in cfg["splits"].items():
        t0, t1 = spec["train_range"]
        hset: set[int] = set()
        for a, b in spec["holdout_ranges"]:
            hset.update(range(int(a), int(b) + 1))
        bset: set[int] = set()
        for a, b in spec["buffer_ranges"]:
            bset.update(range(int(a), int(b) + 1))
        sp = SampleSplit(
            sample_id=str(sid),
            name=str(spec["name"]),
            name_zh=str(spec["name_zh"]),
            role=str(spec["role"]),
            center=int(spec["center"]),
            total_frames=int(spec["total_frames"]),
            train_set=frozenset(range(int(t0), int(t1) + 1)),
            holdout_set=frozenset(hset),
            buffer_set=frozenset(bset),
        )
        sp.assert_valid()
        out[str(sid)] = sp
    return out


def c04m_raw_candidate_indices(center: int, step: int = 4, max_off: int = 45, min_abs: int = 3) -> list[int]:
    """Generate raw C04M candidate indices WITHOUT clamping to endpoints."""
    return [center + j for j in range(-max_off, max_off + 1, step) if abs(j) > min_abs]


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
