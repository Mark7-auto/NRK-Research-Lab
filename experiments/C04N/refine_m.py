"""Strictly TRAIN-isolated M baseline refinement (exact C04M/refine.py logic).

Exports C04N/data/{k}_M.npz with matching C04M keys (depth, color, wt, types) plus
donor_frames, coord_convention, and source_notes.
"""
from __future__ import annotations

import json
import sys

import cv2
import numpy as np
from scipy import ndimage as ndi

from isolation import C04N_DIR, IDS, SPLITS, IsolatedSequenceReader, assert_train_only

cv2.setNumThreads(4)


def extend_m(seq, fits, d, center, b, good, filled, alpha, status, used_frames):
    def warp(f):
        idx = int(f["frame"])
        used_frames.add(idx)
        a = cv2.warpAffine(
            seq[idx], np.array(f["matrix"]), (576, 768), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        )
        return np.clip(a + f["bias"], 0, 255).astype("uint8")

    if len(fits) < 3:
        return None
    n, lab, stats, _ = cv2.connectedComponentsWithStats(good.astype("uint8"))
    large = np.where(stats[:, 4] > 480)[0]
    if len(large) < 2:
        return None
    images = np.array([warp(f) for f in fits])
    dominant = None
    bestscore = 0
    for idx in large:
        if idx == 0:
            continue
        seed = lab == idx
        agree = (np.abs(images[:, seed].astype("i2") - b[seed]).max(2) < 17).mean(1)
        best = np.argsort(agree)[-3:]
        if agree[best].min() < 0.60:
            continue
        data = images[best].astype("f")
        col = np.median(data, axis=0)
        stable = (np.ptp(data, axis=0).max(2) < 22) & (col.max(2) > 50)
        anchor = seed & (np.abs(b - col).max(2) < 18) & stable
        if anchor.sum() < 400:
            continue
        score = (np.abs(b[good] - col[good]).max(1) < 16).sum()
        if score > bestscore:
            bestscore = score
            dominant = (col, stable, [int(fits[x]["frame"]) for x in best])
        dist, ix = ndi.distance_transform_edt(~anchor, return_indices=True)
        same = np.abs(col - col[tuple(ix)]).max(2) < 20
        ok = (stable & same) & (dist < 50)
        _, lab2 = cv2.connectedComponents(ok.astype("uint8"))
        connected = np.bincount(lab2[anchor & ok], minlength=lab2.max() + 1)
        ok &= connected[lab2] > 30
        keep = ok & (center < 0.82 * d)
        core = cv2.morphologyEx(keep.astype("uint8"), cv2.MORPH_CLOSE, np.ones((11, 11), "uint8"))
        core = ndi.binary_fill_holes(core)
        if not keep.any():
            continue
        gap, near = ndi.distance_transform_edt(~keep, return_indices=True)
        valid = core | (gap < 13)
        reliable = stable & (dist < 28) & (col.max(2) > 70)
        value = col[tuple(near)]
        value[reliable] = col[reliable]
        confidence = np.clip(1 - gap / 14, 0, 1)
        confidence[core] = 1
        confidence = cv2.GaussianBlur(confidence.astype("f"), (7, 7), 1)
        use = valid & (confidence > alpha) & (center < 0.91 * d)
        filled[use] = value[use]
        alpha[use] = confidence[use]
        status[use] = 2
        status[use & (reliable | keep)] = 1
        print(f"  [M] triplet comp={idx} frames={[fits[x]['frame'] for x in best]} px={int(use.sum())}", flush=True)
    return dominant


def build_m(k: str) -> dict:
    raw = np.load(C04N_DIR / "data" / f"{k}_raw.npz")
    center = np.load(C04N_DIR / "data" / f"z{k}.npy")
    meta = json.loads((C04N_DIR / "data" / f"{k}_fits.json").read_text(encoding="utf-8"))
    seq = IsolatedSequenceReader(k)
    used_frames = {SPLITS[k]["center"]}

    colors = []
    weights = []
    types = []
    layer_donors = []

    for d, b, w in zip(raw["depth"], raw["color"], raw["wt"]):
        fits = next((q["fits"] for q in meta["layers"] if abs(q["depth"] - float(d)) < 1e-4), [])
        filled = b.copy()
        den = cv2.GaussianBlur((w > 0.35).astype("f"), (9, 9), 2)
        mu = cv2.GaussianBlur(b.astype("f") * (w > 0.35)[:, :, None], (9, 9), 2) / np.maximum(den[:, :, None], 0.001)
        deviation = np.abs(b - mu).max(2)
        clean = (w > 0.4) & (deviation < 15) & (den > 0.58)
        clean = cv2.morphologyEx(clean.astype("uint8"), cv2.MORPH_OPEN, np.ones((5, 5), "uint8"))
        _, cc, s, _ = cv2.connectedComponentsWithStats(clean)
        keep = (clean > 0) & (s[cc, 4] >= 70)
        smooth = cv2.GaussianBlur((keep & (deviation < 6)).astype("f"), (11, 11), 2)
        good = keep & (smooth > 0.55)
        _, cc, s, _ = cv2.connectedComponentsWithStats(good.astype("uint8"))
        good &= s[cc, 4] > 75
        alpha = np.zeros_like(w, dtype=np.float32)
        status = np.zeros_like(w, dtype=np.uint8)
        if good.any():
            dist, ix = ndi.distance_transform_edt(~good, return_indices=True)
            size = s[cc[tuple(ix)], 4]
            cap = np.clip(np.sqrt(size) * 0.57, 4, 33)
            gap = np.clip(1 - dist / cap, 0, 1)
            strength = gap * gap * (3 - 2 * gap)
            alpha = (strength * (center < d * 0.81)).astype("f")
            alpha = cv2.GaussianBlur(alpha, (7, 7), 1.3)
            filled = mu[tuple(ix)].clip(0, 255).astype("uint8")
            filled[good] = b[good]
            status[alpha > 0] = 2
            status[good] = 1
        dominant = extend_m(seq, fits, float(d), center, b, good, filled, alpha, status, used_frames)
        solid = (alpha > 0.75) & (filled.max(2) > 55)
        _, bl, sz, _ = cv2.connectedComponentsWithStats(solid.astype("uint8"))
        solid &= sz[bl, 4] > 900
        if solid.any():
            dist, nearest = ndi.distance_transform_edt(~solid, return_indices=True)
            conf = np.clip(1 - (dist - 13) / 30, 0, 1).astype("f")
            conf *= cv2.GaussianBlur((center < d * 0.85).astype("f"), (21, 21), 4)
            replace = (conf > alpha) & (dist < 43)
            filled[replace] = filled[tuple(nearest)][replace]
            alpha[replace] = conf[replace]
            status[replace] = 2
        dom_frames = []
        if dominant is not None:
            col, stable, dom_frames = dominant
            distance, _ = ndi.distance_transform_edt(~good, return_indices=True)
            uniform = cv2.blur(stable.astype("f"), (7, 7)) > 0.77
            same = np.abs(col - filled).max(2) < 25
            trusted = (stable & uniform) & (distance < 29) & (col.max(2) > 62) & (alpha > 0.15)
            lock = trusted & same
            filled[lock] = col[lock]
            status[lock] = 1
            alpha[lock] = np.maximum(alpha[lock], 0.94)
            mono = cv2.cvtColor(col.astype("uint8"), cv2.COLOR_RGB2GRAY)
            lines = cv2.createLineSegmentDetector().detect(mono)[0]
            if lines is not None:
                Y, X = np.indices(alpha.shape)
                for x1, y1, x2, y2 in lines[:, 0]:
                    length = abs(y2 - y1)
                    if length < 54 or abs(x1 - x2) > 0.09 * length:
                        continue
                    delta = X - (x1 + (Y - y1) * (x2 - x1) / (y2 - y1))
                    band = (np.abs(delta) < 14) & (Y >= min(y1, y2) - 3) & (Y <= max(y1, y2) + 4)
                    if (band & good).sum() < 130 or np.mean(stable[band]) < 0.76:
                        continue
                    use = band & (alpha > 0.14) & stable & (col.max(2) > 55) & same
                    filled[use] = col[use]
                    status[use] = 1
        med = cv2.medianBlur(filled, 9)
        reject = (np.abs(filled.astype("i2") - med).max(2) > 27) & (alpha > 0.5)
        filled[reject] = med[reject]
        status[reject] = 2
        weights.append(alpha)
        colors.append(filled)
        types.append(status)
        layer_donors.append(sorted({int(f["frame"]) for f in fits}))
        print(f"refine_M[{k}] d={d:.2f} good={int(good.sum())} wt>0.25={int((alpha>0.25).sum())} t1={int((status==1).sum())} t2={int((status==2).sum())}", flush=True)

    all_donors = assert_train_only(k, used_frames, f"refine_M[{k}]")
    np.savez_compressed(
        C04N_DIR / "data" / f"{k}_M.npz",
        depth=raw["depth"].astype(np.float64),
        color=np.array(colors, dtype=np.uint8),
        wt=np.array(weights, dtype=np.float32),
        types=np.array(types, dtype=np.uint8),
        donor_frames=np.array(all_donors, dtype=np.int32),
        coord_convention=np.array("center_frame_image_xy_576x768_origin_top_left_y_down"),
        source_notes=np.array(
            f"C-04N isolated M baseline (exact C04M refine logic), TRAIN={SPLITS[k]['train']}, center={SPLITS[k]['center']}, zero_clamping=True"
        ),
    )
    iso = seq.summary()
    iso["donor_frames_by_layer"] = layer_donors
    return iso


if __name__ == "__main__":
    targets = sys.argv[1:] or IDS
    out = {k: build_m(k) for k in targets}
    (C04N_DIR / "logs" / "refine_m_isolation.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
