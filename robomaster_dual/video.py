"""VT13/RoboMaster USB HEVC reception, isolated from the Qt input loop.

USB parameters come from the supplied client's RC150USBThread. This module
never writes USB bulk data or detaches a kernel driver. A decoded frame's
captured_at is the host decode time, not a camera capture timestamp.
"""

from dataclasses import dataclass, replace
import math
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


@dataclass(frozen=True)
class VideoOptions:
    bus: int | None = None
    address: int | None = None
    source_file: str | None = None
    max_size: tuple[int, int] | None = (960, 540)
    file_fps: float = 30.0
    file_loop: bool = True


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


def _decoder():
    try:
        import av
    except ImportError as error:
        raise RuntimeError("缺少 PyAV 视频解码器；请重新运行 install-ubuntu.sh") from error
    codec = av.CodecContext.create("hevc", "r")
    codec.thread_count = 1
    codec.thread_type = "SLICE"
    return codec


class VideoReceiver:
    def __init__(self, options: VideoOptions = VideoOptions(),
                 request_keyframe: Callable | None = None,
                 source_factory: Callable | None = None,
                 decoder_factory: Callable | None = None):
        self._validate_display_size(options.max_size)
        if not math.isfinite(options.file_fps) or not 1 <= options.file_fps <= 120:
            raise ValueError("离线视频帧率须在 1–120 Hz")
        for value in (options.bus, options.address):
            if value is not None and (not isinstance(value, int) or not 0 <= value <= 255):
                raise ValueError("USB BUS/ADDRESS 须在 0–255；libusb-win32 的 BUS 可以为 0")
        self.options = options
        self._request_keyframe = request_keyframe
        self._source_factory = source_factory or (lambda: open_usb_source(options))
        self._decoder_factory = decoder_factory or _decoder
        self._lock = threading.Lock()
        source = "file:" + str(options.source_file) if options.source_file else "USB 2ca3:1020"
        self._status = VideoStatus(source=source)
        self._latest: VideoFrame | None = None
        self._stop = threading.Event()
        self._reset = threading.Event()
        self._reader_done = threading.Event()
        self._reader_error = ""
        self._queue = queue.Queue(maxsize=32)
        self._thread: threading.Thread | None = None
        self._reader_thread: threading.Thread | None = None
        self._last_keyframe_request = 0.0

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

    def _publish(self, frame, decoded_count=1):
        with self._lock:
            max_size = self.options.max_size
        ratio = min(1.0, max_size[0] / frame.width,
                    max_size[1] / frame.height) if max_size else 1.0
        width, height = max(1, int(frame.width * ratio)), max(1, int(frame.height * ratio))
        rgb = frame.reformat(width=width, height=height, format="rgb24")
        plane = rgb.planes[0]
        raw = bytes(plane)
        stride, row = plane.line_size, width * 3
        if stride < row or len(raw) < stride * height:
            raise RuntimeError("视频 RGB 平面长度异常")
        pixels = raw[:row * height] if stride == row else b"".join(
            memoryview(raw)[y * stride:y * stride + row] for y in range(height))
        now = time.monotonic()
        with self._lock:
            count = self._status.frames_decoded + decoded_count
            self._latest = VideoFrame(pixels, width, height, count, now)
            self._status = replace(self._status, phase="streaming", frames_decoded=count,
                                   last_frame=now, error="",
                                   source_width=frame.width, source_height=frame.height,
                                   message=self._status.message if self.options.source_file else "")

    def _run_usb(self):
        codec = self._decoder_factory()  # Fail before touching USB if decoding is unavailable.
        source = self._source_factory()
        self._set(phase="waiting")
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
        while not self._stop.is_set():
            if self._reader_error:
                raise RuntimeError(self._reader_error)
            status = self.status
            if not status.last_frame or time.monotonic() - status.last_frame > 2:
                # P/B frames may arrive continuously before an independently
                # decodable picture. Recovery must not depend on an idle queue.
                self._request_iframe()
            if self._reset.is_set():
                self._reset.clear()
                codec = self._decoder_factory()
                pending_bytes = 0
                self._set(phase="waiting", resyncs=self.status.resyncs + 1,
                          message="视频处理落后，已丢弃积压并等待新的 I 帧")
                self._request_iframe()
            try:
                received_at, data = self._queue.get(timeout=0.1)
            except queue.Empty:
                if self._reader_done.is_set():
                    break
                if not self.status.last_frame or time.monotonic() - self.status.last_frame > 2:
                    self._request_iframe()
                continue
            if time.monotonic() - received_at > 0.5:
                self._reset.set()
                self._drain()
                continue
            pending_bytes += len(data)
            try:
                packets = codec.parse(data)
                latest, decoded_count = None, 0
                for packet in packets:
                    pending_bytes = 0
                    frames = codec.decode(packet)
                    if frames:
                        latest = frames[-1]
                        decoded_count += len(frames)
                if latest is not None:
                    self._publish(latest, decoded_count)
            except Exception:
                self._set(decode_errors=self.status.decode_errors + 1)
                self._reset.set()
            if pending_bytes > MAX_PARSER_BUFFER:
                self._reset.set()

    def _run_file(self):
        try:
            import av
        except ImportError as error:
            raise RuntimeError("缺少 PyAV 视频解码器；请重新运行 install-ubuntu.sh") from error
        path = Path(self.options.source_file).expanduser()
        self._set(phase="waiting", message="离线 HEVC 文件演示；未连接图传设备")
        deadline = time.monotonic()
        while not self._stop.is_set():
            before = self.status.frames_decoded
            offset = self.status.bytes_received
            with path.open("rb") as stream, av.open(stream, format="hevc", mode="r") as container:
                video = container.streams.video[0]
                video.codec_context.thread_count = 1
                for frame in container.decode(video):
                    if self._stop.is_set():
                        return
                    self._set(bytes_received=offset + stream.tell())
                    self._publish(frame)
                    deadline = max(deadline + 1.0 / self.options.file_fps, time.monotonic())
                    if self._stop.wait(max(0, deadline - time.monotonic())):
                        return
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
