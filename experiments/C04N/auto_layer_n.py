"""Strictly TRAIN-isolated auto-layering for NRK Spatial C-04N.

Identical algorithmic structure to C04M/auto_layer.py, with three safety fixes:
  1. Candidate indices are filtered strictly to SPLITS[k]['train'] BEFORE reading (ZERO clamping).
  2. All reads go through IsolatedSequenceReader (logs & asserts zero HOLD/GAP overlap).
  3. All outputs stay inside C04N/data/ and C04N/figures/.
"""
from __future__ import annotations

import json
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from isolation import (
    C04N_DIR,
    IDS,
    SPLITS,
    IsolatedSequenceReader,
    assert_train_only,
    filter_train_candidates,
)
from prepare_n import peaks

cv2.setNumThreads(4)


def strip(images, labels):
    h, w = images[0].shape[:2]
    bar = 30
    gap = 4
    canvas = Image.new("RGB", (w * len(images) + gap * (len(images) - 1), h + bar), (18, 22, 26))
    draw = ImageDraw.Draw(canvas)
    for i, (im, txt) in enumerate(zip(images, labels)):
        x = i * (w + gap)
        canvas.paste(Image.fromarray(im), (x, bar))
        draw.text((x + 6, 8), str(txt), fill=(238, 240, 244))
    return np.array(canvas)


def compatible(ref, bg, candidate, query):
    def vectors(im, m):
        lab = cv2.cvtColor(cv2.GaussianBlur(im, (3, 3), 0.85), cv2.COLOR_RGB2LAB)
        u, v = np.where(m)
        return np.column_stack([u / 50, v / 60, lab[m] / [18, 8, 8]])

    if not query.any() or not bg.any():
        return np.zeros_like(query)
    near = cKDTree(vectors(ref, bg))
    distance, _ = near.query(vectors(candidate, query), distance_upper_bound=1.05)
    passed = np.zeros_like(query)
    passed[query] = np.isfinite(distance)
    return passed


def dil(m, r):
    return cv2.dilate(m.astype("uint8"), np.ones((2 * r + 1, 2 * r + 1), np.uint8)) > 0


def erode(m, r):
    return ~dil(~m, r)


def components(m, n):
    _, lab, s, _ = cv2.connectedComponentsWithStats(m.astype("uint8"))
    return m & (s[:, 4][lab] >= n)


def layers(z):
    modes = peaks(z).tolist()
    if len(modes) < 2:
        modes = np.percentile(z, [20, 80]).tolist()
    labels = np.argmin(np.abs(np.log(z[:, :, None] / np.array(modes))), axis=2)
    return modes, labels


def get_tracks(a, frames):
    gray = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    features = cv2.goodFeaturesToTrack(gray, 3000, 0.002, 5, blockSize=5)
    opt = dict(winSize=(21, 21), maxLevel=4)
    p = features[:, 0]
    tracks = []
    for b in frames:
        g = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
        f, ok, err = cv2.calcOpticalFlowPyrLK(gray, g, features, None, **opt)
        r, back, _ = cv2.calcOpticalFlowPyrLK(g, gray, f, None, **opt)
        good = (ok * back)[:, 0].astype(bool) & (err[:, 0] < 22) & (np.linalg.norm(r[:, 0] - p, axis=1) < 1.25)
        tracks.append((p[good], f[good, 0]))
    return tracks


def fit(a, b, pair, support):
    p, q = pair
    x, y = p.round().astype(int).T
    keep = support[y, x]
    if keep.sum() < 12:
        return None
    p, q = p[keep], q[keep]
    mat, inlier = cv2.estimateAffinePartial2D(p, q, method=cv2.RANSAC, ransacReprojThreshold=3.0, maxIters=2000)
    if mat is None or inlier.sum() < 10 or inlier.mean() < 0.25:
        return None
    pts = p[inlier[:, 0] > 0]
    if np.ptp(pts, axis=0).min() < 42:
        return None
    warped = cv2.warpAffine(b, mat, (576, 768), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    good = support & (warped.max(2) > 12)
    if good.sum() < 20:
        return None
    bias = np.clip(np.median((a.astype("i2") - warped)[good], axis=0), -15, 15)
    warped = (warped + bias).clip(0, 255).astype("uint8")
    error = np.abs(warped.astype("i2") - a).mean(2)
    if np.median(error[good]) > 15:
        return None
    anchors = np.zeros_like(support, "uint8")
    x, y = pts.round().astype(int).T
    anchors[y, x] = 1
    near = cv2.distanceTransform(1 - anchors, cv2.DIST_L2, 5) < 130
    light = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    contrast = cv2.dilate(light, np.ones((5, 5), "uint8")) - cv2.erode(light, np.ones((5, 5), "uint8"))
    align = good & (contrast > 24) & (error < 12)
    cells = cv2.boxFilter(align.astype("f"), -1, (101, 101), normalize=False) > 32
    near |= dil(cells, 36)
    return warped, near, dict(
        matrix=mat.tolist(),
        bias=bias.tolist(),
        mae=float(error[good].mean()),
        median_err=float(np.median(error[good])),
        inliers=int(len(pts)),
        inlier_ratio=float(inlier.mean()),
    )


def grow(color, mask, seed):
    lab = cv2.cvtColor(cv2.GaussianBlur(color, (3, 3), 0), cv2.COLOR_RGB2LAB).astype("i2")
    edge = np.zeros(mask.shape, bool)
    for axis in (0, 1):
        d = np.abs(lab - np.roll(lab, 1, axis))
        edge |= (d[:, :, 0] > 20) | (d[:, :, 1:].max(2) > 9)
    inside = mask & ~edge
    _, g = cv2.connectedComponents(inside.astype("uint8"), connectivity=4)
    n = np.bincount(g[inside & seed], minlength=g.max() + 1)
    return dil((n[g] >= 12) & inside, 1) & mask, edge


def solve(k: str) -> dict:
    z = np.load(C04N_DIR / "data" / f"z{k}.npy")
    modes, labels = layers(z)
    seq = IsolatedSequenceReader(k)
    m = SPLITS[k]["center"]

    # Match C04M raw candidate offsets, BUT strictly DROP out-of-TRAIN indices BEFORE reading (NO clamping!).
    raw_candidates = [m + j for j in range(-45, 46, 4) if abs(j) > 3]
    ix, dropped = filter_train_candidates(k, raw_candidates)
    assert_train_only(k, [m] + ix, f"auto_layer[{k}]")

    a = seq[m]
    frames = seq[ix]
    tracks = get_tracks(a, frames)
    print(f"auto_layer[{k}] center={m} modes={[round(x,3) for x in modes]} allowed={len(ix)} dropped={dropped}", flush=True)

    result = []
    record = []
    for group, d in reversed(list(enumerate(modes[1:], 1))):
        layer = (labels == group) & (np.abs(z / d - 1) < 0.18)
        support = erode(layer, 3)
        fg = components(z < d * 0.77, 300)
        if support.sum() < 2000 or not fg.any():
            continue
        zone = dil(fg, 8) & dil(support, 64)
        zone[:12] = False
        zone[-12:] = False
        zone[:, :12] = False
        zone[:, -12:] = False
        y, x = np.where(zone)
        if len(x) < 50:
            continue
        candidates = []
        log = []
        sy, sx = np.where(support & dil(zone, 24))

        def vector(col, u, v):
            lab = cv2.cvtColor(cv2.GaussianBlur(col, (3, 3), 0.9), cv2.COLOR_RGB2LAB)
            return np.column_stack([u / 50, v / 60, lab[u, v] / [16, 7, 7]])

        if not len(sy):
            continue
        material = cKDTree(vector(a, sy, sx))

        for j, frame_img, pair in zip(ix, frames, tracks):
            ans = fit(a, frame_img, pair, support)
            if ans is None:
                continue
            col, near, stats = ans
            stats["frame"] = int(j)
            log.append(stats)
            err = np.abs(col.astype("i2") - a).mean(2)
            reachable, _ = grow(col, near & dil(layer, 68) & (col.max(2) > 40), support & (err < 13))
            valid = reachable & ((err > 22) | ~fg)
            accepted = valid & zone & fg
            yy, xx = np.where(accepted)
            if len(yy):
                dist, _ = material.query(vector(col, yy, xx), distance_upper_bound=1.1)
                valid[yy, xx] = np.isfinite(dist)
            vals = col[y, x].astype("i2")
            vals[~valid[y, x]] = -1000
            candidates.append(vals)
        if len(candidates) < 3:
            continue
        stack = np.stack(candidates)
        best = np.zeros(len(x), int)
        chosen = np.zeros((len(x), 3), "f")
        for item in stack:
            diff = np.abs(stack - item).max(2)
            yes = (diff < 16) & (item[None, :, 0] >= 0)
            count = yes.sum(0)
            update = (count > best) & (count >= 3)
            if update.any():
                chosen[update] = (stack[:, update] * yes[:, update, None]).sum(0) / count[update, None]
                best[update] = count[update]
        c = a.copy()
        c[y, x] = chosen.clip(0, 255)
        hit = np.zeros_like(zone)
        hit[y, x] = best >= 3
        agreed = hit & fg
        c[~agreed] = a[~agreed]
        bg = layer & ~fg
        bridge = hit & ~fg & ~layer
        c[bridge] = chosen[bridge[y, x]]
        reachable, edge = grow(c, (bg | agreed | bridge) & zone, bg & erode(layer, 1))
        consistent = compatible(a, erode(bg, 2) & dil(zone, 20), c, agreed)
        diff = np.abs(c.astype("i2") - a).mean(2)
        distinct = cv2.blur(diff.astype("f"), (9, 9)) > 34
        real = components(agreed & consistent & distinct, 48)
        _, comp = cv2.connectedComponents(real.astype("uint8"))
        connected = np.bincount(comp[real & dil(bg, 6)], minlength=comp.max() + 1)
        real &= connected[comp] >= 8
        real = components(dil(erode(real, 2), 2) & real, 40)
        weight = cv2.GaussianBlur(real.astype("f"), (7, 7), 1.4) * real
        print(f"   layer={group} d={d:.3f} fits={len(log)} agreed={int(agreed.sum())} real={int(real.sum())}", flush=True)
        record.append(dict(depth=float(d), layer=int(group), fits=log, accepted=int(real.sum())))
        result.append((float(d), c, weight, edge))

    if not result:
        result = [(float(modes[-1]), a, np.zeros_like(z), np.zeros_like(z, bool))]

    np.savez_compressed(
        C04N_DIR / "data" / f"{k}_raw.npz",
        depth=np.array([v[0] for v in result], dtype=np.float64),
        color=np.array([v[1] for v in result], dtype=np.uint8),
        wt=np.array([v[2] for v in result], dtype=np.float32),
        labels=labels.astype(np.int32),
    )
    iso_summary = seq.summary()
    iso_summary["raw_candidates"] = raw_candidates
    iso_summary["allowed_candidates"] = ix
    iso_summary["dropped_out_of_train"] = dropped
    iso_summary["fits_used_frames"] = sorted({int(f["frame"]) for r in record for f in r["fits"]})
    assert_train_only(k, iso_summary["fits_used_frames"], f"auto_layer_fits[{k}]")

    (C04N_DIR / "data" / f"{k}_fits.json").write_text(
        json.dumps({"isolation": iso_summary, "layers": record}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    pal = np.array([[242, 166, 90], [98, 184, 156], [96, 136, 198], [158, 120, 196], [216, 90, 90], [32, 112, 90]])
    depth_vis = (a * 0.44 + pal[labels % len(pal)] * 0.56).astype("uint8")
    mask = a.copy()
    overlay = a.copy()
    for d, c, w, edge in reversed(result):
        mask[w > 0.1] = [0, 240, 150]
        overlay[w > 0.1] = c[w > 0.1]
        depth_vis[edge] = [22, 24, 28]
    vis = strip([a, depth_vis, mask, overlay], ["原始帧(TRAIN)", "深度分组与边界", "初筛背景位置", "候选颜色"])
    Image.fromarray(vis).resize((1160, 402)).save(C04N_DIR / "figures" / f"{k}_raw_layers.png")
    return iso_summary


if __name__ == "__main__":
    targets = sys.argv[1:] or IDS
    summaries = {k: solve(k) for k in targets}
    (C04N_DIR / "logs" / "auto_layer_isolation.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8"
    )
