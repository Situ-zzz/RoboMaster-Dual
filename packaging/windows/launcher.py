"""Windowed portable entry; capture startup faults in a user-readable log."""
import ctypes
from datetime import datetime
import faulthandler
import os
from pathlib import Path
import sys
import traceback

log_root = Path(os.environ.get("ROBOMASTER_LOG_DIR") or os.environ.get("RCN3_LOG_DIR") or
                str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RoboMasterDual/logs"))
log_root.mkdir(parents=True, exist_ok=True)
with (log_root / "client.log").open("a", encoding="utf-8", buffering=1) as log:
    sys.stdout = sys.stderr = log
    faulthandler.enable(file=log)
    from robomaster_dual import __version__
    print("\nStartup:", datetime.now().isoformat(), "version", __version__, "Windows x64")
    try:
        from robomaster_dual.__main__ import main
        code = main()
    except BaseException as error:
        if isinstance(error, SystemExit):
            code = error.code or 0
        else:
            traceback.print_exc()
            code = 2
    if code:
        ctypes.windll.user32.MessageBoxW(None,
            f"程序未能正常退出。请查看日志：\n{log_root / 'client.log'}",
            "RoboMaster Dual", 0x10)
    print("Exit:", code)
    faulthandler.disable()
raise SystemExit(code)
