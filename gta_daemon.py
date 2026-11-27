"""Start GTA Studio without a console, writing errors to a local log."""
from pathlib import Path
import contextlib
import runpy
import sys
import traceback

root = Path(__file__).resolve().parent
logdir = root / "gta-data"
logdir.mkdir(exist_ok=True)
with open(logdir / "gta-studio.log", "a", encoding="utf-8", buffering=1) as logfile:
    with contextlib.redirect_stdout(logfile), contextlib.redirect_stderr(logfile):
        try:
            runpy.run_path(str(root / "gta_dashboard.py"), run_name="__main__")
        except Exception:
            traceback.print_exc()
            sys.exit(1)
