"""Atomic preferences, including migration from the old device-named folder."""
import json
import os
from pathlib import Path
import sys
import tempfile
import queue
import threading

THEMES = ('light', 'dark')


def preference_path():
    override = os.environ.get('ROBOMASTER_CONFIG_DIR') or os.environ.get('RCN3_CONFIG_DIR')
    if override:
        root = Path(override)
    elif sys.platform == 'win32':
        root = Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')/'RoboMasterDual'
    else:
        root = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')/'robomaster-dual'
    return root/'ui-settings.json'


def _legacy_path():
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')/'RoboMasterRCN3/ui-settings.json'
    return preference_path()


def _validated(values):
    if not isinstance(values, dict):
        values = {}
    theme = values.get('theme')
    return {'version': 2, 'theme': theme if isinstance(theme, str) and theme in THEMES else 'light',
            'reduce_motion': values.get('reduce_motion') is True}


def load_preferences():
    path = preference_path()
    migrating = not path.exists() and not (os.environ.get('ROBOMASTER_CONFIG_DIR') or os.environ.get('RCN3_CONFIG_DIR'))
    source = _legacy_path() if migrating else path
    try:
        result = _validated(json.loads(source.read_text(encoding='utf-8')))
        if migrating and source != path:
            try:
                save_preferences(result['theme'], result['reduce_motion'])
            except OSError:
                pass
        return result
    except (OSError, ValueError):
        return _validated({})


def save_preferences(theme, reduce_motion=False, *, destination=None):
    if not isinstance(theme, str) or theme not in THEMES:
        raise ValueError('主题必须为 light 或 dark')
    destination = Path(destination) if destination is not None else preference_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=destination.parent,
                                         prefix='.ui-settings-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({'version': 2, 'theme': theme, 'reduce_motion': bool(reduce_motion)}, stream)
            stream.write('\n')
        os.replace(temporary, destination)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def load_theme():
    return load_preferences()['theme']


def save_theme(theme):
    save_preferences(theme, load_preferences()['reduce_motion'])


class PreferenceWriter:
    """One atomic writer; a pending request is replaced by the newest choice."""
    def __init__(self, destination=None, saver=None):
        self.destination = Path(destination) if destination is not None else preference_path()
        self._save = saver or save_preferences
        self._condition = threading.Condition()
        self._pending = None
        self._closing = False
        self._thread = None
        self.errors = queue.SimpleQueue()

    @property
    def alive(self):
        return self._thread is not None and self._thread.is_alive()

    def submit(self, theme, reduce_motion):
        with self._condition:
            if self._closing:
                return
            self._pending = (theme, reduce_motion)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name='ui-preferences-writer', daemon=True)
                self._thread.start()
            self._condition.notify()

    def _run(self):
        while True:
            with self._condition:
                while self._pending is None and not self._closing:
                    self._condition.wait()
                if self._pending is None:
                    return
                values, self._pending = self._pending, None
            try:
                self._save(*values, destination=self.destination)
            except OSError as error:
                self.errors.put(str(error))

    def close(self, timeout=3):
        with self._condition:
            self._closing = True
            self._condition.notify()
        if self._thread is not None:
            self._thread.join(timeout)
        return not self.alive
