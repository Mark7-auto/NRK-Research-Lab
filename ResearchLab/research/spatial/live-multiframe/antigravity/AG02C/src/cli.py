"""CLI entrypoint for AG-02C."""

from __future__ import annotations

import argparse
from pathlib import Path

from . import AG02C_ROOT
from .pipeline_abc import run_all


def main() -> None:
    parser = argparse.ArgumentParser(description="AG-02C A/B/C Controlled Verification Pipeline")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234"),
    )
    parser.add_argument("--config", type=Path, default=AG02C_ROOT / "config_ag02c_frozen.json")
    parser.add_argument("--out-root", type=Path, default=AG02C_ROOT)
    args = parser.parse_args()
    run_all(args.data_dir, args.config, args.out_root)


if __name__ == "__main__":
    main()
