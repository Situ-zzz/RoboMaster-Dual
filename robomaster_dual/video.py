"""VT13/RoboMaster USB HEVC reception, isolated from the Qt input loop.

USB parameters come from the supplied client's RC150USBThread. This module
never writes USB bulk data or detaches a kernel driver. A decoded frame's
captured_at is the host decode time, not a camera capture timestamp.
"""

from dataclasses import dataclass, replace
import math
import os
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Callable

VIDEO_VID = 0x2CA3
VIDEO_PID = 0x1020
VIDEO_INTERFACE = 0
VIDEO_ENDPOINT = 0x81
READ_BYTES = 10240
MAX_PARSER_BUFFER = 4 * 1024 * 1024
DECODE_MODES = ("auto", "software", "fast", "hardware")
_HW_FALLBACK_MESSAGE = "硬件解码不可用，已自动回退软件解码"
_FILE_DEMO_MESSAGE = "离线 HEVC 文件演示；未连接图传设备"


def _optimal_cpu_threads() -> int:
    """Use enough CPU threads for smooth 1080p60 HEVC without starving Qt/input."""
    cores = os.cpu_count() or 4
    if cores <= 2:
        return cores
    return min(6, max(2, cores // 2))


@dataclass(frozen=True)
class VideoOptions:
    bus: int | None = None
    address: int | None = None
    source_file: str | None = None
    max_size: tuple[int, int] | None = (960, 540)
    file_fps: float = 30.0
    file_loop: bool = True
    decode_mode: str = "auto"
    target_fps: int | None = None


@dataclass(frozen=True)
class VideoFrame:
    rgb: bytes
    width: int
    height: int
    seq: int
    captured_at: float


@dataclass(frozen=True)
class VideoStatus:
    phase: str = "disconnected"
    error: str = ""
    source: str = "USB 2ca3:1020"
    bytes_received: int = 0
    frames_decoded: int = 0
    last_frame: float = 0.0
    resyncs: int = 0
    decode_errors: int = 0
    message: str = ""
    source_width: int = 0
    source_height: int = 0
    decode_mode: str = "auto"
    decode_backend: str = "software"
    decode_fallback: bool = False


def discover_video_devices() -> list[dict]:
    """Only enumerate the exact original-client USB ID; do not probe endpoints."""
    try:
        import usb.core
    except ImportError as error:
        raise RuntimeError("缺少 pyusb；请重新运行 install-ubuntu.sh") from error
    from .usb_backend import find_devices
    devices = find_devices(VIDEO_VID, VIDEO_PID)
    return sorted(({"bus": device.bus, "address": device.address,
                    "usb_id": "2ca3:1020"} for device in devices),
                  key=lambda item: (item["bus"] or 0, item["address"] or 0))


class UsbVideoSource:
    def __init__(self, device, util, timeout_error):
        self.device, self._util, self._timeout_error = device, util, timeout_error
        self._closed = False

    def read(self) -> bytes:
        try:
            return bytes(self.device.read(VIDEO_ENDPOINT, READ_BYTES, timeout=100))
        except self._timeout_error:
            return b""

    def close(self):
        if not self._closed:
            self._closed = True
            try:
                self._util.release_interface(self.device, VIDEO_INTERFACE)
            finally:
                self._util.dispose_resources(self.device)


def open_usb_source(options: VideoOptions) -> UsbVideoSource:
    try:
        import usb.core
        import usb.util
    except ImportError as error:
        raise RuntimeError("缺少 pyusb；请重新运行 install-ubuntu.sh") from error
    from .usb_backend import find_devices
    matches = find_devices(VIDEO_VID, VIDEO_PID)
    matches = [d for d in matches if (options.bus is None or d.bus == options.bus)
               and (options.address is None or d.address == options.address)]
    if not matches:
        raise RuntimeError("未找到 2ca3:1020 图传 USB 设备；检查遥控器开机、数据线和所用 USB 接口")
    if len(matches) > 1:
        raise RuntimeError("检测到多个图传 USB 设备；请用 --usb-bus BUS --usb-address ADDRESS 指定一个")
    device = matches[0]
    claimed = False
    try:
        try:
            active = device.get_active_configuration()
        except usb.core.USBError as error:
            # PyUSB 1.3.1 raises this specific errno-less error for config 0.
            if getattr(error, "strerror", str(error)) != "Configuration not set":
                raise
            active = None
        if active is None or active.bConfigurationValue != 1:
            device.set_configuration(1)
            active = device.get_active_configuration()
        try:
            bound = device.is_kernel_driver_active(VIDEO_INTERFACE)
        except NotImplementedError:
            bound = False
        if bound:
            raise RuntimeError("图传 USB 接口 0 已绑定内核驱动；请先检查占用，程序不会自动分离驱动")
        endpoint = next((ep for ep in active[(VIDEO_INTERFACE, 0)]
                         if ep.bEndpointAddress == VIDEO_ENDPOINT and ep.bmAttributes & 3 == 2), None)
        if endpoint is None:
            raise RuntimeError("该设备接口 0 没有预期的 Bulk IN 0x81；USB 描述符与原客户端不一致")
        usb.util.claim_interface(device, VIDEO_INTERFACE)
        claimed = True
        return UsbVideoSource(device, usb.util, usb.core.USBTimeoutError)
    except Exception as error:
        if claimed:
            usb.util.release_interface(device, VIDEO_INTERFACE)
        usb.util.dispose_resources(device)
        if getattr(error, "errno", None) in (1, 13):
            hint = "请关闭原客户端并确认图传接口的 USB 驱动已安装" if sys.platform == "win32" else "请运行安装脚本添加 udev 规则，再重新插拔遥控器"
            raise RuntimeError("无权读取图传 USB；" + hint) from error
        raise


def _platform_hw_candidates() -> tuple[str, ...]:
    if sys.platform == "win32":
        return ("d3d11va", "dxva2", "cuda", "qsv")
    if sys.platform.startswith("linux"):
        return ("vaapi", "cuda", "qsv", "vulkan")
    return ("videotoolbox",)


def available_hw_decoders() -> list[str]:
    """Return platform-ordered hardware decoders available in PyAV/FFmpeg."""
    try:
        from av.codec.hwaccel import hwdevices_available
        available = set(hwdevices_available())
    except Exception:
        return []
    return [device for device in _platform_hw_candidates() if device in available]


def _import_av():
    try:
        import av
    except ImportError as error:
        raise RuntimeError("缺少 PyAV 视频解码器；请重新运行 install-ubuntu.sh") from error
    return av


def _hwaccel_class():
    try:
        from av.codec.hwaccel import HWAccel
    except Exception:
        return None
    return HWAccel


def _validate_decode_mode(decode_mode):
    if not isinstance(decode_mode, str) or decode_mode not in DECODE_MODES:
        raise ValueError(f"视频解码模式须为 {', '.join(DECODE_MODES)} 之一")


def _configure_cpu_context(av, codec, *, fast: bool = False):
    threads = _optimal_cpu_threads()
    codec.thread_count = threads
    codec.thread_type = "AUTO" if fast else "SLICE"
    try:
        if not fast:
            codec.flags |= av.codec.context.Flags.low_delay
        codec.flags2 |= av.codec.context.Flags2.fast
    except Exception:
        pass
    return codec


def _cpu_decoder(av, *, fast: bool = False):
    codec = av.CodecContext.create("hevc", "r")
    return _configure_cpu_context(av, codec, fast=fast)


def _auto_prefers_cpu() -> bool:
    """PyAV HWAccel requires synchronous GPU->CPU readback; multi-core CPU is 2-5x faster on >=4-core hosts."""
    return (os.cpu_count() or 1) >= 4


def _create_decoder(decode_mode: str = "auto", *, exclude_devices: set[str] | None = None):
    """Create a PyAV HEVC decoder and return (codec, backend_name, is_fallback)."""
    _validate_decode_mode(decode_mode)
    av = _import_av()
    if decode_mode == "software":
        return _cpu_decoder(av, fast=False), "software", False
    if decode_mode == "fast":
        return _cpu_decoder(av, fast=True), "software_fast", False
    if decode_mode == "auto" and _auto_prefers_cpu():
        return _cpu_decoder(av, fast=False), "software", False
    excluded = set(exclude_devices) if exclude_devices else set()
    hwaccel_cls = _hwaccel_class()
    if hwaccel_cls is not None:
        for device in available_hw_decoders():
            if device in excluded:
                continue
            try:
                hw = hwaccel_cls(device_type=device, allow_software_fallback=False)
                codec = av.CodecContext.create("hevc", "r", hwaccel=hw)
                return codec, device, False
            except Exception:
                continue
    return _cpu_decoder(av, fast=False), "software", decode_mode == "hardware"


def _decoder(decode_mode: str = "software", preferred_device: str | None = None):
    _validate_decode_mode(decode_mode)
    av = _import_av()
    if decode_mode == "software":
        return _cpu_decoder(av, fast=False)
    if decode_mode == "fast":
        return _cpu_decoder(av, fast=True)
    if preferred_device:
        hwaccel_cls = _hwaccel_class()
        if hwaccel_cls is not None:
            try:
                hw = hwaccel_cls(device_type=preferred_device, allow_software_fallback=False)
                return av.CodecContext.create("hevc", "r", hwaccel=hw)
            except Exception:
                pass
        codec, _, _ = _create_decoder(decode_mode, exclude_devices={preferred_device})
        return codec
    codec, _, _ = _create_decoder(decode_mode)
    return codec


def _open_file_container(av, path: Path, decode_mode: str, *, exclude_devices: set[str] | None = None):
    """Open an HEVC file with optional PyAV hardware acceleration."""
    excluded = set(exclude_devices) if exclude_devices else set()
    try_hw = decode_mode == "hardware" or (decode_mode == "auto" and not _auto_prefers_cpu())
    if try_hw:
        hwaccel_cls = _hwaccel_class()
        if hwaccel_cls is not None:
            for device in available_hw_decoders():
                if device in excluded:
                    continue
                stream = path.open("rb")
                container = None
                try:
                    hw = hwaccel_cls(device_type=device, allow_software_fallback=False)
                    container = av.open(stream, format="hevc", mode="r", hwaccel=hw)
                    video = container.streams.video[0]
                    if getattr(video.codec_context, "is_hwaccel", True) is False:
                        container.close()
                        stream.close()
                        continue
                    return stream, container, device, False
                except Exception:
                    if container is not None:
                        try:
                            container.close()
                        except Exception:
                            pass
                    stream.close()
    stream = path.open("rb")
    try:
        container = av.open(stream, format="hevc", mode="r")
    except Exception:
        stream.close()
        raise
    backend = "software_fast" if decode_mode == "fast" else "software"
    return stream, container, backend, decode_mode == "hardware"


class VideoReceiver:
    def __init__(self, options: VideoOptions = VideoOptions(),
                 request_keyframe: Callable | None = None,
                 source_factory: Callable | None = None,
                 decoder_factory: Callable | None = None):
        self._validate_display_size(options.max_size)
        _validate_decode_mode(options.decode_mode)
        if not math.isfinite(options.file_fps) or not 1 <= options.file_fps <= 120:
            raise ValueError("离线视频帧率须在 1–120 Hz")
        if options.target_fps is not None and (
                isinstance(options.target_fps, bool)
                or not isinstance(options.target_fps, int)
                or not 1 <= options.target_fps <= 120):
            raise ValueError("目标显示帧率须为 1–120 整数，或 None")
        for value in (options.bus, options.address):
            if value is not None and (not isinstance(value, int) or not 0 <= value <= 255):
                raise ValueError("USB BUS/ADDRESS 须在 0–255；libusb-win32 的 BUS 可以为 0")
        self.options = options
        self._request_keyframe = request_keyframe
        self._source_factory = source_factory or (lambda: open_usb_source(options))
        self._custom_decoder_factory = decoder_factory
        self._decoder_factory = decoder_factory or _decoder
        self._lock = threading.Lock()
        source = "file:" + str(options.source_file) if options.source_file else "USB 2ca3:1020"
        self._status = VideoStatus(source=source, decode_mode=options.decode_mode)
        self._latest: VideoFrame | None = None
        self._stop = threading.Event()
        self._reset = threading.Event()
        self._reader_done = threading.Event()
        self._reader_error = ""
        self._queue = queue.Queue(maxsize=32)
        self._thread: threading.Thread | None = None
        self._reader_thread: threading.Thread | None = None
        self._last_keyframe_request = 0.0
        self._failed_hw_devices: set[str] = set()
        self._mode_change = False
        self._reformatter = None
        self._last_publish_at = 0.0

    @staticmethod
    def _validate_display_size(max_size):
        if max_size is not None and (len(max_size) != 2 or
                any(not isinstance(n, int) or n < 1 or n > 1920 for n in max_size)):
            raise ValueError("视频显示尺寸须为 1–1920 像素，或 None 表示原始尺寸")

    def set_display_size(self, max_size: tuple[int, int] | None):
        """Apply local RGB sizing to subsequent frames without restarting USB."""
        self._validate_display_size(max_size)
        with self._lock:
            self.options = replace(self.options, max_size=max_size)

    def set_target_fps(self, target_fps: int | None):
        """Throttle RGB color conversion to match display cadence when not recording."""
        if target_fps is not None and (
                isinstance(target_fps, bool) or not isinstance(target_fps, int) or not 1 <= target_fps <= 120):
            raise ValueError("目标显示帧率须为 1–120 整数，或 None")
        with self._lock:
            self.options = replace(self.options, target_fps=target_fps)

    def set_decode_mode(self, decode_mode: str):
        """Switch HEVC decode mode live without restarting USB reception."""
        _validate_decode_mode(decode_mode)
        with self._lock:
            self.options = replace(self.options, decode_mode=decode_mode)
            self._failed_hw_devices.clear()
            self._status = replace(self._status, decode_mode=decode_mode)
            self._mode_change = True
            self._reset.set()

    @property
    def status(self) -> VideoStatus:
        with self._lock:
            return self._status

    @property
    def latest_frame(self) -> VideoFrame | None:
        with self._lock:
            return self._latest

    @property
    def alive(self) -> bool:
        return any(t is not None and t.is_alive() for t in (self._thread, self._reader_thread))

    def _set(self, **values):
        with self._lock:
            self._status = replace(self._status, **values)

    def start(self):
        if self._thread is not None:
            raise RuntimeError("VideoReceiver instances cannot be restarted")
        self._set(phase="opening")
        self._thread = threading.Thread(target=self._run, name="vt13-video-decode", daemon=True)
        self._thread.start()

    def request_stop(self):
        self._stop.set()

    def join(self, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + max(0, timeout)
        for thread in (self._thread, self._reader_thread):
            if thread is not None:
                thread.join(max(0, deadline - time.monotonic()))
        return not self.alive

    def _request_iframe(self):
        now = time.monotonic()
        if self._request_keyframe and now - self._last_keyframe_request >= 1.0:
            self._last_keyframe_request = now
            status = self.status
            if status.phase == "streaming" and now - status.last_frame > 2:
                # Give the UI a new recovery generation: cancel the reset only
                # after a fresh decoded frame, not against the frozen picture.
                self._set(phase="waiting", resyncs=status.resyncs + 1,
                          message="画面超时，正在请求新的 I 帧")
            try:
                self._request_keyframe()
            except Exception as error:
                self._set(message=f"请求 I 帧失败：{error}")

    def _drain(self):
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def _read(self, source):
        try:
            while not self._stop.is_set():
                data = source.read()
                if not data:
                    continue
                self._set(bytes_received=self.status.bytes_received + len(data))
                try:
                    self._queue.put_nowait((time.monotonic(), data))
                except queue.Full:
                    # Dropping compressed bytes requires decoder resynchronization.
                    self._reset.set()
                    self._drain()
                    self._queue.put_nowait((time.monotonic(), data))
        except Exception as error:
            if not self._stop.is_set():
                self._reader_error = f"{type(error).__name__}: {error}"
        finally:
            try:
                source.close()
            except Exception as error:
                if not self._stop.is_set():
                    self._reader_error = f"关闭视频 USB 失败：{error}"
            self._reader_done.set()

    def _reformat_rgb24(self, frame, width: int, height: int):
        # Reuse a single SwsContext with FAST_BILINEAR for real PyAV frames.
        if type(frame).__module__.startswith("av."):
            if self._reformatter is None:
                from av.video.reformatter import VideoReformatter
                self._reformatter = VideoReformatter()
            return self._reformatter.reformat(
                frame, width=width, height=height, format="rgb24", interpolation="FAST_BILINEAR",
            )
        return frame.reformat(width=width, height=height, format="rgb24")

    def _publish(self, frame, decoded_count=1):
        with self._lock:
            max_size = self.options.max_size
        ratio = min(1.0, max_size[0] / frame.width,
                    max_size[1] / frame.height) if max_size else 1.0
        width, height = max(1, int(frame.width * ratio)), max(1, int(frame.height * ratio))
        rgb = self._reformat_rgb24(frame, width, height)
        plane = rgb.planes[0]
        stride, row = plane.line_size, width * 3
        if stride < row:
            raise RuntimeError("视频 RGB 平面长度异常")
        if stride == row:
            raw = bytes(plane)
            if len(raw) < row * height:
                raise RuntimeError("视频 RGB 平面长度异常")
            pixels = raw if len(raw) == row * height else raw[:row * height]
        else:
            raw = bytes(plane)
            if len(raw) < stride * height:
                raise RuntimeError("视频 RGB 平面长度异常")
            mv = memoryview(raw)
            pixels = b"".join(mv[y * stride:y * stride + row] for y in range(height))
            mv.release()
        now = time.monotonic()
        self._last_publish_at = now
        with self._lock:
            count = self._status.frames_decoded + decoded_count
            self._latest = VideoFrame(pixels, width, height, count, now)
            if self.options.source_file:
                message = self._status.message
            elif self._status.decode_fallback:
                message = _HW_FALLBACK_MESSAGE
            else:
                message = ""
            self._status = replace(self._status, phase="streaming", frames_decoded=count,
                                   last_frame=now, error="",
                                   source_width=frame.width, source_height=frame.height,
                                   message=message)

    def _open_usb_decoder(self):
        with self._lock:
            self._reset.clear()
            mode_changed = self._mode_change
            self._mode_change = False
            mode = self.options.decode_mode
            excluded = set(self._failed_hw_devices)
        if self._custom_decoder_factory is not None:
            codec = self._custom_decoder_factory()
            backend = "software" if mode == "software" else ("software_fast" if mode == "fast" else "custom")
            return codec, mode, backend, False, mode_changed
        codec, backend, fallback = _create_decoder(mode, exclude_devices=excluded)
        return codec, mode, backend, fallback, mode_changed

    def _run_usb(self):
        codec, mode, backend, fallback, _ = self._open_usb_decoder()  # Fail before touching USB if decoding is unavailable.
        self._set(decode_mode=mode, decode_backend=backend, decode_fallback=fallback)
        source = self._source_factory()
        self._set(phase="waiting", message=_HW_FALLBACK_MESSAGE if fallback else "")
        self._reader_thread = threading.Thread(target=self._read, args=(source,),
                                                name="vt13-video-usb", daemon=True)
        try:
            self._reader_thread.start()
        except Exception:
            self._reader_thread = None
            source.close()
            raise
        self._request_iframe()
        pending_bytes = 0
        deferred_frame = None
        deferred_count = 0
        while not self._stop.is_set():
            if self._reader_error:
                raise RuntimeError(self._reader_error)
            status = self.status
            if not status.last_frame or time.monotonic() - status.last_frame > 2:
                # P/B frames may arrive continuously before an independently
                # decodable picture. Recovery must not depend on an idle queue.
                self._request_iframe()
            if self._reset.is_set():
                codec, mode, backend, fallback, mode_changed = self._open_usb_decoder()
                pending_bytes = 0
                deferred_frame = None
                deferred_count = 0
                if fallback:
                    message = _HW_FALLBACK_MESSAGE
                elif mode_changed:
                    message = "已切换视频解码模式，正在等待新的 I 帧"
                else:
                    message = "视频处理落后，已丢弃积压并等待新的 I 帧"
                self._set(phase="waiting", resyncs=self.status.resyncs + 1,
                          decode_mode=mode, decode_backend=backend,
                          decode_fallback=fallback, message=message)
                self._request_iframe()
            wait_timeout = 0.015 if deferred_frame is not None else 0.1
            try:
                received_at, data = self._queue.get(timeout=wait_timeout)
            except queue.Empty:
                if deferred_frame is not None:
                    self._publish(deferred_frame, deferred_count)
                    deferred_frame = None
                    deferred_count = 0
                if self._reader_done.is_set():
                    break
                if not self.status.last_frame or time.monotonic() - self.status.last_frame > 2:
                    self._request_iframe()
                continue
            if time.monotonic() - received_at > 0.5:
                self._reset.set()
                self._drain()
                deferred_frame = None
                deferred_count = 0
                continue
            # Coalesce immediately available burst chunks so swscale runs only once on the latest frame.
            chunks = [data]
            for _ in range(15):
                try:
                    extra_at, extra = self._queue.get_nowait()
                except queue.Empty:
                    break
                if time.monotonic() - extra_at > 0.5:
                    self._reset.set()
                    self._drain()
                    chunks.clear()
                    deferred_frame = None
                    deferred_count = 0
                    break
                chunks.append(extra)
            if not chunks:
                continue
            try:
                latest, decoded_count = None, 0
                for chunk in chunks:
                    pending_bytes += len(chunk)
                    packets = codec.parse(chunk)
                    for packet in packets:
                        pending_bytes = 0
                        frames = codec.decode(packet)
                        if frames:
                            latest = frames[-1]
                            decoded_count += len(frames)
                if latest is not None:
                    if backend not in ("software", "software_fast", "custom") and getattr(codec, "is_hwaccel", True) is False:
                        backend = "software"
                        fallback = mode == "hardware"
                        update = {"decode_backend": backend, "decode_fallback": fallback}
                        if fallback:
                            update["message"] = _HW_FALLBACK_MESSAGE
                        self._set(**update)
                    with self._lock:
                        target_fps = self.options.target_fps
                    min_interval = (0.8 / target_fps) if target_fps else 0.0
                    now = time.monotonic()
                    if min_interval > 0.0 and self._last_publish_at > 0.0 and (now - self._last_publish_at) < min_interval:
                        # Skip redundant RGB conversion while waiting for next display slot; keep latest frame ready.
                        deferred_frame = latest
                        deferred_count += decoded_count
                    else:
                        self._publish(latest, decoded_count + deferred_count)
                        deferred_frame = None
                        deferred_count = 0
            except Exception:
                self._set(decode_errors=self.status.decode_errors + 1)
                deferred_frame = None
                deferred_count = 0
                if backend not in ("software", "software_fast", "custom"):
                    with self._lock:
                        self._failed_hw_devices.add(backend)
                self._reset.set()
            if pending_bytes > MAX_PARSER_BUFFER:
                self._reset.set()

    def _run_file(self):
        av = _import_av()
        path = Path(self.options.source_file).expanduser()
        self._set(phase="waiting", message=_FILE_DEMO_MESSAGE)
        deadline = time.monotonic()
        while not self._stop.is_set():
            with self._lock:
                self._reset.clear()
                self._mode_change = False
                mode = self.options.decode_mode
                excluded = set(self._failed_hw_devices)
            before = self.status.frames_decoded
            offset = self.status.bytes_received
            stream, container, backend, fallback = _open_file_container(
                av, path, mode, exclude_devices=excluded)
            self._set(decode_mode=mode, decode_backend=backend, decode_fallback=fallback,
                      message=_HW_FALLBACK_MESSAGE if fallback else _FILE_DEMO_MESSAGE)
            reopen = False
            try:
                if self._reset.is_set():
                    reopen = True
                else:
                    video = container.streams.video[0]
                    if backend in ("software", "software_fast"):
                        _configure_cpu_context(av, video.codec_context, fast=(backend == "software_fast"))
                    for frame in container.decode(video):
                        if self._stop.is_set():
                            return
                        if backend not in ("software", "software_fast") and getattr(video.codec_context, "is_hwaccel", True) is False:
                            backend = "software"
                            fallback = mode == "hardware"
                            self._set(decode_backend=backend, decode_fallback=fallback,
                                      message=_HW_FALLBACK_MESSAGE if fallback else _FILE_DEMO_MESSAGE)
                        self._set(bytes_received=offset + stream.tell())
                        self._publish(frame)
                        if self._reset.is_set():
                            reopen = True
                            break
                        deadline = max(deadline + 1.0 / self.options.file_fps, time.monotonic())
                        while not self._stop.is_set() and not self._reset.is_set():
                            remaining = deadline - time.monotonic()
                            if remaining <= 0:
                                break
                            if self._stop.wait(min(remaining, 0.02)):
                                return
                        if self._reset.is_set():
                            reopen = True
                            break
            except Exception:
                if backend not in ("software", "software_fast"):
                    self._set(decode_errors=self.status.decode_errors + 1)
                    with self._lock:
                        self._failed_hw_devices.add(backend)
                    reopen = True
                else:
                    raise
            finally:
                try:
                    container.close()
                finally:
                    stream.close()
            if reopen:
                deadline = time.monotonic()
                continue
            if self.status.frames_decoded == before:
                raise RuntimeError("该文件没有可解码的 HEVC 画面")
            if not self.options.file_loop:
                self._set(phase="eof")
                return

    def _run(self):
        failed = False
        try:
            if self.options.source_file:
                self._run_file()
            else:
                self._run_usb()
        except Exception as error:
            failed = True
            with self._lock:
                self._latest = None
            self._set(phase="error", error=f"{type(error).__name__}: {error}")
        finally:
            self._stop.set()
            if self._reader_thread:
                self._reader_thread.join(0.5)
            if self._reader_thread and self._reader_thread.is_alive():
                self._set(phase="error", error="视频 USB 读取线程未及时退出")
            elif not failed and self.status.phase != "eof":
                self._set(phase="disconnected")
