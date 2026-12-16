from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from b01_depth.estimator import (  # noqa: E402
    DEFAULT_MODEL_DIR,
    DepthEstimator,
    environment_info,
    read_model_manifest,
    verify_model,
)
from b01_depth.pipeline import (  # noqa: E402
    DEFAULT_LIBRARY_DIR,
    DEFAULT_OUTPUT_ROOT,
    REQUIRED_SAMPLES,
    make_contact_sheet,
    run_suite,
)


def main() -> int:
    ap = argparse.ArgumentParser(description="B-01 single-image depth estimation prototype")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="run one experiment batch")
    p_run.add_argument("--samples", nargs="+", default=REQUIRED_SAMPLES)
    p_run.add_argument("--run-id", default=None)
    p_run.add_argument("--target-size", type=int, default=None, help="processor size override S (392/518/770)")
    p_run.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    p_run.add_argument("--repeats", type=int, default=3)
    p_run.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    p_run.add_argument("--library-dir", default=str(DEFAULT_LIBRARY_DIR))
    p_run.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    p_run.add_argument("--contact-sheet", action="store_true")

    sub.add_parser("env", help="print environment and model manifest status")
    sub.add_parser("verify-model", help="verify pinned model files")

    sub.add_parser("sheet", help="build contact sheet for a run")
    p_sheet = sub.choices["sheet"]
    p_sheet.add_argument("--run-dir", required=True)
    p_sheet.add_argument("--out", default=None)

    args = ap.parse_args()
    if args.cmd == "env":
        info = {"environment": environment_info(), "model_manifest": read_model_manifest(Path(args.model_dir) if hasattr(args, "model_dir") else DEFAULT_MODEL_DIR)}
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "verify-model":
        print(json.dumps(verify_model(DEFAULT_MODEL_DIR), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "sheet":
        run_dir = Path(args.run_dir)
        out = Path(args.out) if args.out else run_dir.parent / f"{run_dir.name}_contact_sheet.png"
        p = make_contact_sheet(run_dir, out)
        print(str(p))
        return 0
    if args.cmd == "run":
        run_id = args.run_id or datetime.datetime.now().strftime("b01_%Y%m%d_%H%M%S")
        try:
            summary = run_suite(
                samples=args.samples,
                run_id=run_id,
                target_size=args.target_size,
                device=args.device,
                repeats=args.repeats,
                model_dir=args.model_dir,
                library_dir=args.library_dir,
                output_root=args.output_root,
            )
        except Exception as exc:
            print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        if args.contact_sheet:
            try:
                out = Path(summary["run_dir"]) / "contact_sheet.png"
                make_contact_sheet(Path(summary["run_dir"]), out)
            except Exception as exc:
                print(f"WARN: contact sheet failed: {exc}", file=sys.stderr)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
