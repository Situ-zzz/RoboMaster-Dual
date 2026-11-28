"""Console entry for diagnostics, offline checks and automation."""
import os
import sys
for stream in (sys.stdout, sys.stderr):
    if stream is not None and hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")
from robomaster_dual.__main__ import main
raise SystemExit(main(["diagnose"] if len(sys.argv) == 1 else None))
