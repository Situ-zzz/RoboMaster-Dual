"""Create a launcher in the current desktop user's application menu."""
from pathlib import Path
from datetime import datetime
import os

root = Path(__file__).resolve().parent.parent
data = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")))
apps = data / "applications"
apps.mkdir(parents=True, exist_ok=True)

def exec_quote(path):
    value = str(path).replace("%", "%%")
    for character in ("\\", '"', "`", "$"):
        value = value.replace(character, "\\" + character)
    return '"' + value + '"'

entry = f"""[Desktop Entry]
Type=Application
Name=RoboMaster Dual
Comment=DT07 primary controls and VT13 video with automatic fallback
Comment[zh_CN]=DT07 优先控制与 VT13 图传、自动备用控制
Exec=bash {exec_quote(root / 'launch.sh')}
Icon={root / 'docs/robomaster-dual.png'}
Terminal=false
Categories=Utility;
StartupNotify=true
"""
(apps / "robomaster-dual.desktop").write_text(entry, encoding="utf-8")
# Preserve the old generated launcher as a backup rather than showing two apps.
legacy = apps / "dt07-linux.desktop"
if legacy.is_file():
    previous = legacy.read_text(encoding="utf-8")
    if ("Name=RoboMaster Dual USB\n" in previous
            and "Comment=DT07 primary controls and VT13 video with automatic fallback\n" in previous
            and "Exec=bash " in previous and "launch.sh" in previous):
        stamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
        legacy.rename(apps / (legacy.name + ".backup." + stamp))
print("已创建应用菜单入口：RoboMaster Dual")
