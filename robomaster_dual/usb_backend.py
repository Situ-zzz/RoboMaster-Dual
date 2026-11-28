"""Load Windows USB libraries from this application, without driver changes."""
import os
from pathlib import Path
import sys


def _library_path(name: str) -> str | None:
    if getattr(sys, "frozen", False):
        roots = (Path(sys._MEIPASS), Path(sys.executable).parent)
    else:
        roots = (Path(__file__).resolve().parent.parent / "packaging/windows/vendor",)
    for root in roots:
        candidate = root / name
        if candidate.is_file():
            return str(candidate)
    if name == "libusb-1.0.dll":
        try:
            import libusb_package
            path = libusb_package.get_library_path()
            return str(path) if path else None
        except ImportError:
            pass
    return None


def windows_backends() -> list[tuple[str, object]]:
    import usb.backend.libusb0
    import usb.backend.libusb1
    choice = (os.environ.get("VT13_USB_BACKEND") or os.environ.get("RCN3_USB_BACKEND", "auto")).lower()
    if choice not in ("auto", "libusb0", "libusb1"):
        raise ValueError("VT13_USB_BACKEND 须为 auto、libusb0 或 libusb1")
    result = []
    for name, filename, module in (("libusb0", "libusb0.dll", usb.backend.libusb0),
                                    ("libusb1", "libusb-1.0.dll", usb.backend.libusb1)):
        if choice not in ("auto", name):
            continue
        path = _library_path(filename)
        if path:
            backend = module.get_backend(find_library=lambda candidate, path=path: path)
            if backend is not None:
                result.append((name, backend))
    return result


def _libusb0_video_addresses() -> set[int]:
    """Map present libusb0 indices to the original driver's MI_00 identity.

    libusb0 exposes MI_00 and MI_01 as separate pseudo-devices with the same
    VID/PID. Their address is the LUsb0 index stored by the driver. Registry
    entries only filter current enumeration; old entries never create devices.
    """
    import winreg
    root_path = r"SYSTEM\CurrentControlSet\Control\DeviceClasses\{20343a29-6da1-4db8-8a3c-16e774057bf5}"
    result = set()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root_path) as root:
            index = 0
            while True:
                try:
                    name = winreg.EnumKey(root, index)
                except OSError:
                    break
                index += 1
                if "vid_2ca3&pid_1020&mi_00" not in name.lower():
                    continue
                try:
                    with winreg.OpenKey(root, name + r"\#\Device Parameters") as parameters:
                        value, kind = winreg.QueryValueEx(parameters, "LUsb0")
                        if kind == winreg.REG_DWORD:
                            result.add(int(value))
                except OSError:
                    continue
    except OSError:
        pass
    return result


def find_devices(vid: int, pid: int) -> list:
    import usb.core
    if sys.platform != "win32":
        return list(usb.core.find(find_all=True, idVendor=vid, idProduct=pid))
    backends = windows_backends()
    if not backends:
        raise RuntimeError("无法加载 USB 运行库；请完整解压 Windows 运行包并保留 _internal 文件夹")
    errors = []
    for name, backend in backends:
        try:
            devices = list(usb.core.find(find_all=True, idVendor=vid, idProduct=pid, backend=backend))
            if name == "libusb0" and devices and (vid, pid) == (0x2CA3, 0x1020):
                addresses = _libusb0_video_addresses()
                devices = [device for device in devices if device.address in addresses]
                if not devices:
                    errors.append("libusb0: 无法将当前设备映射到 MI_00 图传接口；请运行 Diagnose.cmd")
            if devices:
                return devices
        except usb.core.USBError as error:
            errors.append(f"{name}: {error}")
    if errors and len(errors) == len(backends):
        raise RuntimeError("USB 枚举失败：" + "; ".join(errors))
    return []


def backend_diagnostics() -> dict:
    if sys.platform != "win32":
        return {"selection": "system libusb"}
    return {"selection": os.environ.get("VT13_USB_BACKEND") or os.environ.get("RCN3_USB_BACKEND", "auto"),
            "available": [name for name, backend in windows_backends()],
            "libusb0_video_interface_indices": sorted(_libusb0_video_addresses())}
