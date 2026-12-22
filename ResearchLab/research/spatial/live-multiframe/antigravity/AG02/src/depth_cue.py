"""Local offline Depth Anything V2 Small cue loader (reusing B-01 cache, zero downloads)."""
from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image
import torch
from transformers import AutoImageProcessor, AutoModelForDepthEstimation


DEFAULT_CACHE_DIR = Path(
    r"G:\NRK-Spatial\ResearchLab\.cache\b01-depth\models\Depth-Anything-V2-Small-hf"
)


class LocalDepthCue:
    """Computes normalized relative inverse-depth [0, 1] (higher = closer) strictly offline."""

    def __init__(self, model_dir: Path = DEFAULT_CACHE_DIR, device: torch.device | None = None):
        self.model_dir = Path(model_dir)
        self.device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
        if not self.model_dir.is_dir():
            raise FileNotFoundError(f"Local cached Depth Anything V2 Small not found: {self.model_dir}")
        self.processor = AutoImageProcessor.from_pretrained(
            str(self.model_dir), local_files_only=True
        )
        self.model = AutoModelForDepthEstimation.from_pretrained(
            str(self.model_dir), local_files_only=True
        ).to(self.device)
        self.model.eval()

    @torch.no_grad()
    def predict_inv_depth(self, rgb_u8: np.ndarray) -> np.ndarray:
        """Return (H, W) float32 normalized inverse depth in [0, 1] (1=closest, 0=farthest)."""
        h, w = rgb_u8.shape[:2]
        pil = Image.fromarray(rgb_u8, mode="RGB")
        inputs = self.processor(images=pil, return_tensors="pt")
        inputs = {k: v.to(self.device) for k, v in inputs.items()}
        out = self.model(**inputs)
        pred = out.predicted_depth
        pred_up = torch.nn.functional.interpolate(
            pred.unsqueeze(1), size=(h, w), mode="bilinear", align_corners=False
        )[0, 0]
        arr = pred_up.detach().cpu().numpy().astype(np.float32)
        p2, p98 = np.percentile(arr, [2.0, 98.0])
        if p98 - p2 < 1e-6:
            return np.zeros((h, w), dtype=np.float32)
        norm = np.clip((arr - p2) / (p98 - p2), 0.0, 1.0)
        return norm.astype(np.float32)
