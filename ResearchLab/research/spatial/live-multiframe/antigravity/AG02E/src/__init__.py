"""AG-02E isolated validation pipeline (zero imports from historical export scripts)."""

from pathlib import Path

AG02E_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = AG02E_ROOT.parents[5]
C04I_DATA = REPO_ROOT / "experiments" / "C04I" / "data"
C04M_DATA = REPO_ROOT / "experiments" / "C04M" / "data"
C04N_DATA = REPO_ROOT / "experiments" / "C04N" / "data"
