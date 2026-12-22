"""AG-02F local planar/material alignment & moving-foreground exclusion validation package."""

from pathlib import Path

AG02F_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = AG02F_ROOT.parents[5]
C04I_DATA = REPO_ROOT / "experiments" / "C04I" / "data"
C04M_DATA = REPO_ROOT / "experiments" / "C04M" / "data"
C04N_ROOT = REPO_ROOT / "experiments" / "C04N"
C04N_DATA = C04N_ROOT / "data"
C04O_ROOT = REPO_ROOT / "experiments" / "C04O"
C04O_DATA = C04O_ROOT / "data"
AG02E_ROOT = AG02F_ROOT.parent / "AG02E"
