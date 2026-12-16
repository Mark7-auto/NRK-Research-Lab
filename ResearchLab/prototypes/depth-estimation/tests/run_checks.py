"""Automated acceptance checks for B-01 outputs (stdlib + installed deps only)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
if str(PROTO) not in sys.path:
    sys.path.insert(0, str(PROTO))

from b01_depth import imaging  # noqa: E402
from b01_depth.pipeline import REQUIRED_RUN_KEYS, prepare_run_dir  # noqa: E402

EXPECTED_SAMPLES = [
    "10_portrait_by_car",
    "02_macro_pine_droplets",
    "06_architecture_blue_sky",
    "19_flash_facecream_portrait",
    "20_flash_dorm_portrait",
    "09_christmas_room",
]
MODEL_SHA = "3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70"
DEFAULT_LIBRARY = Path(r"G:\NRK-Spatial\ML-SHARP\test-library")
DEFAULT_OUTPUT_ROOT = Path(r"G:\NRK-Spatial\ResearchLab\outputs\b01-depth")


class Recorder:
    def __init__(self):
        self.items = []

    def add(self, name, ok, detail):
        self.items.append({"name": name, "passed": bool(ok), "detail": str(detail)})
        print(("PASS" if ok else "FAIL") + f"  {name}: {detail}", flush=True)

    def section(self, name, fn):
        try:
            ok, detail = fn()
            self.add(name, ok, detail)
        except Exception as exc:
            self.add(name, False, f"{type(exc).__name__}: {exc}")


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def png_ihdr(path: Path):
    b = Path(path).read_bytes()[:33]
    if b[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not png")
    width, height = struct.unpack(">II", b[16:24])
    return {"width": width, "height": height, "bit_depth": b[24], "color_type": b[25]}


def load_run(main_run: Path, sample: str):
    d = main_run / sample
    return d, json.loads((d / "run.json").read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--main-run", required=True)
    ap.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    ap.add_argument("--library-dir", default=str(DEFAULT_LIBRARY))
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--test-results-dir", default=None)
    args = ap.parse_args()
    main_run = Path(args.main_run)
    out_root = Path(args.output_root)
    results_dir = Path(args.test_results_dir) if args.test_results_dir else out_root
    results_dir.mkdir(parents=True, exist_ok=True)
    rec = Recorder()
    runs = {}

    rec.section("samples_present_and_ok", lambda: _samples_present(main_run, runs, rec))

    def raw_checks():
        details = []
        for sid, row in runs.items():
            d = main_run / sid
            raw = np.load(d / "depth_raw.npy")
            if raw.dtype != np.float32:
                return False, f"{sid}: dtype {raw.dtype}"
            if list(raw.shape) != row["raw_depth_shape"]:
                return False, f"{sid}: shape {raw.shape} != {row['raw_depth_shape']}"
            if not np.isfinite(raw).all():
                return False, f"{sid}: non-finite values"
            if int(np.isnan(raw).sum()) != row["nan_count"] or int(np.isinf(raw).sum()) != row["inf_count"]:
                return False, f"{sid}: nan/inf counts mismatch"
            if float(raw.max()) == float(raw.min()):
                return False, f"{sid}: constant depth"
            details.append(f"{sid}:{raw.shape}")
        return True, "; ".join(details)

    rec.section("raw_depth_npy", raw_checks)

    def png_checks():
        details = []
        for sid, row in runs.items():
            d = main_run / sid
            hdr = png_ihdr(d / "depth_16bit.png")
            if hdr["bit_depth"] != 16 or hdr["color_type"] != 0:
                return False, f"{sid}: IHDR {hdr}"
            if (hdr["width"], hdr["height"]) != (row["aligned_depth_shape"][1], row["aligned_depth_shape"][0]):
                return False, f"{sid}: png size mismatch"
            arr = np.array(Image.open(d / "depth_16bit.png"))
            if arr.dtype != np.uint16:
                return False, f"{sid}: dtype {arr.dtype}"
            if arr.max() <= 255 or len(np.unique(arr)) <= 256:
                return False, f"{sid}: looks like 8-bit content"
            details.append(f"{sid}:bit16 max={int(arr.max())}")
        return True, "; ".join(details)

    rec.section("depth_16bit_png", png_checks)

    def aligned_checks():
        details = []
        for sid, row in runs.items():
            d = main_run / sid
            al = np.load(d / "depth_aligned.npy")
            if list(al.shape) != row["aligned_depth_shape"]:
                return False, f"{sid}: aligned shape {al.shape}"
            if al.shape != (row["input_height"], row["input_width"]):
                return False, f"{sid}: aligned != oriented input size"
            if not np.isfinite(al).all():
                return False, f"{sid}: non-finite aligned values"
            c = Image.open(d / "comparison.png")
            if c.size != (row["input_width"] * 3, row["input_height"] + 40):
                return False, f"{sid}: comparison size {c.size}"
            details.append(f"{sid}:{al.shape[1]}x{al.shape[0]}")
        return True, "; ".join(details)

    rec.section("aligned_depth_and_comparison", aligned_checks)

    def exif_checks():
        manifest = json.loads((Path(args.library_dir) / "manifest.json").read_text(encoding="utf-8"))
        entries = {str(e["id"]): e for e in manifest["images"]}
        details = []
        for sid, row in runs.items():
            e = entries.get(str(row.get("manifest_id")))
            if not e:
                return False, f"{sid}: manifest entry missing"
            src = Path(args.library_dir) / e["file"]
            img, raw_w, raw_h, orient, w, h = imaging.load_rgb_with_exif(src)
            if (w, h) != (row["input_width"], row["input_height"]):
                return False, f"{sid}: oriented {(w, h)} != {(row['input_width'], row['input_height'])}"
            if (raw_w, raw_h) != (e["width"], e["height"]):
                return False, f"{sid}: raw size mismatch with manifest"
            details.append(f"{sid}:orient={orient}")
        tmp = results_dir / "_tests"
        tmp.mkdir(parents=True, exist_ok=True)
        syn = tmp / "exif_orientation_6.jpg"
        im = Image.new("RGB", (80, 60))
        for y in range(60):
            for x in range(80):
                im.putpixel((x, y), ((x * 3) % 256, (y * 4) % 256, (x + y) % 256))
        exif = Image.Exif()
        exif[0x0112] = 6
        im.save(syn, quality=95, exif=exif)
        _, rw, rh, o, ow, oh = imaging.load_rgb_with_exif(syn)
        if (rw, rh, o, ow, oh) != (80, 60, 6, 60, 80):
            return False, f"synthetic exif: {(rw, rh, o, ow, oh)}"
        return True, "; ".join(details) + "; synthetic orient=6 -> 80x60 becomes 60x80"

    rec.section("exif_orientation", exif_checks)

    def input_sha():
        manifest = json.loads((Path(args.library_dir) / "manifest.json").read_text(encoding="utf-8"))
        entries = {str(e["id"]): e for e in manifest["images"]}
        for sid, row in runs.items():
            e = entries[str(row["manifest_id"])]
            src = Path(args.library_dir) / e["file"]
            now = sha(src)
            if now != row["input_sha256"] or now != str(e["sha256"]).lower():
                return False, f"{sid}: input sha changed"
        return True, "all input SHA-256 equal manifest and before/after record"

    rec.section("input_unchanged", input_sha)

    def repeat_checks():
        details = []
        for sid, row in runs.items():
            n = int(row.get("inference_repeat_count", 0))
            if n < 1:
                return False, f"{sid}: no warmed repeats"
            reps = row["inference_repeat_ms"]
            if len(reps) != n:
                return False, f"{sid}: repeat count mismatch"
            med = float(np.median(reps))
            if abs(med - row["inference_median_ms"]) > 1e-6:
                return False, f"{sid}: median mismatch"
            diff = float(row["repeat_max_abs_diff"])
            if not np.isfinite(diff) or diff > 1e-2:
                return False, f"{sid}: repeat diff {diff}"
            details.append(f"{sid}:diff={diff:g},med={med:.2f}ms")
        return True, "; ".join(details)

    rec.section("repeat_inference", repeat_checks)

    def depth_direction():
        sid = "06_architecture_blue_sky"
        d, row = load_run(main_run, sid)
        al = np.load(d / "depth_aligned.npy")
        h = al.shape[0]
        top = float(al[: max(1, h // 10)].mean())
        mid = float(al[int(h * 0.45): int(h * 0.85)].mean())
        ok = top < mid
        return ok, f"sample 06 top10% mean={top:.4f} vs lower-middle mean={mid:.4f} (expected top<mid for larger=near)"

    rec.section("depth_direction_sky_vs_building", depth_direction)

    def model_checks():
        for sid, row in runs.items():
            if row["model_sha256"] != MODEL_SHA:
                return False, f"{sid}: model sha mismatch"
        mf = Path(r"G:\NRK-Spatial\ResearchLab\.cache\b01-depth\models\Depth-Anything-V2-Small-hf\model.safetensors")
        actual = sha(mf)
        return actual == MODEL_SHA, f"local weights sha={actual}"

    rec.section("model_sha256", model_checks)

    def existing_run_protection():
        before = sha(main_run / "run_meta.json")
        cli = PROTO / "run_b01.py"
        cmd = [
            args.python, str(cli), "run", "--run-id", main_run.name,
            "--samples", "09", "--output-root", str(out_root), "--repeats", "0",
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        after = sha(main_run / "run_meta.json")
        if r.returncode == 0:
            return False, "existing run id unexpectedly succeeded"
        if before != after:
            return False, "existing main run_meta.json modified"
        return True, f"existing run id refused: {r.stderr.strip().splitlines()[:1]}"

    rec.section("existing_run_not_overwritten", existing_run_protection)

    def prepare_dir_check():
        tmp_root = results_dir / "_tests" / "runid_guard"
        tmp_root.mkdir(parents=True, exist_ok=True)
        rid = "guard_" + str(int(time.time()))
        p = prepare_run_dir(tmp_root, rid)
        (p / "sentinel.txt").write_text("existing experiment", encoding="utf-8")
        try:
            prepare_run_dir(tmp_root, rid)
        except FileExistsError:
            return True, "prepare_run_dir refuses reusing non-empty run id"
        return False, "prepare_run_dir reused a non-empty run dir"

    rec.section("prepare_run_dir_guard", prepare_dir_check)

    def invalid_input():
        tmp = results_dir / "_tests"
        tmp.mkdir(parents=True, exist_ok=True)
        bad = tmp / "not_an_image.jpg"
        bad.write_text("this is not an image", encoding="utf-8")
        try:
            imaging.load_rgb_with_exif(bad)
        except ValueError as exc:
            return True, f"invalid image rejected: {exc}"
        return False, "invalid image accepted"

    rec.section("invalid_input_error", invalid_input)

    def offline_cpu():
        run_id = "b01_test_offline_cpu_" + str(int(time.time()))
        env = os.environ.copy()
        env["HF_HUB_OFFLINE"] = "1"
        env["TRANSFORMERS_OFFLINE"] = "1"
        cli = PROTO / "run_b01.py"
        cmd = [
            args.python, str(cli), "run", "--samples", "17", "--target-size", "392",
            "--device", "cpu", "--repeats", "1", "--run-id", run_id,
            "--output-root", str(out_root),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=env)
        if r.returncode != 0:
            return False, f"offline CPU CLI failed: {r.stderr[-400:]}"
        d = out_root / run_id / "17_small_old_photo"
        row = json.loads((d / "run.json").read_text(encoding="utf-8"))
        if row["status"] != "ok" or row["inference_device"] != "cpu":
            return False, f"unexpected offline CPU row: {row.get('status')}, {row.get('inference_device')}"
        if row["peak_vram_allocated_mb"] is not None or row["peak_vram_reserved_mb"] is not None:
            return False, "CPU run reported VRAM peaks"
        if not (d / "depth_raw.npy").exists() or not (d / "comparison.png").exists():
            return False, "offline CPU outputs missing"
        return True, f"offline CPU run ok, run_id={run_id}, input={row['actual_model_input_shape']}, inference={row['inference_ms']:.1f}ms"

    rec.section("offline_after_model_ready_and_cpu_path", offline_cpu)

    def resolution_checks():
        found = {}
        for name in ("392", "518", "770"):
            cands = sorted(out_root.glob(f"b01_res{name}*"))
            cands = [c for c in cands if c.is_dir() and (c / "run_meta.json").exists()]
            if not cands:
                return False, f"resolution run for S={name} not found"
            run = cands[-1]
            meta = json.loads((run / "run_meta.json").read_text(encoding="utf-8"))
            if meta.get("target_size_override") != int(name):
                return False, f"{run.name}: target_size_override={meta.get('target_size_override')}"
            for sid in ("10_portrait_by_car", "06_architecture_blue_sky"):
                row = json.loads((run / sid / "run.json").read_text(encoding="utf-8"))
                if row["status"] != "ok" or row["target_size_override"] != int(name):
                    return False, f"{run.name}/{sid}: bad row"
                found[name] = (run.name, row["actual_model_input_shape"])
        return True, json.dumps(found, ensure_ascii=False)

    rec.section("resolution_experiments_392_518_770", resolution_checks)

    summary = {
        "tested_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "main_run": str(main_run),
        "total": len(rec.items),
        "passed": sum(1 for x in rec.items if x["passed"]),
        "failed": sum(1 for x in rec.items if not x["passed"]),
        "items": rec.items,
    }
    json_path = results_dir / "test_results.json"
    txt_path = results_dir / "test_results.txt"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    txt_path.write_text(
        "\n".join(
            f"[{'PASS' if x['passed'] else 'FAIL'}] {x['name']}: {x['detail']}"
            for x in rec.items
        )
        + f"\n\n{summary['passed']}/{summary['total']} passed; failed={summary['failed']}\n",
        encoding="utf-8",
    )
    print(f"\n{summary['passed']}/{summary['total']} checks passed -> {txt_path}")
    return 0 if summary["failed"] == 0 else 1


def _samples_present(main_run, runs, rec):
    missing = []
    for sid in EXPECTED_SAMPLES:
        d = main_run / sid
        if not (d / "run.json").exists():
            missing.append(sid)
            continue
        row = json.loads((d / "run.json").read_text(encoding="utf-8"))
        if row.get("status") != "ok":
            missing.append(f"{sid}:status={row.get('status')}")
            continue
        miss_keys = [k for k in REQUIRED_RUN_KEYS if k not in row]
        if miss_keys:
            missing.append(f"{sid}:missing={miss_keys}")
            continue
        need = ("depth_raw.npy", "depth_aligned.npy", "depth_16bit.png", "depth_gray.png", "depth_color.png", "comparison.png")
        for name in need:
            if not (d / name).exists():
                missing.append(f"{sid}:{name}")
        runs[sid] = row
    if missing:
        return False, "problems: " + ", ".join(missing)
    return True, f"{len(runs)} samples complete with status=ok and all required keys/files"


if __name__ == "__main__":
    raise SystemExit(main())
