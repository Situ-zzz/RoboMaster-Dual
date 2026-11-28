"""Read-only USB serial discovery; no probing packets are sent."""

from dataclasses import dataclass, asdict
import os
import platform
from pathlib import Path
from serial.tools import list_ports

REMOTE_IDS = frozenset({(0xFFF0, 0x0008)})
VT13_IDS = frozenset({(0x2CA3, 0x1020)})


@dataclass(frozen=True)
class Device:
    path: str
    description: str
    vid: int | None = None
    pid: int | None = None
    serial_number: str | None = None

    @property
    def recognized(self) -> bool:
        return self.profile is not None

    @property
    def profile(self) -> str | None:
        if (self.vid, self.pid) in REMOTE_IDS:
            return "dt07"
        if (self.vid, self.pid) in VT13_IDS:
            return "vt13"
        return None

    @property
    def usb_id(self) -> str:
        return f"{self.vid:04x}:{self.pid:04x}" if self.vid is not None and self.pid is not None else "unknown"

    def to_dict(self) -> dict:
        return {**asdict(self), "recognized": self.recognized, "usb_id": self.usb_id,
                "profile": self.profile}


def discover() -> list[Device]:
    devices = [Device(p.device, p.description, p.vid, p.pid, p.serial_number)
               for p in list_ports.comports()]
    return sorted(devices, key=lambda p: (not p.recognized, p.path))


def resolve_port(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    matches = [p for p in discover() if p.recognized]
    if len(matches) == 1:
        return matches[0].path
    if len(matches) > 1:
        raise ValueError("检测到多个遥控器，请选择设备或使用 --port 指定串口")
    raise ValueError("没有找到已知遥控器串口；检查 USB 数据线、开机状态和串口权限")


def diagnose() -> dict:
    groups = []
    if hasattr(os, "getgroups"):
        import grp
        groups = [grp.getgrgid(g).gr_name for g in os.getgroups()]
    usb_devices = []
    usb_root = Path("/sys/bus/usb/devices")
    if platform.system() == "Linux" and usb_root.is_dir():
        for entry in usb_root.iterdir():
            try:
                vid = int((entry / "idVendor").read_text().strip(), 16)
                pid = int((entry / "idProduct").read_text().strip(), 16)
                if (vid, pid) not in REMOTE_IDS | VT13_IDS:
                    continue
                drivers = []
                for interface in usb_root.glob(entry.name + ":*"):
                    link = interface / "driver"
                    if link.exists():
                        drivers.append(link.resolve().name)
                usb_devices.append({"sysfs": entry.name, "usb_id": f"{vid:04x}:{pid:04x}",
                                    "drivers": sorted(set(drivers))})
            except (OSError, ValueError):
                continue
    return {
        "system": platform.platform(), "python": platform.python_version(),
        "display": os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"),
        "session_type": os.environ.get("XDG_SESSION_TYPE"),
        "groups": groups, "devices": [d.to_dict() for d in discover()],
        "remote_usb_devices": usb_devices,
        "video": _video_diagnose(),
    }


def _video_diagnose() -> dict:
    result = {}
    try:
        import av
        result["decoder_version"] = av.__version__
        result["hevc_decoder_available"] = "hevc" in av.codecs_available
    except ImportError:
        result["decoder_error"] = "PyAV 未安装；重新运行 install-ubuntu.sh"
    try:
        from .video import discover_video_devices
        from .usb_backend import backend_diagnostics
        result["usb_backend"] = backend_diagnostics()
        result["usb_devices"] = discover_video_devices()
    except Exception as error:
        result["usb_error"] = f"{type(error).__name__}: {error}"
    return result

# Legacy import compatibility.
RCN3_IDS = VT13_IDS
