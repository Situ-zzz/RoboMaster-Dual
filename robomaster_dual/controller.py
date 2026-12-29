"""Independent serial links with DT07-first, acknowledged control handover."""

from dataclasses import dataclass
from pathlib import Path
import threading
import time
from .devices import Device, discover, select_profile_devices
from .input import InputBuffer
from .protocol import DEFAULT_BAUD, DEFAULT_RATE, InputState, NEUTRAL
from .transport import DemoPort, Sender, Vt13Sender

PROFILES = ("dt07", "vt13")


@dataclass(frozen=True)
class LinkStatus:
    phase: str = "absent"
    path: str = ""
    error: str = ""
    frames: int = 0
    bytes_sent: int = 0
    control_enabled: bool = False
    enabled: bool = True


@dataclass(frozen=True)
class ControllerStatus:
    active_source: str | None = None
    route_generation: int = 0
    dt07: LinkStatus = LinkStatus()
    vt13: LinkStatus = LinkStatus()
    switching: bool = False
    message: str = "等待控制设备"
    state: InputState = NEUTRAL

    @property
    def rcn3(self):
        """Legacy status alias."""
        return self.vt13

    @property
    def phase(self):
        if self.active_source:
            return "connected"
        if self.switching:
            return "switching"
        return "closing" if "closing" in (self.dt07.phase, self.vt13.phase) else "disconnected"

    @property
    def frames(self):
        return self.dt07.frames + self.vt13.frames

    @property
    def bytes_sent(self):
        return self.dt07.bytes_sent + self.vt13.bytes_sent


class _InputChannel:
    """A link may consume inputs only after its handover has committed.

    Sender lifecycle calls disarm this proxy, not the shared UI state. A video
    helper opening/closing must never release the healthy DT07's input buffer.
    """
    def __init__(self, controller, profile):
        self.controller, self.profile = controller, profile

    def disarm(self):
        pass

    def take(self):
        with self.controller._routing_lock:
            if self.controller._reader_profile != self.profile:
                return NEUTRAL
            return self.controller.inputs.take()


class DualController:
    def __init__(self, inputs: InputBuffer, dt07_port=None, vt13_port=None,
                 baud=DEFAULT_BAUD, rate=DEFAULT_RATE, log_path=None, demo=False,
                 discoverer=None, sender_factory=None, retry_interval=1.0,
                 poll_interval=0.02, handover_timeout=0.75, *, rcn3_port=None):
        if vt13_port and rcn3_port and vt13_port != rcn3_port:
            raise ValueError("--vt13-port 与旧端口参数冲突")
        vt13_port = vt13_port or rcn3_port
        if dt07_port and vt13_port and dt07_port == vt13_port:
            raise ValueError("DT07 和 VT13 不能使用同一个串口")
        if retry_interval <= 0 or poll_interval <= 0 or handover_timeout <= 0:
            raise ValueError("调度时间间隔须为正数")
        self.inputs, self.baud, self.rate = inputs, baud, rate
        self.log_path, self.demo = log_path, demo
        self.retry_interval, self.poll_interval = retry_interval, poll_interval
        self.handover_timeout = handover_timeout
        if discoverer is None:
            discoverer = (lambda: [Device("demo-dt07", "DT07 demo", 0xFFF0, 8),
                                   Device("demo-vt13", "VT13 demo", 0x2CA3, 0x1020)]) if demo else discover
        self._discover = discoverer
        self._factory = sender_factory
        self._lock = threading.Lock()
        self._routing_lock = threading.Lock()
        self._reader_profile = None
        self._paths = {"dt07": dt07_port, "vt13": vt13_port}
        self._enabled = {profile: True for profile in PROFILES}
        self._senders = {profile: None for profile in PROFILES}
        self._next_retry = {profile: 0.0 for profile in PROFILES}
        self._notes = {profile: ("absent", "") for profile in PROFILES}
        self._active_sender = None
        self._active_source = None
        self._generation = 0
        self._switching = False
        self._message = "等待控制设备"
        self._video_sequence = 0
        self._video_request = None
        self._video_applied = None
        self._status = ControllerStatus()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None

    @property
    def alive(self):
        return self._thread is not None and self._thread.is_alive()

    @property
    def status(self):
        with self._lock:
            return self._status

    def start(self):
        if self._thread is not None:
            raise RuntimeError("DualController instances cannot be restarted")
        self.inputs.disarm()
        self._thread = threading.Thread(target=self._run, name="dual-control-router", daemon=True)
        self._thread.start()

    def connect_link(self, profile, path=None):
        profile = self._check_profile(profile)
        path = path.strip() if path else None
        other = "vt13" if profile == "dt07" else "dt07"
        with self._lock:
            if path and path == self._paths[other]:
                raise ValueError("DT07 和 VT13 不能使用同一个串口")
            self._paths[profile] = path
            self._enabled[profile] = True
            self._next_retry[profile] = 0.0
        self._wake.set()

    def disconnect_link(self, profile):
        profile = self._check_profile(profile)
        with self._lock:
            self._enabled[profile] = False
        self._wake.set()

    @staticmethod
    def _check_profile(profile):
        profile = "vt13" if profile == "rcn3" else profile
        if profile not in PROFILES:
            raise ValueError("设备类型须为 dt07 或 vt13")
        return profile

    def release(self):
        self.inputs.disarm()
        with self._lock:
            senders = tuple(self._senders.values())
        for sender in senders:
            if sender:
                sender.release()

    def request_stop(self):
        self.release()
        self._stop.set()
        self._wake.set()

    def join(self, timeout=3.0):
        if self._thread:
            self._thread.join(timeout)
        with self._lock:
            senders = tuple(self._senders.values())
        return not self.alive and all(sender is None or not sender.alive for sender in senders)

    def request_keyframe(self):
        self._set_video_request(True)

    def cancel_keyframe(self):
        self._set_video_request(False)

    def _set_video_request(self, request):
        with self._lock:
            self._video_sequence += 1
            self._video_request = request
        self._wake.set()

    def _make_sender(self, profile, path):
        channel = _InputChannel(self, profile)
        log = None
        if self.log_path:
            target = Path(self.log_path)
            log = str(target.with_name(target.stem + "." + profile + target.suffix))
        if self._factory:
            return self._factory(profile, channel, path, self.baud, self.rate, log,
                                 control_enabled=False)
        klass = Sender if profile == "dt07" else Vt13Sender
        return klass(channel, path, self.baud, self.rate, log,
                     port_factory=DemoPort if self.demo else None, control_enabled=False)

    def _reconcile(self, profile, devices):
        with self._lock:
            enabled, explicit = self._enabled[profile], self._paths[profile]
            sender = self._senders[profile]
        if not enabled:
            self._notes[profile] = ("paused", "已手动断开，自动重连暂停")
            if sender and sender.alive:
                sender.request_stop()
            return
        if explicit:
            known = next((device for device in devices if device.path == explicit), None)
            if known and known.profile and known.profile != profile:
                self._notes[profile] = ("error", f"所选串口属于 {known.profile.upper()}，不能用于 {profile.upper()}")
                if sender and sender.alive:
                    sender.request_stop()
                return
            path = explicit
        else:
            matches = [device.path for device in select_profile_devices(devices, profile)]
            if sender and sender.alive and sender.path in matches:
                path = sender.path
            elif len(matches) == 1:
                path = matches[0]
            else:
                phase = "ambiguous" if matches else "absent"
                message = f"检测到多个 {profile.upper()}，请选择串口" if matches else "未检测到设备"
                self._notes[profile] = (phase, message)
                if sender and sender.alive:
                    sender.request_stop()
                return
        self._notes[profile] = ("absent", "")
        if sender and sender.alive:
            if sender.path != path:
                sender.request_stop()
            return
        now = time.monotonic()
        with self._lock:
            retry = self._next_retry[profile]
        if now < retry:
            return
        try:
            replacement = self._make_sender(profile, path)
            with self._lock:
                self._senders[profile] = replacement
                self._next_retry[profile] = now + self.retry_interval
            replacement.start()
        except Exception as error:
            self._notes[profile] = ("error", f"{type(error).__name__}: {error}")
            with self._lock:
                self._next_retry[profile] = now + self.retry_interval

    def _healthy(self, profile):
        sender = self._senders[profile]
        return (self._enabled[profile] and sender is not None and sender.alive and
                not sender.stopping and sender.status.phase == "connected")

    def _preferred(self):
        if self._healthy("dt07"):
            return "dt07"
        if self._active_sender is None:
            primary = self._senders["dt07"]
            if primary and primary.alive and not primary.stopping and primary.status.phase == "opening":
                return None  # Do not briefly activate fallback during a known DT07 opening.
        return "vt13" if self._healthy("vt13") else None

    def _wait_mode(self, sender, generation, enabled):
        deadline = time.monotonic() + self.handover_timeout
        while sender.alive:
            if sender.control_mode_applied(generation) and sender.status.control_enabled == enabled:
                return True
            if self._stop.is_set() or time.monotonic() >= deadline:
                return False
            time.sleep(0.005)
        return not enabled  # A terminated writer cannot produce late effective inputs.

    def _handover(self, profile):
        target = self._senders[profile] if profile else None
        if target is self._active_sender and profile == self._active_source and not self._switching:
            return
        self._switching = True
        self._message = "正在切换控制链路，旧按键和鼠标增量已清空"
        with self._routing_lock:
            self._reader_profile = None
            self.inputs.clear_pending()
        self._publish()
        old = self._active_sender
        if old:
            generation = old.set_control_enabled(False)
            if not self._wait_mode(old, generation, False):
                self._message = "等待旧控制发送线程释放，暂不启用另一条链路"
                self._publish()
                return
        self._active_sender = None
        self._active_source = None
        if target and self._healthy(profile) and not self._stop.is_set():
            generation = target.set_control_enabled(True)
            if not self._wait_mode(target, generation, True):
                # Keep tracking a live target so it must acknowledge disable
                # before any different sender can be enabled next time.
                self._active_sender = target if target.alive else None
                self._message = "新控制链路未确认就绪，保持释放状态"
                self._publish()
                return
            if not self._healthy(profile) or self._stop.is_set():
                # UI configuration can change while the writer acknowledges.
                # Retain ownership until disable/termination is confirmed next
                # time; never commit reads for a manually paused connection.
                self._active_sender = target
                self._message = "目标设备已停用，保持释放并等待控制链路重新选择"
                self._publish()
                return
            with self._routing_lock:
                self.inputs.clear_pending()
                self._reader_profile = profile
            self._active_sender, self._active_source = target, profile
            self._message = ("DT07 优先控制；VT13 保持图传" if profile == "dt07"
                             else "DT07 不可用，VT13 备用控制已启用") + "；切换后请松开再按控制键"
        else:
            self.inputs.disarm()
            self._message = "没有可用控制链路，键鼠已释放；图传可独立运行"
        self._generation += 1
        self._switching = False
        self._publish()

    def _send_video_control(self):
        with self._lock:
            sender = self._senders["vt13"]
            sequence, request = self._video_sequence, self._video_request
        marker = (id(sender), sequence)
        if request is not None and self._healthy("vt13") and marker != self._video_applied:
            (sender.request_keyframe if request else sender.cancel_keyframe)()
            self._video_applied = marker

    def _link_status(self, profile):
        sender = self._senders[profile]
        enabled, explicit = self._enabled[profile], self._paths[profile]
        phase, error = self._notes[profile]
        if sender:
            status = sender.status
            if enabled and sender.alive:
                phase = "closing" if sender.stopping else status.phase
                error = status.error
            elif enabled and phase == "absent" and status.phase == "error":
                phase, error = "error", status.error
            return LinkStatus(phase, sender.path, error, status.frames, status.bytes_sent,
                              status.control_enabled and sender.alive, enabled)
        return LinkStatus(phase, explicit or "", error, enabled=enabled)

    def _publish(self):
        state = self._active_sender.status.state if self._active_sender and not self._switching else NEUTRAL
        with self._lock:
            self._status = ControllerStatus(self._active_source if not self._switching else None,
                                            self._generation, self._link_status("dt07"),
                                            self._link_status("vt13"), self._switching,
                                            self._message, state)

    def _run(self):
        devices = []
        last_scan = 0.0
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if now - last_scan >= 0.25:
                    try:
                        devices = list(self._discover())
                    except Exception as error:
                        self._message = f"设备枚举异常：{error}"
                    last_scan = now
                for profile in PROFILES:
                    self._reconcile(profile, devices)
                self._handover(self._preferred())
                self._send_video_control()
                self._publish()
                self._wake.wait(self.poll_interval)
                self._wake.clear()
        finally:
            self.inputs.disarm()
            with self._routing_lock:
                self._reader_profile = None
            senders = tuple(sender for sender in self._senders.values() if sender)
            for sender in senders:
                sender.request_stop()
            for sender in senders:
                sender.join(1.0)
            self._active_sender = self._active_source = None
            self._switching = False
            self._message = ("仍有串口发送线程未及时退出，控制输入已释放" if any(sender.alive for sender in senders)
                             else "双设备控制已停止")
            self._publish()
