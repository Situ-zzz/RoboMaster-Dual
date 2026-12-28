# -*- mode: python ; coding: utf-8 -*-
"""Two Windows entry points sharing one portable dependency directory."""
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

windows_dir = Path(SPECPATH).resolve()
project_dir = windows_dir.parent.parent
vendor_dir = windows_dir / "vendor"
vendor_dlls = sorted(vendor_dir.glob("*.dll"))
if not vendor_dlls:
    raise SystemExit("Missing vendor USB DLLs: place the official x64 DLLs in packaging/windows/vendor")

# The standard av hook preserves the av.libs directory from Windows wheels.
# Import all extension modules: some are selected dynamically by codecs.
hidden = sorted(set(collect_submodules("av") + [
    "usb.backend.libusb0", "usb.backend.libusb1", "usb.backend.openusb",
    "serial.serialwin32", "serial.tools.list_ports_windows",
    "serial.urlhandler.protocol_loop", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtSvg",
]))
metadata = []
for package in ("av", "PySide6-Essentials", "shiboken6", "pyusb", "pyserial"):
    metadata += copy_metadata(package)
vendor_licenses = [(str(p), "licenses/usb")
                   for p in sorted(vendor_dir.iterdir())
                   if p.is_file() and p.suffix.lower() in (".txt", ".md", ".license", ".json", ".zip", ".gz")]
common = dict(
    pathex=[str(project_dir)],
    binaries=[(str(p), ".") for p in vendor_dlls],
    datas=metadata + vendor_licenses + [(str(project_dir / "robomaster_dual/qml"), "robomaster_dual/qml")],
    hiddenimports=hidden,
    hookspath=[str(windows_dir / "hooks")],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "_pytest", "matplotlib", "pygame", "PySide6.QtWebEngineCore", "PySide6.QtMultimedia"],
    noarchive=False,
    optimize=0,
)

gui_analysis = Analysis([str(windows_dir / "launcher.py")], **common)
cli_analysis = Analysis([str(windows_dir / "tools_launcher.py")], **common)
gui_pyz = PYZ(gui_analysis.pure)
cli_pyz = PYZ(cli_analysis.pure)

exe_common = dict(
    exclude_binaries=True,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    disable_windowed_traceback=False,
    contents_directory="_internal",
    icon=str(windows_dir / "robomaster-dual.ico"),
    version=str(windows_dir / "version_info.txt"),
    manifest=str(windows_dir / "app.manifest"),
)
gui = EXE(gui_pyz, gui_analysis.scripts, [], name="RoboMaster-Dual",
          console=False, **exe_common)
cli = EXE(cli_pyz, cli_analysis.scripts, [], name="RoboMaster-Tools",
          console=True, **exe_common)
COLLECT(gui, cli,
        gui_analysis.binaries, cli_analysis.binaries,
        gui_analysis.datas, cli_analysis.datas,
        strip=False, upx=False, name="RoboMaster-Dual-Windows-x64")
