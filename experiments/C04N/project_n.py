"""Isolated projection renderer for NRK Spatial C-04N.

Uses identical depth-reocclusion projection for both M and N atlases (zero os.chdir side effects).
Verifies pixel identity on dark areas (max RGB < 0.20) and zero-weight regions.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from isolation import C04I_DIR, C04J_DIR, C04N_DIR

sys.path.insert(0, str(C04J_DIR))
import baseline as j_baseline  # noqa: E402
from baseline import (  # noqa: E402
    F,
    PlyDepthAnisoProxy,
    box,
    byte,
    camera_basis_t,
    rgb,
    smooth,
    tensor,
    torch,
)

# Override read() so it never depends on os.getcwd() / os.chdir().
def _safe_read(tag: str):
    root = C04I_DIR if "orbit" in tag else C04J_DIR
    return tuple(
        np.array(Image.open(root / f / f"{tag}__{s}.png").convert("RGB"))
        for f, s in [("renders", "p0"), ("masks", "blk"), ("masks", "mag")]
    )


j_baseline.read = _safe_read
INFO = json.loads((C04I_DIR / "data" / "poses.json").read_text(encoding="utf-8"))["captures"]


def get_rows(k: str):
    if str(k) == "4":
        adaptive = json.loads((C04J_DIR / "data" / "adaptive.json").read_text(encoding="utf-8"))["captures"]
        poses = json.loads((C04J_DIR / "data" / "poses.json").read_text(encoding="utf-8"))["captures"]
        # Groups: adaptive (0..64, -4..+6 deg), 6 (65..129), 8 (130..194, stress), 10 (195..259)
        return adaptive + poses
    return [r for r in INFO if r["kind"] == "orbit" and r["group"] == str(k)]


def get_groups(k: str):
    series = get_rows(k)
    if str(k) == "4":
        return [
            ("adaptive", series[0:65]),   # -4 to +6 deg primary trajectory
            ("6", series[65:130]),        # ±6 deg
            ("8", series[130:195]),       # ±8 deg stress comparison
        ]
    return [(str(k), series)]


class IsolatedProjector:
    """Caches baseline draws & depth proxy maps so M and N evaluate on identical renders."""

    def __init__(self, k: str):
        self.k = str(k)
        # Ensure C04J/baseline.make loads C04I bank/gates cleanly without os.chdir.
        j_baseline.SAMPLES[self.k] = {"ply": C04I_DIR / "models" / f"I{self.k}.ply"}
        self._draw = j_baseline.make(self.k)
        self._proxy = PlyDepthAnisoProxy(self.k)
        self.center = tensor(np.load(C04N_DIR / "data" / f"z{self.k}.npy"))
        self.y, self.x = torch.meshgrid(
            torch.arange(768, device=self.center.device),
            torch.arange(576, device=self.center.device),
            indexing="ij",
        )
        self._base_cache: dict[str, tuple[np.ndarray, torch.Tensor]] = {}

    def get_base_and_z(self, row: dict):
        tag = row["tag"]
        if tag not in self._base_cache:
            a = self._draw(row)[1]
            z = tensor(self._proxy.render_maps(row["pose"], 576, 768, False)["z_near"])
            self._base_cache[tag] = (a, z)
        return self._base_cache[tag]

    def load_atlas(self, npz_path: Path):
        data = np.load(npz_path)
        colors = rgb(data["color"])
        wt = tensor(data["wt"])
        depths = tensor(data["depth"])[:, None, None]
        types = tensor(data["types"]).float() if "types" in data else torch.zeros_like(wt)
        layers = torch.cat(
            [
                colors * wt[..., None],
                wt[..., None],
                (self.center[None] / depths)[..., None],
                types[..., None],
            ],
            dim=3,
        ).permute(0, 3, 1, 2)
        return {"layers": layers, "depths": depths}

    def render(
        self,
        row: dict,
        atlas: dict,
        *,
        guard_r: int = 2,
        guard_thr: float = 0.48,
        guard_ramp: float = 0.38,
        dark_thr: float = 0.20,
        motion_norm: float = 9.0,
        edge_protect_px: int = 0,
    ):
        a, z = self.get_base_and_z(row)
        p = row["pose"]
        pos, r, u, f = camera_basis_t(p)
        focal = 384.0 / np.tan(np.radians(p["fov"] / 2.0))
        ray = f + ((self.x - 287.5) / focal)[..., None] * r - ((self.y - 383.5) / focal)[..., None] * u
        depths = atlas["depths"]
        dist = (depths - pos[2]) / ray[..., 2]
        sx = 287.5 - focal * (pos[0] + dist * ray[..., 0]) / depths
        sy = 383.5 - focal * (pos[1] + dist * ray[..., 1]) / depths
        grid = torch.stack([(sx + 0.5) / 288.0 - 1.0, (sy + 0.5) / 384.0 - 1.0], 3)
        hits = F.grid_sample(atlas["layers"], grid, align_corners=False).permute(0, 2, 3, 1)

        base = rgb(a)
        out = base.clone()
        dark = base.amax(2) < dark_thr
        # Optional foreground anti-aliased edge dilation for guard ablation (default 0 = identical to C04M).
        dark_guard = dark
        if edge_protect_px > 0:
            dark_guard = (
                F.max_pool2d(
                    dark.float()[None, None],
                    2 * edge_protect_px + 1,
                    1,
                    edge_protect_px,
                )[0, 0]
                > 0.5
            )
        alpha = torch.zeros_like(z)
        src_type = torch.zeros_like(z)
        for i in range(len(depths)):
            col = hits[i, :, :, :3] / hits[i, :, :, 3:4].clamp_min(0.001)
            zfg = hits[i, :, :, 4] * depths[i]
            near = (z > 0.05) & (z < torch.maximum(zfg * 1.12, dist[i] * 0.74))
            guard = box(near.float(), guard_r)
            visible = (guard < guard_thr) & ~dark & ~near
            if edge_protect_px > 0:
                # Attenuate extrapolation transition on thin anti-aliased halo next to dark clothing.
                edge_fade = torch.where(dark_guard, torch.full_like(guard, 0.35), torch.ones_like(guard))
            else:
                edge_fade = 1.0
            motion = (self.x - sx[i]).abs() + (self.y - sy[i]).abs()
            w = hits[i, :, :, 3] * visible * smooth((guard_thr - guard) / guard_ramp) * smooth(motion / motion_norm) * edge_fade
            out = torch.lerp(out, col, w[..., None])
            take = w > alpha
            src_type = torch.where(take, hits[i, :, :, 5].round(), src_type)
            alpha = torch.maximum(alpha, w)

        b = byte(out)
        dark_np = dark.cpu().numpy()
        alpha_np = alpha.cpu().numpy()
        # Hard pixel-identity assertion on dark regions (max RGB < 0.20) and zero-weight regions!
        frozen = dark_np | (alpha_np == 0.0)
        assert np.array_equal(b[frozen], a[frozen]), "Pixel identity violated on dark or zero-weight region!"
        return a, b, alpha_np, src_type.cpu().numpy().astype(np.uint8)
