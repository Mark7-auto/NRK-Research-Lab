import numpy as np
import torch
import torch.nn.functional as F

from . import config

torch.set_grad_enabled(False)


def _box_mean(x, radius):
    if radius <= 0:
        return x
    y = x[None, None]
    y = F.avg_pool2d(y, kernel_size=2 * radius + 1, stride=1, padding=radius, count_include_pad=False)
    return y[0, 0]


def _norm_params(aligned, lo=None, hi=None):
    if lo is None or hi is None:
        lo = float(np.min(aligned))
        hi = float(np.max(aligned))
    scale = hi - lo
    if not np.isfinite(scale) or scale <= 1e-12:
        scale = 1.0
    return float(lo), float(scale)


def condition_true(aligned):
    return aligned.astype(np.float32, copy=True)


def bilinear(raw, height, width):
    x = torch.from_numpy(np.ascontiguousarray(raw, dtype=np.float32)).view(1, 1, raw.shape[0], raw.shape[1])
    y = F.interpolate(x, size=(height, width), mode="bilinear", align_corners=False)
    return y.view(height, width).numpy().astype(np.float32, copy=False)


def bicubic(raw, height, width):
    x = torch.from_numpy(np.ascontiguousarray(raw, dtype=np.float32)).view(1, 1, raw.shape[0], raw.shape[1])
    y = F.interpolate(x, size=(height, width), mode="bicubic", align_corners=False)
    return y.view(height, width).numpy().astype(np.float32, copy=False)


def guided_filter(aligned, rgb_u8, radius=4, eps=1e-4, lo=None, hi=None):
    h, w = aligned.shape
    lo, scale = _norm_params(aligned, lo, hi)
    p = (torch.from_numpy(np.ascontiguousarray(aligned, dtype=np.float32)) - lo) / scale
    rgb = torch.from_numpy(rgb_u8).permute(2, 0, 1).to(torch.float32) / 255.0
    luma = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    mean_i = _box_mean(luma, radius)
    mean_p = _box_mean(p, radius)
    mean_ip = _box_mean(luma * p, radius)
    cov_ip = mean_ip - mean_i * mean_p
    mean_ii = _box_mean(luma * luma, radius)
    var_i = mean_ii - mean_i * mean_i
    a = cov_ip / (var_i + eps)
    b = mean_p - a * mean_i
    mean_a = _box_mean(a, radius)
    mean_b = _box_mean(b, radius)
    q = mean_a * luma + mean_b
    out = (q * scale + lo).numpy().astype(np.float32, copy=False)
    return out


def joint_bilateral(aligned, rgb_u8, radius=2, sigma_rgb=0.08, sigma_space=1.5, lo=None, hi=None):
    height, width = aligned.shape
    lo, scale = _norm_params(aligned, lo, hi)
    p = (torch.from_numpy(np.ascontiguousarray(aligned, dtype=np.float32)) - lo) / scale
    rgb = torch.from_numpy(np.ascontiguousarray(rgb_u8)).permute(2, 0, 1).to(torch.float32) / 255.0
    rgb = rgb.contiguous()
    p_pad = F.pad(p[None, None], (radius, radius, radius, radius), mode="reflect")[0, 0]
    rgb_pad = F.pad(rgb[None], (radius, radius, radius, radius), mode="reflect")[0]
    num = torch.zeros_like(p)
    den = torch.zeros_like(p)
    inv_2sigma_r2 = 1.0 / (2.0 * sigma_rgb * sigma_rgb)
    inv_2sigma_s2 = 1.0 / (2.0 * sigma_space * sigma_space)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            ys = radius + dy
            xs = radius + dx
            rgb_s = rgb_pad[:, ys:ys + height, xs:xs + width]
            diff = rgb - rgb_s
            diff.pow_(2)
            diff2 = diff.sum(0)
            weight = torch.exp(diff2.mul_(-inv_2sigma_r2))
            spatial = float(np.exp(-(dx * dx + dy * dy) * inv_2sigma_s2))
            weight.mul_(spatial)
            p_s = p_pad[ys:ys + height, xs:xs + width]
            num.addcmul_(weight, p_s)
            den.add_(weight)
    q = num / den
    return (q * scale + lo).numpy().astype(np.float32, copy=False)


def median_filter(aligned, radius=1, lo=None, hi=None):
    lo, scale = _norm_params(aligned, lo, hi)
    p = (torch.from_numpy(np.ascontiguousarray(aligned, dtype=np.float32)) - lo) / scale
    p_pad = F.pad(p[None, None], (radius, radius, radius, radius), mode="reflect")[0, 0]
    h, w = p.shape
    windows = []
    for dy in range(2 * radius + 1):
        for dx in range(2 * radius + 1):
            windows.append(p_pad[dy:dy + h, dx:dx + w])
    stack = torch.stack(windows, dim=0)
    q = torch.median(stack, dim=0).values
    return (q * scale + lo).numpy().astype(np.float32, copy=False)


def apply_algorithm(algo_id, aligned, raw, rgb_u8, sample_params=None):
    """Apply one algorithm. Inputs are B-01 arrays; returns float32 HxW in the same depth scale as aligned."""
    sample_params = sample_params or {}
    lo = sample_params.get("filter_lo")
    hi = sample_params.get("filter_hi")
    if algo_id == "R0":
        out = condition_true(aligned)
    elif algo_id == "R1":
        out = bilinear(raw, aligned.shape[0], aligned.shape[1])
    elif algo_id == "R2":
        out = bicubic(raw, aligned.shape[0], aligned.shape[1])
    elif algo_id == "R3":
        p = config.ALGORITHM_PARAMS["R3"]
        out = guided_filter(aligned, rgb_u8, radius=p["radius"], eps=p["eps"], lo=lo, hi=hi)
    elif algo_id == "R4":
        p = config.ALGORITHM_PARAMS["R4"]
        out = joint_bilateral(aligned, rgb_u8, radius=p["radius"], sigma_rgb=p["sigma_rgb"], sigma_space=p["sigma_space"], lo=lo, hi=hi)
    elif algo_id == "R5":
        p = config.ALGORITHM_PARAMS["R5"]
        out = median_filter(aligned, radius=p["radius"], lo=lo, hi=hi)
    else:
        raise ValueError(f"unknown algorithm: {algo_id}")
    out = np.asarray(out, dtype=np.float32)
    if out.shape != aligned.shape:
        raise RuntimeError(f"{algo_id} output shape {out.shape} != {aligned.shape}")
    return out
