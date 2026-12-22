"""Entry point for the bundled Windows ROM-local recompiler."""
import os
from pathlib import Path
import sys

TOOLS_ROOT = Path(os.environ.get("MW_RECOMP_ROOT", ".")).resolve()
if not (TOOLS_ROOT / "mwalk.zip").is_file():
    raise SystemExit("MW_RECOMP_ROOT must point to the MoonDancer source folder containing mwalk.zip.")
if not (TOOLS_ROOT / "src").is_dir():
    raise SystemExit("MW_RECOMP_ROOT must contain the MoonDancer src directory.")

import gen_recomp

gen_recomp.ROOT = TOOLS_ROOT
raise SystemExit(gen_recomp.main() or 0)
