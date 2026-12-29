"""Read-only USB serial discovery; no probing packets are sent."""

from dataclasses import dataclass, asdict
import os
import platform
from pathlib import Path
import re
from serial.tools import list_ports

REMOTE_IDS = frozenset({(0xFFF0, 0x0008)})
VT13_IDS = frozenset({(0x2CA3, 0x1020)})

_LOCATION_IFACE_RE = re.compile(r":[^:\s]+\.(\d+)\b")
_MI_IFACE_RE = re.compile(r"\bMI_(\d{2})\b", re.IGNORECASE)


@dataclass(frozen=True)
class Device:
    path: str
    description: str
    vid: int | None = None
    pid: int | None = None
    serial_number: str | None = None
    location: str | None = None
    hwid: str | None = None
    interface: str | None = None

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
    def usb_interface_number(self) -> int | None:
        for text in (self.location, self.hwid):
            if not text:
                continue
            match = _LOCATION_IFACE_RE.search(text)
            if match:
                return int(match.group(1))
            match = _MI_IFACE_RE.search(text)
            if match:
                return int(match.group(1))
        return None

    @property
    def vt13_role(self) -> str | None:
        """Classify VT13 composite VCOM interfaces ('protocol' vs 'debug')."""
        if self.profile != "vt13":
            return None
        label = f"{self.description or ''} {self.interface or ''}".lower()
        if "protocol" in label:
            return "protocol"
        if "debug" in label:
            return "debug"
        iface = self.usb_interface_number
        if iface == 2:
            return "protocol"
        if iface in (1, 4):
            return "debug"
        return None

    @property
    def usb_id(self) -> str:
        return f"{self.vid:04x}:{self.pid:04x}" if self.vid is not None and self.pid is not None else "unknown"

    def to_dict(self) -> dict:
        return {
            **asdict(self),
            "recognized": self.recognized,
            "usb_id": self.usb_id,
            "profile": self.profile,
            "usb_interface": self.usb_interface_number,
            "vt13_role": self.vt13_role,
        }


def select_profile_devices(devices: list[Device], profile: str) -> list[Device]:
    """Return auto-selectable serial ports for a profile, preferring VT13 Protocol over Debug."""
    matches = [device for device in devices if device.profile == profile]
    if profile != "vt13" or not matches:
        return matches
    protocol_ports = [device for device in matches if device.vt13_role == "protocol"]
    if protocol_ports:
        return protocol_ports
    return [device for device in matches if device.vt13_role != "debug"]


def _device_sort_key(device: Device) -> tuple[bool, int, str]:
    role_rank = 0 if device.vt13_role == "protocol" else (2 if device.vt13_role == "debug" else 1)
    return (not device.recognized, role_rank, device.path)


def discover() -> list[Device]:
    devices = [
        Device(
            p.device,
            p.description,
            p.vid,
            p.pid,
            p.serial_number,
            getattr(p, "location", None),
            getattr(p, "hwid", None),
            getattr(p, "interface", None),
        )
        for p in list_ports.comports()
    ]
    return sorted(devices, key=_device_sort_key)


def resolve_port(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    all_devices = discover()
    matches = select_profile_devices(all_devices, "dt07") + select_profile_devices(all_devices, "vt13")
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
