"""Thread-safe latest held state and one-shot relative mouse deltas."""

import math
import threading
import time
from .protocol import InputState, NEUTRAL


class InputBuffer:
    def __init__(self, gain: float = 1.0, invert_y: bool = True,
                 wheel_gain: float = 100.0, watchdog: float = 0.25,
                 *, gain_y: float | None = None):
        checks = [("gain", gain), ("wheel_gain", wheel_gain),
                  ("watchdog", watchdog)]
        if gain_y is not None:
            checks.append(("gain_y", gain_y))
        for name, value in checks:
            if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
        self.gain_x = float(gain)
        self.gain_y = float(gain if gain_y is None else gain_y)
        self.invert_y = invert_y
        self.wheel_gain = wheel_gain
        self.watchdog = watchdog
        self._lock = threading.Lock()
        self._active = False
        self._keys: dict[int, int] = {}
        self._buttons: set[int] = set()
        self._blocked_keys: set[int] = set()
        self._blocked_buttons: set[int] = set()
        self._mouse = [0.0, 0.0, 0.0]
        self._heartbeat = 0.0
        self.watchdog_trips = 0

    @property
    def gain(self) -> float:
        return self.gain_x

    @gain.setter
    def gain(self, value: float) -> None:
        if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
            raise ValueError("gain must be finite and positive")
        gain_value = float(value)
        with self._lock:
            self.gain_x = gain_value
            self.gain_y = gain_value

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    def _clear(self, block_held: bool = False) -> None:
        if block_held:
            self._blocked_keys.update(self._keys)
            self._blocked_buttons.update(self._buttons)
        else:
            self._blocked_keys.clear()
            self._blocked_buttons.clear()
        self._keys.clear()
        self._buttons.clear()
        self._mouse[:] = [0.0, 0.0, 0.0]

    def arm(self, now: float | None = None) -> None:
        with self._lock:
            self._clear()
            self._heartbeat = time.monotonic() if now is None else now
            self._active = True

    def disarm(self) -> None:
        with self._lock:
            self._active = False
            self._clear()

    def clear_pending(self) -> None:
        """Discard inputs; held controls require an up before another down.

        A repeated key-down from the old route must not revive held state on
        the new route. Preserve the release barrier across both handover clears.
        """
        with self._lock:
            self._clear(block_held=True)

    def heartbeat(self, now: float | None = None) -> None:
        with self._lock:
            if self._active:
                self._heartbeat = time.monotonic() if now is None else now

    def key(self, source: int, bit: int, down: bool) -> None:
        # The two Shift/Ctrl keys have independent sources but share one bit.
        with self._lock:
            if self._active:
                if down:
                    if source not in self._blocked_keys:
                        self._keys[source] = bit
                else:
                    self._keys.pop(source, None)
                    self._blocked_keys.discard(source)

    def button(self, button: int, down: bool) -> None:
        if button not in (1, 3):
            return
        with self._lock:
            if self._active:
                if down:
                    if button not in self._blocked_buttons:
                        self._buttons.add(button)
                else:
                    self._buttons.discard(button)
                    self._blocked_buttons.discard(button)

    def motion(self, dx: float, dy: float) -> None:
        with self._lock:
            if self._active and math.isfinite(dx) and math.isfinite(dy):
                self._mouse[0] += dx * self.gain_x
                self._mouse[1] += dy * self.gain_y * (-1 if self.invert_y else 1)

    def wheel(self, vertical: float) -> None:
        with self._lock:
            if self._active and math.isfinite(vertical):
                self._mouse[2] += vertical * self.wheel_gain

    def take(self, now: float | None = None) -> InputState:
        now = time.monotonic() if now is None else now
        with self._lock:
            if self._active and now - self._heartbeat > self.watchdog:
                self._active = False
                self._clear()
                self.watchdog_trips += 1
            if not self._active:
                return NEUTRAL
            keys = 0
            for bit in self._keys.values():
                keys |= bit
            axes = []
            for index, delta in enumerate(self._mouse):
                whole = int(delta)
                axes.append(max(-32768, min(32767, whole)))
                # Drop saturated excess rather than replaying old movement.
                self._mouse[index] = delta - whole
            return InputState(*axes, int(1 in self._buttons), int(3 in self._buttons), keys)
