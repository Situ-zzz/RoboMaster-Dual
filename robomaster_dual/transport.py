"""Serial writer with bounded latency, no queue of old control states."""

from collections import deque
from dataclasses import dataclass, replace, asdict
import json
import sys
import threading
import time
from pathlib import Path
from typing import Callable
import serial
from .input import InputBuffer
from .protocol import DEFAULT_BAUD, DEFAULT_RATE, InputState, NEUTRAL, encode


class DemoPort:
    """An explicitly selected offline sink; never opens a device."""
    def __init__(self):
        self.is_open = True
        self.frames = deque(maxlen=120)
        self.in_waiting = 0

    def write(self, data: bytes) -> int:
        if not self.is_open:
            raise serial.SerialException("offline sink is closed")
        self.frames.append(bytes(data))
        return len(data)

    def close(self) -> None:
        self.is_open = False


class _LinuxSerial(serial.Serial):
    def _reconfigure_port(self, force_update=False):
        import termios

        baud = self._baudrate
        if baud in self.BAUDRATE_CONSTANTS or hasattr(termios, f"B{baud}"):
            return super()._reconfigure_port(force_update=force_update)

        # pySerial 3.5 passes BOTHER to tcsetattr() for custom rates. Some
        # Python/libc combinations reject that speed before the TCSETS2 ioctl.
        # Configure 8N1 with a supported placeholder, then apply the exact rate
        # through pySerial's Linux TCSETS2 implementation before open returns.
        try:
            self._baudrate = 38400
            super()._reconfigure_port(force_update=force_update)
        finally:
            self._baudrate = baud
        self._set_special_baudrate(baud)


def open_serial(path: str, baud: int):
    # SerialPort's defaults in the original daemon leave DTR and RTS disabled.
    port_class = _LinuxSerial if sys.platform.startswith("linux") else serial.Serial
    port = port_class(port=None, baudrate=baud, bytesize=8,
                      parity=serial.PARITY_NONE, stopbits=serial.STOPBITS_ONE,
                      timeout=0, write_timeout=0.1, xonxoff=False,
                      rtscts=False, dsrdtr=False,
                      exclusive=True if sys.platform.startswith("linux") else None)
    port.dtr = False
    port.rts = False
    port.port = path
    try:
        port.open()
        return port
    except BaseException:
        port.close()
        raise


@dataclass(frozen=True)
class SendStatus:
    phase: str = "disconnected"
    error: str = ""
    frames: int = 0
    bytes_sent: int = 0
    state: InputState = NEUTRAL
    frame_hex: str = ""
    last_sent: float = 0.0
    connected_at: float = 0.0
    control_enabled: bool = False


class Sender:
    def __init__(self, inputs: InputBuffer, path: str = "", baud: int = DEFAULT_BAUD,
                 rate: float = DEFAULT_RATE, log_path: str | None = None,
                 port_factory: Callable | None = None, settle: float = 0.3,
                 control_enabled: bool = True):
        if not 1 <= rate <= 200 or not 1 <= baud <= 4_000_000:
            raise ValueError("发送频率须在 1–200 Hz，波特率须在 1–4000000")
        self.inputs, self.path, self.baud, self.rate = inputs, path, baud, rate
        self.log_path = log_path
        self._factory = port_factory or (lambda: open_serial(path, baud))
        self._settle = settle
        self._lock = threading.Lock()
        self._status = SendStatus()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._mode_lock = threading.Lock()
        self._requested_control = bool(control_enabled)
        self._mode_generation = 0
        self._applied_generation = -1
        self._applied_control = False

    @property
    def status(self) -> SendStatus:
        with self._lock:
            return self._status

    def _set(self, **values) -> None:
        with self._lock:
            self._status = replace(self._status, **values)

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def set_control_enabled(self, enabled: bool) -> int:
        """Queue a mode change; only the owning writer performs its release."""
        with self._mode_lock:
            if self._requested_control != bool(enabled):
                self._requested_control = bool(enabled)
                self._mode_generation += 1
            generation = self._mode_generation
        self._wake.set()
        return generation

    def control_mode_applied(self, generation: int) -> bool:
        with self._mode_lock:
            return self._applied_generation >= generation

    def _sync_control_mode(self, port, logfile) -> None:
        with self._mode_lock:
            enabled, generation = self._requested_control, self._mode_generation
        if enabled != self._applied_control:
            # The zero frame is written before acknowledging deactivation.
            # Inactive video-only VT13 connections never send periodic input.
            self._write(port, NEUTRAL, logfile)
            self._applied_control = enabled
            self._set(control_enabled=enabled)
        with self._mode_lock:
            self._applied_generation = generation

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("Sender instances cannot be restarted")
        self.inputs.disarm()
        self._set(phase="opening")
        self._thread = threading.Thread(target=self._run, name="dt07-serial", daemon=True)
        self._thread.start()

    def release(self) -> None:
        self.inputs.disarm()
        self._wake.set()

    def request_stop(self) -> None:
        self.release()
        self._stop.set()
        self._wake.set()

    def join(self, timeout: float = 2.0) -> bool:
        if self._thread:
            self._thread.join(timeout)
        return not self.alive

    def _write(self, port, state: InputState, logfile) -> None:
        frame = self.encode_state(state)
        self._write_bytes(port, frame)
        now = time.monotonic()
        current = self.status
        self._set(frames=current.frames + 1, bytes_sent=current.bytes_sent + len(frame),
                  state=state, frame_hex=frame.hex(" "), last_sent=now)
        if logfile:
            logfile.write(json.dumps({"time": time.time(), "direction": "tx",
                                      "hex": frame.hex(), "state": asdict(state)}) + "\n")
            logfile.flush()

    def encode_state(self, state: InputState) -> bytes:
        return encode(state)

    def _after_open(self, port, logfile) -> None:
        pass

    def _send_pending(self, port, logfile) -> None:
        pass

    def _before_close(self, port, logfile) -> None:
        pass

    def _write_bytes(self, port, frame: bytes) -> None:
        offset = 0
        deadline = time.monotonic() + 0.15
        while offset < len(frame):
            count = port.write(frame[offset:])
            if count is None or count <= 0 or count > len(frame) - offset:
                raise serial.SerialTimeoutException("串口未完整写入控制帧")
            offset += count
            if offset < len(frame) and time.monotonic() > deadline:
                raise serial.SerialTimeoutException("串口部分写入超时")

    def _run(self) -> None:
        port = logfile = None
        failed = False
        try:
            # Open the log before the device so a bad path cannot cause control.
            if self.log_path:
                logfile = Path(self.log_path).expanduser().open("a", encoding="utf-8", buffering=1)
            port = self._factory()
            if self._stop.wait(self._settle):
                return
            self._sync_control_mode(port, logfile)
            self._after_open(port, logfile)
            self._set(phase="connected", connected_at=time.monotonic())
            period = 1.0 / self.rate
            deadline = time.monotonic() + period
            while not self._stop.is_set():
                self._wake.wait(max(0, deadline - time.monotonic()))
                self._wake.clear()
                if self._stop.is_set():
                    break
                self._sync_control_mode(port, logfile)
                self._send_pending(port, logfile)
                if self._applied_control:
                    self._write(port, self.inputs.take(), logfile)
                # USB RX is diagnostic only; the original client ignores it.
                available = min(getattr(port, "in_waiting", 0), 4096)
                if available:
                    received = port.read(available)
                    if logfile and received:
                        logfile.write(json.dumps({"time": time.time(), "direction": "rx",
                                                  "hex": received.hex()}) + "\n")
                now = time.monotonic()
                deadline += period
                if deadline < now:
                    deadline = now + period
        except Exception as error:
            failed = True
            self.inputs.disarm()
            self._set(phase="error", error=f"{type(error).__name__}: {error}")
        finally:
            self.inputs.disarm()
            if port is not None:
                try:
                    # Releases are best effort if the cable has already gone.
                    try:
                        self._before_close(port, logfile)
                    except Exception as error:
                        # A failed video command must not suppress keyboard /
                        # mouse release on a still writable control endpoint.
                        failed = True
                        if not self.status.error:
                            self._set(phase="error", error=f"关闭命令发送失败: {error}")
                    if self._applied_control:
                        for index in range(3):
                            self._write(port, NEUTRAL, logfile)
                            if index < 2:
                                time.sleep(0.01)
                except Exception as error:
                    failed = True
                    if not self.status.error:
                        self._set(phase="error", error=f"释放帧发送失败: {error}")
                finally:
                    try:
                        port.close()
                    except Exception as error:
                        failed = True
                        self._set(phase="error", error=f"串口关闭失败: {error}")
            if logfile:
                logfile.close()
            if not failed:
                self._set(phase="disconnected", control_enabled=False)
            else:
                self._set(control_enabled=False)


class Vt13Sender(Sender):
    """RoboMaster VT13 MI_02 controls; USB video uses MI_00 separately."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._control_lock = threading.Lock()
        self._pending_keyframe: bool | None = None

    def encode_state(self, state: InputState) -> bytes:
        from .vt13_protocol import encode_input
        return encode_input(state)

    def request_keyframe(self) -> None:
        with self._control_lock:
            self._pending_keyframe = True
        self._wake.set()

    def cancel_keyframe(self) -> None:
        with self._control_lock:
            self._pending_keyframe = False
        self._wake.set()

    def _send_keyframe(self, port, logfile, request: bool) -> None:
        from .vt13_protocol import encode_keyframe
        frame = encode_keyframe(request)
        self._write_bytes(port, frame)
        current = self.status
        self._set(frames=current.frames + 1, bytes_sent=current.bytes_sent + len(frame),
                  last_sent=time.monotonic())
        if logfile:
            logfile.write(json.dumps({"time": time.time(), "direction": "tx_control",
                                      "command": "request_keyframe" if request else "cancel_keyframe",
                                      "hex": frame.hex()}) + "\n")
            logfile.flush()

    def _after_open(self, port, logfile) -> None:
        self._send_keyframe(port, logfile, True)

    def _send_pending(self, port, logfile) -> None:
        with self._control_lock:
            request, self._pending_keyframe = self._pending_keyframe, None
        if request is not None:
            self._send_keyframe(port, logfile, request)

    def _before_close(self, port, logfile) -> None:
        self._send_keyframe(port, logfile, False)

# Legacy import compatibility.
Rcn3Sender = Vt13Sender
