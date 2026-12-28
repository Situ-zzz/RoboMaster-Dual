"""Configurable keyboard shortcut parsing, Qt event formatting, and validation."""

from __future__ import annotations

from collections.abc import Mapping

ACTION_SPECS: tuple[dict[str, str], ...] = (
    {'id': 'capture', 'label': '开始 / 停止控制', 'default': 'F8'},
    {'id': 'settings', 'label': '打开 / 关闭设置', 'default': 'Esc'},
    {'id': 'video', 'label': '连接 / 断开图传', 'default': 'F9'},
    {'id': 'window_fullscreen', 'label': '页面全屏', 'default': 'F10'},
    {'id': 'video_fullscreen', 'label': '图传全屏', 'default': 'F11'},
    {'id': 'screenshot', 'label': '一键截图', 'default': 'F12'},
    {'id': 'record_video', 'label': '开始 / 停止录屏', 'default': 'F7'},
    {'id': 'telemetry', 'label': '实时性能浮层', 'default': 'F6'},
)

DEFAULT_SHORTCUTS: dict[str, str] = {spec['id']: spec['default'] for spec in ACTION_SPECS}
ACTION_LABELS: dict[str, str] = {spec['id']: spec['label'] for spec in ACTION_SPECS}

ROBOT_CONTROL_KEYS: frozenset[str] = frozenset({
    'W', 'S', 'A', 'D', 'Q', 'E', 'R', 'F', 'G', 'Z', 'X', 'C', 'V', 'B',
})

_MODIFIER_ORDER: tuple[str, ...] = ('Ctrl', 'Alt', 'Shift')
_MODIFIER_ALIASES: dict[str, str] = {
    'ctrl': 'Ctrl',
    'control': 'Ctrl',
    'alt': 'Alt',
    'shift': 'Shift',
}

_PUNCTUATION_KEYS: tuple[str, ...] = (
    '-', '=', '[', ']', '\\', ';', "'", ',', '.', '/', '`',
)

_KEY_ALIASES: dict[str, str] = {
    'esc': 'Esc',
    'escape': 'Esc',
    'tab': 'Tab',
    'space': 'Space',
    'spacebar': 'Space',
    'insert': 'Insert',
    'ins': 'Insert',
    'delete': 'Delete',
    'del': 'Delete',
    'home': 'Home',
    'end': 'End',
    'pageup': 'PageUp',
    'pgup': 'PageUp',
    'page_up': 'PageUp',
    'pagedown': 'PageDown',
    'pgdn': 'PageDown',
    'pgdown': 'PageDown',
    'page_down': 'PageDown',
    'pause': 'Pause',
    'print': 'Print',
    'printscreen': 'Print',
    'prtsc': 'Print',
    'backspace': 'Backspace',
    'bksp': 'Backspace',
}
for _index in range(1, 13):
    _KEY_ALIASES[f'f{_index}'] = f'F{_index}'
for _digit in '0123456789':
    _KEY_ALIASES[_digit] = _digit
for _letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
    _KEY_ALIASES[_letter.lower()] = _letter
for _symbol in _PUNCTUATION_KEYS:
    _KEY_ALIASES[_symbol] = _symbol

# Stable Qt::Key and Qt::KeyboardModifier numeric constants so this module
# works identically with PySide6 enums, plain integer bitmasks, and headless CLI.
_QT_SHIFT_MODIFIER = 0x02000000
_QT_CONTROL_MODIFIER = 0x04000000
_QT_ALT_MODIFIER = 0x08000000
_QT_META_MODIFIER = 0x10000000

_QT_KEY_BACKTAB = 0x01000002

_QT_BARE_MODIFIER_KEYS: frozenset[int] = frozenset({
    0x01000020,  # Key_Shift
    0x01000021,  # Key_Control
    0x01000022,  # Key_Meta
    0x01000023,  # Key_Alt
    0x01001103,  # Key_AltGr
    0x01000053,  # Key_Super_L
    0x01000054,  # Key_Super_R
})

_QT_KEY_MAP: dict[int, str] = {
    0x01000000: 'Esc',        # Key_Escape
    0x01000001: 'Tab',        # Key_Tab
    _QT_KEY_BACKTAB: 'Tab',   # Key_Backtab (Shift+Tab)
    0x01000003: 'Backspace',  # Key_Backspace
    0x01000006: 'Insert',     # Key_Insert
    0x01000007: 'Delete',     # Key_Delete
    0x01000008: 'Pause',      # Key_Pause
    0x01000009: 'Print',      # Key_Print
    0x01000010: 'Home',       # Key_Home
    0x01000011: 'End',        # Key_End
    0x01000016: 'PageUp',     # Key_PageUp
    0x01000017: 'PageDown',   # Key_PageDown
    0x20: 'Space',            # Key_Space
}
for _index in range(1, 13):
    _QT_KEY_MAP[0x01000030 + _index - 1] = f'F{_index}'
for _char in '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ':
    _QT_KEY_MAP[ord(_char)] = _char
for _symbol in _PUNCTUATION_KEYS:
    _QT_KEY_MAP[ord(_symbol)] = _symbol


def _enum_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return int(value)
    raw = getattr(value, 'value', None)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _parse_shortcut(text: object) -> tuple[tuple[str, ...], str] | None:
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped:
        return None
    parts = [part.strip() for part in stripped.split('+')]
    if any(not part for part in parts):
        return None
    *mod_parts, key_part = parts
    modifiers: set[str] = set()
    for part in mod_parts:
        modifier = _MODIFIER_ALIASES.get(part.lower())
        if modifier is None:
            return None
        modifiers.add(modifier)
    base = _KEY_ALIASES.get(key_part.lower())
    if base is None:
        return None
    ordered_mods = tuple(mod for mod in _MODIFIER_ORDER if mod in modifiers)
    return ordered_mods, base


def normalize_shortcut(text: str) -> str | None:
    """Parse and canonicalize a shortcut string, or return None if invalid."""
    parsed = _parse_shortcut(text)
    if parsed is None:
        return None
    modifiers, base = parsed
    return '+'.join((*modifiers, base))


def format_qt_event(key: int, modifiers: object = 0) -> str | None:
    """Convert a Qt key + modifiers pair into a canonical shortcut string."""
    key_int = _enum_int(key)
    mod_mask = _enum_int(modifiers)
    if key_int is None or mod_mask is None:
        return None
    if key_int in _QT_BARE_MODIFIER_KEYS:
        return None
    if mod_mask & _QT_META_MODIFIER:
        return None
    base = _QT_KEY_MAP.get(key_int)
    if base is None:
        return None
    parts: list[str] = []
    if mod_mask & _QT_CONTROL_MODIFIER:
        parts.append('Ctrl')
    if mod_mask & _QT_ALT_MODIFIER:
        parts.append('Alt')
    if (mod_mask & _QT_SHIFT_MODIFIER) or key_int == _QT_KEY_BACKTAB:
        parts.append('Shift')
    parts.append(base)
    return normalize_shortcut('+'.join(parts))


def validate_shortcut_binding(
    action: str,
    binding: str,
    current_map: Mapping[str, str] | None,
) -> tuple[bool, str]:
    """Validate a candidate shortcut binding for an action against current bindings."""
    if action not in DEFAULT_SHORTCUTS:
        return False, '未知的快捷键动作'
    parsed = _parse_shortcut(binding)
    if parsed is None:
        return False, '不支持该按键作为快捷键'
    modifiers, base = parsed
    canonical = '+'.join((*modifiers, base))
    if base in ROBOT_CONTROL_KEYS and 'Alt' not in modifiers:
        return False, '该按键属于机器人控制键，请改用功能键（如 F1–F12）或搭配 Alt 组合键'
    if isinstance(current_map, Mapping):
        for other_action, other_binding in current_map.items():
            if other_action == action or other_action not in ACTION_LABELS:
                continue
            if normalize_shortcut(other_binding) == canonical:
                other_label = ACTION_LABELS[other_action]
                return False, f'{canonical} 已被「{other_label}」占用，请更换其他按键'
    return True, canonical


def sanitize_shortcuts(raw: object) -> dict[str, str]:
    """Return a complete, conflict-free shortcut map recovering cleanly from raw input."""
    candidates: dict[str, str] = {}
    if isinstance(raw, Mapping):
        for spec in ACTION_SPECS:
            action = spec['id']
            if action not in raw:
                continue
            ok, result = validate_shortcut_binding(action, raw[action], candidates)
            if ok:
                candidates[action] = result
    while True:
        fixed_defaults = {
            DEFAULT_SHORTCUTS[action]
            for action in DEFAULT_SHORTCUTS
            if action not in candidates
        }
        conflicts = [
            action for action, binding in candidates.items()
            if binding in fixed_defaults
        ]
        if not conflicts:
            break
        for action in conflicts:
            del candidates[action]
    return {
        spec['id']: candidates.get(spec['id'], spec['default'])
        for spec in ACTION_SPECS
    }
