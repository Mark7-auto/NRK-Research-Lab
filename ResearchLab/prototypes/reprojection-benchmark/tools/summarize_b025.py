"""Aggregate B-02.5 result CSVs into B025_ALGORITHM_COMPARISON.csv."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "outputs" / "b025-reprojection"
RESEARCH = REPO / "research" / "spatial" / "freeze-motion"


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(v):
    try:
        return float(v)
    except Exception:
        return None


def mean(rows, key):
    vals = [num(r.get(key)) for r in rows]
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else ""


def summarize(rows, benchmark, group_keys):
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r.get(k, "") for k in group_keys)].append(r)
    out = []
    for key, sub in sorted(groups.items()):
        d = {"benchmark": benchmark, "n": len(sub)}
        for k, v in zip(group_keys, key):
            d[k] = v
        for k in (
            "uncovered_fraction", "border_fraction", "small_hole_fraction", "large_hole_fraction",
            "common_visible_miss_rate", "wrong_coverage_fraction", "mask_iou_common", "psnr_common",
            "ssim_common", "depth_mae_common", "sharpness_ratio", "sharpness_luma_grad_mean",
            "conflict_fraction", "low_confidence_fraction", "mean_coverage_confidence", "render_ms",
        ):
            v = mean(sub, k)
            if v != "":
                d[k] = round(v, 5)
        out.append(d)
    return out


def main():
    rows = []
    syn = load(OUT / "synthetic" / "synth_results.csv")
    rows += summarize([r for r in syn if r["pose"] != "zero"], "synthetic_nonzero_poses", ["method"])
    for pose in ("lat+2pct", "orbit+1", "orbit-1", "orbit+2", "orbit-2", "orbit+4", "orbit-4"):
        rows += summarize([r for r in syn if r["pose"] == pose], f"synthetic_{pose}", ["method"])
    for name, path, variants in (
        ("real360", OUT / "real360" / "real360_results.csv", None),
        ("final720", OUT / "final720" / "final720_r0_results.csv", None),
    ):
        rr = load(path)
        rows += summarize(rr, name, ["method"])
        rows += summarize([r for r in rr if r["view"] in ("1", "-1", "2", "-2", "4", "-4")], f"{name}_nonzero_views", ["method"])
    ref = load(OUT / "final720" / "final720_refine_results.csv")
    rows += summarize(ref, "final720_refine", ["variant", "method"])
    mot = load(OUT / "motion" / "motion_sweep_results.csv")
    rows += summarize(mot, "motion_sweep", ["p_fraction", "method"])
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    dst = RESEARCH / "B025_ALGORITHM_COMPARISON.csv"
    with open(dst, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print("wrote", dst, len(rows), "rows")
    for r in rows:
        if r["benchmark"] in ("synthetic_nonzero_poses", "real360", "final720"):
            print(r["benchmark"], r["method"], "n", r["n"], "unc", r.get("uncovered_fraction", ""),
                  "miss", r.get("common_visible_miss_rate", ""), "wrong", r.get("wrong_coverage_fraction", ""),
                  "psnr", r.get("psnr_common", ""), "ms", r.get("render_ms", ""))


if __name__ == "__main__":
    main()
