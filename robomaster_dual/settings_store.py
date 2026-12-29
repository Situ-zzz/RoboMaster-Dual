"""Atomic persistent workspace settings and background writer."""

from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import queue
import tempfile
import threading

from .appearance import preference_path
from .shortcuts import DEFAULT_SHORTCUTS, sanitize_shortcuts

VALID_CROSSHAIR_COLORS: tuple[str, ...] = ('#67e8f9', '#79d9b2', '#ff6b7a', '#ffffff')
VALID_VIDEO_FITS: tuple[str, ...] = ('contain', 'cover')
VALID_DECODE_MODES: tuple[str, ...] = ('auto', 'software', 'fast', 'hardware')
_VALID_DISPLAY_FPS: tuple[int, ...] = (15, 30, 60)

DEFAULT_WORKSPACE_SETTINGS: dict[str, object] = {
    'version': 1,
    'gain_x': 1.0,
    'gain_y': 1.0,
    'link_gain': True,
    'wheel_gain': 100.0,
    'invert_y': True,
    'video_quality': 1,
    'display_fps': 30,
    'video_fit': 'contain',
    'decode_mode': 'auto',
    'show_telemetry': False,
    'crosshair_enabled': False,
    'crosshair_scale': 1.0,
    'crosshair_opacity': 0.75,
    'crosshair_offset_x': 0,
    'crosshair_offset_y': 0,
    'crosshair_color': '#67e8f9',
    'window_width': 1280,
    'window_height': 800,
    'window_maximized': False,
    'shortcuts': dict(DEFAULT_SHORTCUTS),
}


def workspace_settings_path() -> Path:
    """Return the workspace-settings.json path next to ui-settings.json."""
    return preference_path().parent / 'workspace-settings.json'


def _positive_float(value: object, maximum: float, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    numeric = float(value)
    if not math.isfinite(numeric) or numeric <= 0:
        return default
    return min(maximum, numeric)


def _clamped_float(value: object, minimum: float, maximum: float, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    numeric = float(value)
    if not math.isfinite(numeric):
        return default
    return max(minimum, min(maximum, numeric))


def _clamped_int(value: object, minimum: int, maximum: int, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    numeric = float(value)
    if not math.isfinite(numeric):
        return default
    return max(minimum, min(maximum, int(round(numeric))))


def _bool_value(value: object, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def validated_workspace_settings(values: object) -> dict[str, object]:
    """Validate and clamp all workspace settings, always returning a complete fresh dict."""
    data = values if isinstance(values, dict) else {}

    raw_quality = data.get('video_quality')
    if isinstance(raw_quality, int) and not isinstance(raw_quality, bool) and 0 <= raw_quality <= 3:
        video_quality = raw_quality
    else:
        video_quality = 1

    raw_fps = data.get('display_fps')
    if isinstance(raw_fps, int) and not isinstance(raw_fps, bool) and raw_fps in _VALID_DISPLAY_FPS:
        display_fps = raw_fps
    else:
        display_fps = 30

    raw_fit = data.get('video_fit')
    video_fit = raw_fit if isinstance(raw_fit, str) and raw_fit in VALID_VIDEO_FITS else 'contain'

    raw_decode = data.get('decode_mode')
    decode_mode = raw_decode if isinstance(raw_decode, str) and raw_decode in VALID_DECODE_MODES else 'auto'

    raw_color = data.get('crosshair_color')
    if isinstance(raw_color, str) and raw_color.lower() in VALID_CROSSHAIR_COLORS:
        crosshair_color = raw_color.lower()
    else:
        crosshair_color = '#67e8f9'

    return {
        'version': 1,
        'gain_x': _positive_float(data.get('gain_x'), 20.0, 1.0),
        'gain_y': _positive_float(data.get('gain_y'), 20.0, 1.0),
        'link_gain': _bool_value(data.get('link_gain'), True),
        'wheel_gain': _positive_float(data.get('wheel_gain'), 5000.0, 100.0),
        'invert_y': _bool_value(data.get('invert_y'), True),
        'video_quality': video_quality,
        'display_fps': display_fps,
        'video_fit': video_fit,
        'decode_mode': decode_mode,
        'show_telemetry': _bool_value(data.get('show_telemetry'), False),
        'crosshair_enabled': _bool_value(data.get('crosshair_enabled'), False),
        'crosshair_scale': _clamped_float(data.get('crosshair_scale'), 0.4, 3.0, 1.0),
        'crosshair_opacity': _clamped_float(data.get('crosshair_opacity'), 0.1, 1.0, 0.75),
        'crosshair_offset_x': _clamped_int(data.get('crosshair_offset_x'), -200, 200, 0),
        'crosshair_offset_y': _clamped_int(data.get('crosshair_offset_y'), -200, 200, 0),
        'crosshair_color': crosshair_color,
        'window_width': _clamped_int(data.get('window_width'), 640, 7680, 1280),
        'window_height': _clamped_int(data.get('window_height'), 480, 4320, 800),
        'window_maximized': _bool_value(data.get('window_maximized'), False),
        'shortcuts': sanitize_shortcuts(data.get('shortcuts')),
    }


def load_workspace_settings(source: str | os.PathLike[str] | None = None) -> dict[str, object]:
    """Load workspace settings from JSON; never raises on missing or corrupt files."""
    path = Path(source) if source is not None else workspace_settings_path()
    try:
        return validated_workspace_settings(json.loads(path.read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return validated_workspace_settings({})


def save_workspace_settings(
    values: dict[str, object],
    *,
    destination: str | os.PathLike[str] | None = None,
) -> None:
    """Atomically write validated workspace settings as UTF-8 JSON."""
    payload = validated_workspace_settings(values)
    target = Path(destination) if destination is not None else workspace_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding='utf-8',
            dir=target.parent,
            prefix='.workspace-settings-',
            suffix='.tmp',
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
        os.replace(temporary, target)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


class WorkspaceSettingsWriter:
    """One atomic writer; a pending request is replaced by the newest settings."""

    def __init__(self, destination: str | os.PathLike[str] | None = None, saver=None):
        self.destination = Path(destination) if destination is not None else workspace_settings_path()
        self._save = saver or save_workspace_settings
        self._condition = threading.Condition()
        self._pending: dict[str, object] | None = None
        self._closing = False
        self._thread: threading.Thread | None = None
        self.errors: queue.SimpleQueue[str] = queue.SimpleQueue()

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def submit(self, values: dict[str, object]) -> None:
        snapshot = copy.deepcopy(values)
        with self._condition:
            if self._closing:
                return
            self._pending = snapshot
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run,
                    name='workspace-settings-writer',
                    daemon=True,
                )
                self._thread.start()
            self._condition.notify()

    def _run(self) -> None:
        while True:
            with self._condition:
                while self._pending is None and not self._closing:
                    self._condition.wait()
                if self._pending is None:
                    return
                values, self._pending = self._pending, None
            try:
                self._save(values, destination=self.destination)
            except (OSError, ValueError) as error:
                self.errors.put(str(error))

    def close(self, timeout: float = 3) -> bool:
        with self._condition:
            self._closing = True
            self._condition.notify()
        if self._thread is not None:
            self._thread.join(timeout)
        return not self.alive
