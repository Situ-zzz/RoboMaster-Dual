"""Non-blocking PNG screenshot capture and H.264 MP4 video recording.

All disk I/O, PNG encoding (via thread-safe Qt QImage), and H.264/MP4 encoding
(via PyAV libx264) run on daemon worker threads so the Qt UI loop and USB video
receiver are never stalled.
"""

from datetime import datetime
from fractions import Fraction
import math
import os
from pathlib import Path
import queue
import threading
import time
from typing import Callable

_MILLI_TIME_BASE = Fraction(1, 1000)
_DEFAULT_QUEUE_SIZE = 16
_PATH_LOCK = threading.Lock()
_RESERVED_PATHS: set[Path] = set()


def default_capture_dir() -> Path:
    """Return the configured capture directory or ~/Pictures/RoboMasterDual."""
    configured = os.environ.get("ROBOMASTER_CAPTURE_DIR", "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.home() / "Pictures" / "RoboMasterDual"


def _timestamp_ms() -> str:
    now = datetime.now()
    return f"{now:%Y%m%d-%H%M%S}-{now.microsecond // 1000:03d}"


def _timestamp_sec() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}"


def _reserve_unique_path(directory: Path, stem: str, suffix: str) -> Path:
    with _PATH_LOCK:
        candidate = directory / f"{stem}{suffix}"
        index = 1
        while candidate.exists() or candidate in _RESERVED_PATHS:
            candidate = directory / f"{stem}-{index}{suffix}"
            index += 1
        _RESERVED_PATHS.add(candidate)
        return candidate


def _release_reserved_path(path: Path) -> None:
    with _PATH_LOCK:
        _RESERVED_PATHS.discard(path)


def _valid_rgb_frame(rgb: bytes | bytearray | memoryview | None,
                     width: int, height: int) -> bool:
    if (isinstance(width, bool) or isinstance(height, bool)
            or not isinstance(width, int) or not isinstance(height, int)):
        return False
    if width <= 0 or height <= 0:
        return False
    if not isinstance(rgb, (bytes, bytearray, memoryview)):
        return False
    return len(rgb) >= width * height * 3


def _copy_rgb_payload(rgb: bytes | bytearray | memoryview,
                      width: int, height: int) -> bytes:
    expected = width * height * 3
    if isinstance(rgb, bytes) and len(rgb) == expected:
        return rgb
    with memoryview(rgb) as view:
        return bytes(view[:expected])


def save_screenshot_async(
    rgb: bytes,
    width: int,
    height: int,
    *,
    output_dir: Path | None = None,
    on_done: Callable[[Path | None, str], None] | None = None,
) -> threading.Thread:
    """Encode packed RGB888 bytes to a PNG file on a daemon worker thread."""
    if not _valid_rgb_frame(rgb, width, height):
        if on_done is not None:
            on_done(None, "当前画面尺寸无效，无法截图")
        thread = threading.Thread(target=lambda: None, name="vt13-screenshot", daemon=True)
        thread.start()
        return thread

    payload = _copy_rgb_payload(rgb, width, height)
    resolved_dir = Path(output_dir).expanduser() if output_dir is not None else default_capture_dir()

    def _worker() -> None:
        saved: Path | None = None
        err = ""
        target: Path | None = None
        tmp_path: Path | None = None
        try:
            resolved_dir.mkdir(parents=True, exist_ok=True)
            target = _reserve_unique_path(resolved_dir, f"RM-Shot-{_timestamp_ms()}", ".png")
            tmp_path = target.with_name(f".{target.name}.tmp")
            from PySide6.QtGui import QImage
            image = QImage(payload, width, height, width * 3, QImage.Format.Format_RGB888)
            if image.isNull() or not image.save(str(tmp_path), "PNG"):
                raise RuntimeError("保存截图文件失败")
            os.replace(tmp_path, target)
            tmp_path = None
            saved = target
        except Exception as error:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            if target is not None and saved is None:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
            err = str(error)
        finally:
            if target is not None:
                _release_reserved_path(target)
        if on_done is not None:
            on_done(saved, err)

    thread = threading.Thread(target=_worker, name="vt13-screenshot", daemon=True)
    thread.start()
    return thread


def _build_video_frame(av_module, rgb: bytes, width: int, height: int,
                       target_w: int, target_h: int, pts_ms: int):
    if width >= 2 and height >= 2:
        crop_w = width & ~1
        crop_h = height & ~1
        frame = av_module.VideoFrame(crop_w, crop_h, "rgb24")
        plane = frame.planes[0]
        src_stride = width * 3
        dst_stride = plane.line_size
        row_bytes = crop_w * 3
        if src_stride == dst_stride and width == crop_w and height == crop_h:
            with memoryview(rgb) as src_mv:
                plane.update(src_mv[:row_bytes * crop_h])
        else:
            with memoryview(rgb) as src_mv, memoryview(plane) as dst_mv:
                for y in range(crop_h):
                    s = y * src_stride
                    d = y * dst_stride
                    dst_mv[d:d + row_bytes] = src_mv[s:s + row_bytes]
        if crop_w != target_w or crop_h != target_h:
            frame = frame.reformat(width=target_w, height=target_h, format="yuv420p")
    else:
        frame = av_module.VideoFrame(width, height, "rgb24")
        plane = frame.planes[0]
        src_stride = width * 3
        dst_stride = plane.line_size
        row_bytes = width * 3
        with memoryview(rgb) as src_mv, memoryview(plane) as dst_mv:
            for y in range(height):
                s = y * src_stride
                d = y * dst_stride
                dst_mv[d:d + row_bytes] = src_mv[s:s + row_bytes]
        frame = frame.reformat(width=target_w, height=target_h, format="yuv420p")

    frame.pts = pts_ms
    frame.time_base = _MILLI_TIME_BASE
    return frame


class VideoRecorder:
    """Non-blocking H.264 MP4 recorder running on a dedicated daemon thread."""

    def __init__(self, *, max_queue_size: int = _DEFAULT_QUEUE_SIZE):
        if isinstance(max_queue_size, bool) or not isinstance(max_queue_size, int) or max_queue_size < 1:
            raise ValueError("录屏队列容量须为正整数")
        self._max_queue_size = max_queue_size
        self._lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue(maxsize=max_queue_size)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._recording = False
        self._path: Path | None = None
        self._saved_path: Path | None = None
        self._started_at = 0.0
        self._frames_written = 0
        self._dropped_frames = 0
        self._error = ""

    @property
    def recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def alive(self) -> bool:
        with self._lock:
            thread = self._thread
        return thread is not None and thread.is_alive()

    @property
    def path(self) -> Path | None:
        with self._lock:
            return self._path

    @property
    def elapsed(self) -> float:
        with self._lock:
            if not self._recording:
                return 0.0
            return max(0.0, time.monotonic() - self._started_at)

    @property
    def frames_written(self) -> int:
        with self._lock:
            return self._frames_written

    @property
    def dropped_frames(self) -> int:
        with self._lock:
            return self._dropped_frames

    @property
    def error(self) -> str:
        with self._lock:
            return self._error

    def start(self, output_dir: Path | None = None) -> Path:
        """Start a new MP4 recording session and return its target file path."""
        with self._lock:
            if self._recording or (self._thread is not None and self._thread.is_alive()):
                raise RuntimeError("录屏正在进行中")

        target_dir = Path(output_dir).expanduser() if output_dir is not None else default_capture_dir()
        target_dir.mkdir(parents=True, exist_ok=True)
        target = _reserve_unique_path(target_dir, f"RM-Rec-{_timestamp_sec()}", ".mp4")

        work_queue: queue.Queue = queue.Queue(maxsize=self._max_queue_size)
        stop_event = threading.Event()
        thread = threading.Thread(
            target=self._run,
            args=(target, work_queue, stop_event),
            name="vt13-video-recorder",
            daemon=True,
        )

        with self._lock:
            if self._recording or (self._thread is not None and self._thread.is_alive()):
                _release_reserved_path(target)
                raise RuntimeError("录屏正在进行中")
            self._queue = work_queue
            self._stop = stop_event
            self._thread = thread
            self._path = target
            self._saved_path = None
            self._started_at = time.monotonic()
            self._frames_written = 0
            self._dropped_frames = 0
            self._error = ""
            self._recording = True

        try:
            thread.start()
        except Exception:
            with self._lock:
                self._recording = False
                self._path = None
                self._thread = None
                stop_event.set()
            _release_reserved_path(target)
            raise
        return target

    def push(
        self,
        rgb: bytes,
        width: int,
        height: int,
        captured_at: float | None = None,
    ) -> bool:
        """Enqueue an RGB888 frame without blocking; drops oldest frame if full."""
        if not _valid_rgb_frame(rgb, width, height):
            return False
        with self._lock:
            if not self._recording or self._stop.is_set():
                return False
            work_queue = self._queue

        payload = _copy_rgb_payload(rgb, width, height)
        if captured_at is None:
            ts = time.monotonic()
        else:
            ts = float(captured_at)
            if not math.isfinite(ts):
                ts = time.monotonic()
        item = (payload, width, height, ts)

        for _ in range(4):
            try:
                work_queue.put_nowait(item)
                return True
            except queue.Full:
                try:
                    work_queue.get_nowait()
                    with self._lock:
                        self._dropped_frames += 1
                except queue.Empty:
                    pass
        return False

    def request_stop(self) -> None:
        """Signal the recorder worker to flush buffered frames and finish."""
        with self._lock:
            self._recording = False
            self._stop.set()

    def stop(self, timeout: float = 5.0) -> tuple[Path | None, int, str]:
        """Stop recording, wait for the worker to flush/close, and return results."""
        self.request_stop()
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(max(0.0, timeout))
            if thread.is_alive():
                with self._lock:
                    return (None, self._frames_written, "录屏线程未在超时时间内退出")
        with self._lock:
            return (self._saved_path, self._frames_written, self._error)

    @staticmethod
    def _open_container(av_module, target: Path, width: int, height: int):
        target_w = max(2, width & ~1)
        target_h = max(2, height & ~1)
        container = av_module.open(str(target), mode="w", format="mp4")
        try:
            stream = container.add_stream("libx264", rate=30)
            stream.width = target_w
            stream.height = target_h
            stream.pix_fmt = "yuv420p"
            stream.options = {
                "preset": "ultrafast",
                "tune": "zerolatency",
                "crf": "23",
            }
            stream.time_base = _MILLI_TIME_BASE
            stream.codec_context.time_base = _MILLI_TIME_BASE
            return container, stream, target_w, target_h
        except Exception:
            try:
                container.close()
            except Exception:
                pass
            raise

    def _run(self, target: Path, work_queue: queue.Queue, stop_event: threading.Event) -> None:
        container = None
        stream = None
        target_w = 0
        target_h = 0
        first_ts: float | None = None
        last_pts_ms = -1
        frames_written = 0
        err = ""
        av_module = None

        try:
            while True:
                if stop_event.is_set():
                    try:
                        item = work_queue.get_nowait()
                    except queue.Empty:
                        break
                else:
                    try:
                        item = work_queue.get(timeout=0.02)
                    except queue.Empty:
                        continue

                payload, width, height, ts = item
                if container is None:
                    try:
                        import av as av_module
                    except ImportError as error:
                        raise RuntimeError("缺少 PyAV 视频编码器，无法录屏") from error
                    container, stream, target_w, target_h = self._open_container(
                        av_module, target, width, height
                    )
                    first_ts = ts
                    pts_ms = 0
                else:
                    assert first_ts is not None
                    raw_ms = int(round((ts - first_ts) * 1000.0))
                    pts_ms = max(last_pts_ms + 1, raw_ms)
                last_pts_ms = pts_ms

                frame = _build_video_frame(
                    av_module, payload, width, height, target_w, target_h, pts_ms
                )
                for packet in stream.encode(frame):
                    container.mux(packet)
                frames_written += 1
                with self._lock:
                    self._frames_written = frames_written

            if container is not None and stream is not None:
                for packet in stream.encode(None):
                    container.mux(packet)
                container.close()
                container = None
        except Exception as error:
            err = str(error)
        finally:
            if container is not None:
                try:
                    container.close()
                except Exception as close_error:
                    if not err:
                        err = str(close_error)

            if frames_written == 0 and not err:
                err = "录屏期间未收到有效图传画面"

            if err or frames_written == 0:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
                saved_path: Path | None = None
            else:
                saved_path = target

            _release_reserved_path(target)
            with self._lock:
                self._recording = False
                self._saved_path = saved_path
                self._path = saved_path
                self._error = err
                stop_event.set()
