"""Pinned Depth Anything V2 Small loader and timing helpers."""
from __future__ import annotations

import ctypes
import json
import platform
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import torch

from .imaging import sha256_file

try:
    import transformers
except Exception:  # pragma: no cover
    transformers = None

DEFAULT_MODEL_DIR = Path(
    r"G:\NRK-Spatial\ResearchLab\.cache\b01-depth\models\Depth-Anything-V2-Small-hf"
)
DEFAULT_MODEL_NAME = "depth-anything/Depth-Anything-V2-Small-hf"
DEFAULT_MODEL_REVISION = "5426e4f0f36572d16453bbda7a8389317b1bef99"
DEFAULT_MODEL_SHA256 = "3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70"
DEFAULT_MODEL_LICENSE = "apache-2.0 (model card); code Apache-2.0"


class ModelIntegrityError(RuntimeError):
    pass


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def process_memory_mb() -> dict:
    out = {"working_set_mb": None, "peak_working_set_mb": None}
    if sys.platform != "win32":
        return out
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = _PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        handle = kernel32.GetCurrentProcess()
        ok = psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(counters), counters.cb
        )
        if ok:
            out["working_set_mb"] = counters.WorkingSetSize / (1024 * 1024)
            out["peak_working_set_mb"] = counters.PeakWorkingSetSize / (1024 * 1024)
    except Exception:
        pass
    return out


def driver_version() -> str | None:
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip().splitlines()[0].strip()
    except Exception:
        pass
    return None


def environment_info() -> dict:
    cuda_available = bool(torch.cuda.is_available())
    info: dict[str, Any] = {
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "pytorch_version": torch.__version__,
        "cuda_runtime_version": torch.version.cuda,
        "torch_cuda_build": torch.version.cuda,
        "torch_cuda_available": cuda_available,
        "transformers_version": getattr(transformers, "__version__", None),
        "gpu_count": torch.cuda.device_count() if cuda_available else 0,
        "gpu_name": None,
        "driver_version": driver_version(),
        "gpu_total_memory_mb": None,
        "precision": "fp32",
    }
    if cuda_available:
        try:
            info["gpu_name"] = torch.cuda.get_device_name(0)
            info["gpu_total_memory_mb"] = (
                torch.cuda.get_device_properties(0).total_memory / (1024 * 1024)
            )
        except Exception:
            pass
    return info


def read_model_manifest(model_dir: Path = DEFAULT_MODEL_DIR) -> dict:
    manifest_path = Path(model_dir) / "model_manifest.json"
    if not manifest_path.exists():
        raise ModelIntegrityError(
            f"model manifest not found: {manifest_path}; run tools/fetch_model.py first"
        )
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def verify_model(model_dir: Path = DEFAULT_MODEL_DIR, manifest: dict | None = None) -> dict:
    manifest = manifest or read_model_manifest(model_dir)
    weights = Path(model_dir) / "model.safetensors"
    if not weights.exists():
        raise ModelIntegrityError(f"missing weights: {weights}")
    actual = sha256_file(weights)
    expected = manifest.get("model_sha256") or manifest.get("sha256")
    if expected is None or actual.lower() != str(expected).lower():
        raise ModelIntegrityError(
            f"model SHA-256 mismatch: expected {expected}, got {actual}"
        )
    if manifest.get("model_name") != DEFAULT_MODEL_NAME:
        raise ModelIntegrityError(
            f"unexpected model_name in manifest: {manifest.get('model_name')}"
        )
    if manifest.get("model_revision") != DEFAULT_MODEL_REVISION:
        raise ModelIntegrityError(
            f"unexpected model_revision in manifest: {manifest.get('model_revision')}"
        )
    return {
        "model_name": manifest["model_name"],
        "model_revision": manifest["model_revision"],
        "model_sha256": actual,
        "model_license": manifest.get("model_license", DEFAULT_MODEL_LICENSE),
        "manifest_path": str(Path(model_dir) / "model_manifest.json"),
        "license_file": str(Path(model_dir) / "LICENSE-Depth-Anything-V2.txt"),
    }


@dataclass
class ForwardResult:
    raw_tensor: torch.Tensor
    ms: float


class DepthEstimator:
    def __init__(
        self,
        model_dir: str | Path = DEFAULT_MODEL_DIR,
        device: str = "auto",
        verify: bool = True,
    ):
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation

        self.model_dir = Path(model_dir)
        self.manifest = read_model_manifest(self.model_dir)
        self.model_meta = verify_model(self.model_dir, self.manifest) if verify else {
            "model_name": self.manifest.get("model_name"),
            "model_revision": self.manifest.get("model_revision"),
            "model_sha256": self.manifest.get("model_sha256"),
            "model_license": self.manifest.get("model_license"),
        }
        if device == "auto":
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            self.device = torch.device(device)
            if self.device.type == "cuda" and not torch.cuda.is_available():
                raise RuntimeError("CUDA requested but torch.cuda.is_available() is false")

        t0 = time.perf_counter()
        tp = time.perf_counter()
        self.processor = AutoImageProcessor.from_pretrained(
            str(self.model_dir), local_files_only=True
        )
        processor_ms = (time.perf_counter() - tp) * 1000.0
        tm = time.perf_counter()
        self.model = AutoModelForDepthEstimation.from_pretrained(
            str(self.model_dir),
            local_files_only=True,
            torch_dtype=torch.float32,
        )
        self.model.eval()
        self.model.to(self.device)
        if self.device.type == "cuda":
            torch.cuda.synchronize()
        model_ms = (time.perf_counter() - tm) * 1000.0
        self.load_ms = (time.perf_counter() - t0) * 1000.0
        self.load_detail = {
            "processor_ms": processor_ms,
            "model_ms": model_ms,
            "model_load_ms": self.load_ms,
            "device": str(self.device),
        }
        self.env = environment_info()

    def preprocess_config(self, target_size: int | None = None) -> dict:
        p = self.processor
        cfg = {
            "do_resize": getattr(p, "do_resize", None),
            "size": getattr(p, "size", None),
            "keep_aspect_ratio": getattr(p, "keep_aspect_ratio", None),
            "ensure_multiple_of": getattr(p, "ensure_multiple_of", None),
            "resample": getattr(p, "resample", None),
            "do_rescale": getattr(p, "do_rescale", None),
            "rescale_factor": getattr(p, "rescale_factor", None),
            "do_normalize": getattr(p, "do_normalize", None),
            "image_mean": getattr(p, "image_mean", None),
            "image_std": getattr(p, "image_std", None),
            "do_pad": getattr(p, "do_pad", None),
            "size_divisor": getattr(p, "size_divisor", None),
            "target_size_override": target_size,
        }
        if target_size is not None:
            cfg["size"] = {"height": int(target_size), "width": int(target_size)}
        return cfg

    def preprocess(self, image, target_size: int | None = None):
        kwargs = {"images": image, "return_tensors": "pt"}
        if target_size is not None:
            kwargs["size"] = {"height": int(target_size), "width": int(target_size)}
        t0 = time.perf_counter()
        inputs = self.processor(**kwargs)
        preprocess_ms = (time.perf_counter() - t0) * 1000.0
        t1 = time.perf_counter()
        pixel_values = inputs["pixel_values"].to(self.device, dtype=torch.float32)
        if self.device.type == "cuda":
            torch.cuda.synchronize()
        h2d_ms = (time.perf_counter() - t1) * 1000.0
        return pixel_values, preprocess_ms, h2d_ms, self.preprocess_config(target_size)

    def forward(self, pixel_values: torch.Tensor) -> ForwardResult:
        if self.device.type == "cuda":
            torch.cuda.synchronize()
            start = torch.cuda.Event(enable_timing=True)
            end = torch.cuda.Event(enable_timing=True)
            start.record()
            with torch.inference_mode():
                outputs = self.model(pixel_values)
            end.record()
            torch.cuda.synchronize()
            ms = float(start.elapsed_time(end))
        else:
            t0 = time.perf_counter()
            with torch.inference_mode():
                outputs = self.model(pixel_values)
            ms = (time.perf_counter() - t0) * 1000.0
        return ForwardResult(outputs.predicted_depth.detach(), ms)

    def measure_sequence(self, pixel_values_list: list[torch.Tensor]) -> dict:
        """Back-to-back inference with no per-sample host synchronization on CUDA."""
        if self.device.type == "cuda":
            torch.cuda.synchronize()
            start = torch.cuda.Event(enable_timing=True)
            end = torch.cuda.Event(enable_timing=True)
            start.record()
            with torch.inference_mode():
                for pv in pixel_values_list:
                    self.model(pv)
            end.record()
            torch.cuda.synchronize()
            total = float(start.elapsed_time(end))
        else:
            t0 = time.perf_counter()
            with torch.inference_mode():
                for pv in pixel_values_list:
                    self.model(pv)
            total = (time.perf_counter() - t0) * 1000.0
        n = max(1, len(pixel_values_list))
        return {
            "count": len(pixel_values_list),
            "total_ms": total,
            "mean_ms": total / n,
            "device": str(self.device),
            "note": "consecutive forward only; preprocessing/postprocessing/export excluded",
        }

    def postprocess(self, raw_tensor: torch.Tensor, target_hw: tuple[int, int]):
        if self.device.type == "cuda":
            torch.cuda.synchronize()
        t0 = time.perf_counter()
        raw_cpu = raw_tensor.detach().float().cpu().numpy()
        if raw_cpu.ndim == 3:
            raw_cpu = raw_cpu[0]
        raw_cpu = np.ascontiguousarray(raw_cpu, dtype=np.float32)
        wrapped = SimpleNamespace(predicted_depth=raw_tensor)
        aligned_t = self.processor.post_process_depth_estimation(
            wrapped, target_sizes=[target_hw]
        )[0]["predicted_depth"]
        aligned = aligned_t.detach().float().cpu().numpy()
        aligned = np.ascontiguousarray(aligned, dtype=np.float32)
        if aligned.shape != (target_hw[0], target_hw[1]):
            raise RuntimeError(
                f"aligned depth shape {aligned.shape} != target {target_hw}"
            )
        elapsed = (time.perf_counter() - t0) * 1000.0
        return raw_cpu, aligned, elapsed
