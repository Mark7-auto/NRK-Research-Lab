import numpy as np
import torch
import torch.nn.functional as F

torch.set_grad_enabled(False)


def _box_mean_t(x, radius):
    if radius <= 0:
        return x
    return F.avg_pool2d(x[None, None], kernel_size=2 * radius + 1, stride=1, padding=radius, count_include_pad=False)[0, 0]


def _q_kth(abs_t, q):
    flat = abs_t.flatten()
    n = flat.numel()
    k = max(1, min(n, int(np.ceil(q * n))))
    return float(torch.kthvalue(flat, k).values.item())


def _edge_maps(norm, luma=None):
    x = norm if luma is None else luma
    gx = x[:, 1:] - x[:, :-1]
    gy = x[1:, :] - x[:-1, :]
    return torch.sqrt(gx[:-1, :] ** 2 + gy[:, :-1] ** 2)


def compute_metrics(ref, out, rgb_u8, lo, hi, rois):
    ref_t = torch.from_numpy(np.ascontiguousarray(ref, dtype=np.float32))
    out_t = torch.from_numpy(np.ascontiguousarray(out, dtype=np.float32))
    if ref_t.shape != out_t.shape:
        raise ValueError(f"shape mismatch ref {tuple(ref_t.shape)} out {tuple(out_t.shape)}")
    h, w = ref_t.shape
    finite = torch.isfinite(out_t)
    nan_count = int(torch.isnan(out_t).sum().item())
    inf_count = int(torch.isinf(out_t).sum().item())
    scale = float(hi) - float(lo)
    if not np.isfinite(scale) or scale <= 1e-12:
        scale = 1.0
    ref_n = (ref_t - float(lo)) / scale
    out_n = (out_t - float(lo)) / scale
    delta_raw = out_t - ref_t
    delta_n = out_n - ref_n
    abs_n = torch.abs(delta_n)
    abs_raw = torch.abs(delta_raw)
    m = {
        "height": int(h),
        "width": int(w),
        "nan_count": nan_count,
        "inf_count": inf_count,
        "finite_fraction": float(finite.float().mean().item()),
        "ref_min": float(ref_t.min().item()),
        "ref_max": float(ref_t.max().item()),
        "out_min": float(out_t.min().item()) if nan_count == 0 else None,
        "out_max": float(out_t.max().item()) if nan_count == 0 else None,
        "out_mean": float(out_t.mean().item()) if nan_count == 0 else None,
        "out_std": float(out_t.std().item()) if nan_count == 0 else None,
        "mean_abs_delta_raw": float(abs_raw.mean().item()),
        "max_abs_delta_raw": float(abs_raw.max().item()),
        "mean_abs_delta_norm": float(abs_n.mean().item()),
        "max_abs_delta_norm": float(abs_n.max().item()),
        "p99_abs_delta_norm": _q_kth(abs_n, 0.99),
        "mean_signed_delta_norm": float(delta_n.mean().item()),
        "frac_abs_delta_norm_gt_0.001": float((abs_n > 0.001).float().mean().item()),
        "frac_abs_delta_norm_gt_0.01": float((abs_n > 0.01).float().mean().item()),
    }

    # gradients on normalized depth (mean |gradient| per pixel, normalized depth units)
    ref_grad = _edge_maps(ref_n)
    out_grad = _edge_maps(out_n)
    m["ref_grad_mean"] = float(ref_grad.mean().item())
    m["out_grad_mean"] = float(out_grad.mean().item())
    m["out_grad_p95"] = _q_kth(out_grad, 0.95)
    m["out_grad_p99"] = _q_kth(out_grad, 0.99)

    # local variance / noise in smooth RGB regions (box radius 3 -> 7x7)
    r = 3
    ref_mean = _box_mean_t(ref_n, r)
    ref_var = (_box_mean_t(ref_n * ref_n, r) - ref_mean * ref_mean).clamp_min(0.0)
    out_mean = _box_mean_t(out_n, r)
    out_var = (_box_mean_t(out_n * out_n, r) - out_mean * out_mean).clamp_min(0.0)
    rgb = torch.from_numpy(rgb_u8).permute(2, 0, 1).to(torch.float32) / 255.0
    luma = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    l_mean = _box_mean_t(luma, r)
    l_var = (_box_mean_t(luma * luma, r) - l_mean * l_mean).clamp_min(0.0)
    smooth_mask = l_var < (0.02 ** 2)
    m["local_var_ref_mean"] = float(ref_var.mean().item())
    m["local_var_out_mean"] = float(out_var.mean().item())
    m["smooth_region_fraction"] = float(smooth_mask.float().mean().item())
    m["smooth_local_depth_std_ref"] = float(torch.sqrt(ref_var[smooth_mask]).mean().item()) if bool(smooth_mask.any()) else None
    m["smooth_local_depth_std_out"] = float(torch.sqrt(out_var[smooth_mask]).mean().item()) if bool(smooth_mask.any()) else None

    # RGB-edge vs depth-edge agreement at top 5% magnitudes (agreement only, not correctness)
    rgb_grad = _edge_maps(None, luma=luma)
    gh, gw = rgb_grad.shape
    dg = out_grad[:gh, :gw]
    thresh_frac = 0.95
    flat_rgb = rgb_grad.flatten()
    flat_d = dg.flatten()
    n = flat_rgb.numel()
    k = max(1, min(n, int(np.ceil(thresh_frac * n))))
    rgb_thr = torch.kthvalue(flat_rgb, k).values.item()
    d_thr = torch.kthvalue(flat_d, k).values.item()
    rgb_edge = rgb_grad >= rgb_thr
    d_edge = dg >= d_thr
    union = int((rgb_edge | d_edge).sum().item())
    inter = int((rgb_edge & d_edge).sum().item())
    m["edge_rgb_threshold"] = float(rgb_thr)
    m["edge_depth_threshold"] = float(d_thr)
    m["edge_overlap_jaccard"] = float(inter / union) if union else None
    m["edge_rgb_support"] = float(inter / int(rgb_edge.sum().item())) if int(rgb_edge.sum().item()) else None
    m["edge_depth_support"] = float(inter / int(d_edge.sum().item())) if int(d_edge.sum().item()) else None

    roi_out = {}
    for roi in rois:
        x0, y0, x1, y1 = roi["box_xyxy"]
        sub_d = delta_n[y0:y1, x0:x1]
        sub_abs = torch.abs(sub_d)
        sub_grad = _edge_maps(out_n[y0:y1, x0:x1])
        roi_out[roi["roi_id"]] = {
            "box_xyxy": [int(x0), int(y0), int(x1), int(y1)],
            "mean_abs_delta_norm": float(sub_abs.mean().item()),
            "max_abs_delta_norm": float(sub_abs.max().item()),
            "mean_signed_delta_norm": float(sub_d.mean().item()),
            "out_grad_mean": float(sub_grad.mean().item()),
            "out_min": float(out_t[y0:y1, x0:x1].min().item()),
            "out_max": float(out_t[y0:y1, x0:x1].max().item()),
        }
    m["roi_metrics"] = roi_out
    return m
