"""Qt Quick desktop shell; protocol writers and video decoding stay on workers."""
from dataclasses import dataclass
import ctypes
import math
import os
from pathlib import Path
import queue
import sys
import threading
import time

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer, QUrl, Qt, QEvent, QRectF, QSizeF
from PySide6.QtGui import QGuiApplication, QFont, QIcon, QImage, QPixmap, QCursor, QDesktopServices
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import (
    QQuickItem,
    QQuickWindow,
    QSGRendererInterface,
    QSGSimpleTextureNode,
    QSGTexture,
)
from . import __version__
from .appearance import load_preferences, PreferenceWriter
from .controller import DualController
from .devices import discover
from .input import InputBuffer
from .media import VideoRecorder, default_capture_dir, save_screenshot_async
from .protocol import DEFAULT_BAUD, DEFAULT_RATE, Key
from .relative_input import relative_motion
from .settings_store import (
    VALID_CROSSHAIR_COLORS,
    VALID_DECODE_MODES,
    VALID_VIDEO_FITS,
    WorkspaceSettingsWriter,
    load_workspace_settings,
)
from .shortcuts import (
    ACTION_LABELS,
    ACTION_SPECS,
    DEFAULT_SHORTCUTS,
    format_qt_event,
    validate_shortcut_binding,
)
from .updater import (
    LATEST_RELEASE_PAGE_URL,
    UpdateCancelled,
    UpdateInfo,
    apply_prepared_update,
    check_for_updates,
    detect_install_environment,
    download_and_verify_update,
    safe_release_url,
)

VIDEO_QUALITIES = [('原始', None), ('540p', (960, 540)), ('720p', (1280, 720)), ('1080p', (1920, 1080))]
DISPLAY_RATES = [15, 30, 60]
DECODE_MODE_LABELS = {
    'auto': '自动（智能选优 · 推荐）',
    'software': '多核软解（低延迟 · 0 帧缓冲）',
    'fast': '极速软解（弱机高帧率）',
    'hardware': '硬件解码（GPU · d3d11va / vaapi）',
}


def _format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f'{hours:02d}:{minutes:02d}:{secs:02d}'
    return f'{minutes:02d}:{secs:02d}'


def _format_bytes_mb(value: int) -> str:
    return f'{value / (1024 * 1024):.1f} MB'


def _format_speed(bps: float) -> str:
    if bps >= 1024 * 1024:
        return f'{bps / (1024 * 1024):.1f} MB/s'
    if bps >= 1024:
        return f'{bps / 1024:.0f} KB/s'
    return ''


def _format_decode_label(backend: str, fallback: bool = False) -> tuple[str, bool, str]:
    if backend and backend not in ('software', 'software_fast', 'custom'):
        return f'硬件 ({backend})', True, '硬解'
    threads = min(6, max(2, (os.cpu_count() or 4) // 2)) if (os.cpu_count() or 4) > 2 else (os.cpu_count() or 1)
    if backend == 'software_fast':
        return f'极速软解 ({threads}T)', False, '极速软解'
    if fallback:
        return f'多核软解 ({threads}T · 回退)', False, '多核软解'
    return f'多核软解 ({threads}T)', False, '多核软解'


def _set_windows_app_id() -> None:
    if sys.platform != 'win32':
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('RoboMaster.Dual.Desktop')
    except Exception:
        pass


def _apply_windows_rounded_corners(window) -> None:
    if sys.platform != 'win32':
        return
    try:
        hwnd = int(window.winId())
        pref = ctypes.c_int(2)  # DWMWCP_ROUND on Windows 11; ignored cleanly on Windows 10.
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), ctypes.c_uint(33), ctypes.byref(pref), ctypes.sizeof(pref),
        )
    except Exception:
        pass


def _load_app_icon() -> QIcon:
    icon = QIcon()
    icon_path = Path(__file__).parent / 'qml/icons/app-icon.png'
    if not icon_path.is_file():
        return icon
    source = QImage(str(icon_path))
    if source.isNull():
        return icon
    for size in (16, 24, 32, 48, 64, 128, 256):
        scaled = source.scaled(
            size, size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        icon.addPixmap(QPixmap.fromImage(scaled))
    return icon


@dataclass
class Options:
    port: str | None = None
    baud: int = DEFAULT_BAUD
    rate: float = DEFAULT_RATE
    gain: float = 1.0
    wheel_gain: float = 100.0
    invert_y: bool = True
    demo: bool = False
    record: str | None = None
    smoke_seconds: float = 0.0
    profile: str = 'auto'
    video: bool = True
    video_file: str | None = None
    usb_bus: int | None = None
    usb_address: int | None = None
    dt07_port: str | None = None
    vt13_port: str | None = None
    theme: str | None = None
    software_rendering: bool = False
    rcn3_port: str | None = None
    gain_explicit: bool = False
    wheel_gain_explicit: bool = False
    invert_y_explicit: bool = False

    def __post_init__(self):
        self.profile = 'vt13' if self.profile == 'rcn3' else self.profile
        if self.profile not in ('auto', 'dt07', 'vt13'):
            raise ValueError('协议须为 auto、dt07 或 vt13')
        if self.vt13_port and self.rcn3_port and self.vt13_port != self.rcn3_port:
            raise ValueError('--vt13-port 与旧端口参数冲突')
        self.vt13_port = self.vt13_port or self.rcn3_port
        if self.theme is not None and self.theme not in ('light', 'dark'):
            raise ValueError('主题必须为 light 或 dark')
        if not math.isfinite(self.smoke_seconds) or self.smoke_seconds < 0:
            raise ValueError('自动检查时间须为非负数')
        if self.smoke_seconds and not self.demo:
            raise ValueError('界面自动检查必须与 --demo 一起使用')


class VideoItem(QQuickItem):
    """GPU-textured video viewport (eliminates GUI-thread CPU QPainter scaling)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFlag(QQuickItem.Flag.ItemHasContents, True)
        self.setClip(True)
        self.image = QImage()
        self.latest_rgb = None
        self.sequence = None
        self.smooth_scaling = True
        self.fit_mode = 'contain'
        self._texture_dirty = False

    def set_fit_mode(self, mode):
        if mode in VALID_VIDEO_FITS and mode != self.fit_mode:
            self.fit_mode = mode
            self.update()

    def present(self, frame):
        if frame is None:
            self.image = QImage()
            self.latest_rgb = None
            self.sequence = None
        else:
            self.image = QImage(frame.rgb, frame.width, frame.height,
                                frame.width * 3, QImage.Format.Format_RGB888).copy()
            self.latest_rgb = (frame.rgb, frame.width, frame.height)
            self.sequence = frame.seq
        self._texture_dirty = True
        self.update()

    def updatePaintNode(self, old_node, _data):
        if self.image.isNull() or self.width() <= 0 or self.height() <= 0:
            self._texture_dirty = False
            return None
        window = self.window()
        if window is None:
            return old_node
        node = old_node if isinstance(old_node, QSGSimpleTextureNode) else QSGSimpleTextureNode()
        node.setOwnsTexture(True)
        if self._texture_dirty or node.texture() is None:
            texture = window.createTextureFromImage(self.image)
            if texture is None:
                return None
            node.setTexture(texture)
            self._texture_dirty = False
        filtering = QSGTexture.Filtering.Linear if self.smooth_scaling else QSGTexture.Filtering.Nearest
        if node.filtering() != filtering:
            node.setFiltering(filtering)
        aspect = (Qt.AspectRatioMode.KeepAspectRatioByExpanding
                  if self.fit_mode == 'cover'
                  else Qt.AspectRatioMode.KeepAspectRatio)
        size = QSizeF(self.image.size()).scaled(self.width(), self.height(), aspect)
        node.setRect(QRectF(
            (self.width() - size.width()) / 2.0,
            (self.height() - size.height()) / 2.0,
            size.width(),
            size.height(),
        ))
        return node


class Bridge(QObject):
    changed = Signal()

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.snapshot = {}
        self.state_reads = 0

    @Property('QVariantMap', notify=changed)
    def state(self):
        self.state_reads += 1
        return self.snapshot

    def publish(self):
        owner = self.owner
        status = owner.controller.status if owner.controller else None
        active = status.active_source if status else None
        video = owner.video.status if owner.video else None

        def link(profile):
            value = getattr(status, profile) if status else None
            return {'phase': value.phase if value else 'absent', 'path': value.path if value else '',
                    'error': value.error if value else '', 'enabled': value.enabled if value else True}

        active_link = getattr(status, active) if status and active else None
        if video:
            decode_backend = video.decode_backend
        elif owner.decode_mode == 'fast':
            decode_backend = 'software_fast'
        elif owner.decode_mode == 'software':
            decode_backend = 'software'
        else:
            decode_backend = owner.last_decode_backend
        decode_fallback = bool(video.decode_fallback) if video else False
        decode_label, decode_hw, decode_short = _format_decode_label(decode_backend, decode_fallback)
        source_size = f'{video.source_width} × {video.source_height}' if video and video.source_width else ''
        display_size = (f'{owner.video_item.image.width()} × {owner.video_item.image.height()}'
                        if owner.video_item and not owner.video_item.image.isNull() else '')
        recording = owner.recorder.recording
        recording_text = _format_duration(owner.recorder.elapsed) if recording else '00:00'

        state = {
            'version': __version__, 'theme': owner.theme, 'reduceMotion': owner.reduce_motion,
            'software': owner.software, 'demo': owner.options.demo, 'capturing': owner.capture,
            'fullscreen': owner.video_fullscreen, 'windowFullscreen': owner.window_fullscreen,
            'settingsOpen': owner.settings_open, 'tab': owner.settings_tab,
            'ready': bool(active and not status.switching), 'source': active or '',
            'routeMessage': status.message if status else '正在准备界面…',
            'notice': owner.message, 'noticeError': owner.error,
            'noticeLevel': owner.notice_level, 'noticeVisible': owner.notice_visible,
            'dt07': link('dt07'), 'vt13': link('vt13'), 'ports': owner.devices,
            'dt07Port': owner.values['dt07_port'], 'vt13Port': owner.values['vt13_port'],
            'gain': owner.values['gain'], 'gainX': owner.values['gain_x'], 'gainY': owner.values['gain_y'],
            'gainXNum': round(owner.inputs.gain_x, 3), 'gainYNum': round(owner.inputs.gain_y, 3),
            'linkGain': owner.link_gain,
            'wheel': owner.values['wheel'], 'wheelNum': round(owner.inputs.wheel_gain, 2),
            'invertY': owner.inputs.invert_y,
            'quality': owner.video_quality, 'fps': owner.display_fps,
            'videoFit': owner.video_fit,
            'decodeMode': owner.decode_mode,
            'decodeBackend': decode_backend,
            'decodeLabel': decode_label,
            'decodeShort': decode_short,
            'decodeHardware': decode_hw,
            'hwDecoders': list(owner.hw_decoders),
            'showTelemetry': owner.show_telemetry,
            'telemetry': {
                'videoFps': round(owner._video_fps, 1),
                'bitrateMbps': round(owner._video_bitrate_mbps, 2),
                'sourceSize': source_size or '--',
                'displaySize': display_size or '--',
                'resyncs': video.resyncs if video else 0,
                'decodeErrors': video.decode_errors if video else 0,
                'decodeLabel': decode_label,
                'decodeHardware': decode_hw,
                'controlSource': active.upper() if active else '未连接',
                'controlPort': active_link.path if active_link else '',
                'controlHz': round(owner._control_hz, 1),
                'capturing': owner.capture,
                'videoPhase': video.phase if video else 'disconnected',
            },
            'crosshair': {
                'enabled': owner.crosshair_enabled,
                'scale': round(owner.crosshair_scale, 2),
                'opacity': round(owner.crosshair_opacity, 2),
                'offsetX': owner.crosshair_offset_x,
                'offsetY': owner.crosshair_offset_y,
                'color': owner.crosshair_color,
            },
            'recording': recording,
            'recordingStopping': owner._recording_stopping,
            'recordingText': recording_text,
            'shortcuts': dict(owner.shortcuts),
            'shortcutList': [
                {'id': spec['id'], 'label': spec['label'],
                 'key': owner.shortcuts.get(spec['id'], spec['default']),
                 'default': spec['default']}
                for spec in ACTION_SPECS
            ],
            'recordingShortcut': owner.recording_shortcut or '',
            'videoRunning': bool(owner.video and owner.video.alive and not owner._video_stopping),
            'videoPhase': video.phase if video else 'disconnected',
            'videoMessage': video.error or video.message if video else owner.video_message,
            'videoFrames': video.frames_decoded if video else 0,
            'videoSize': source_size,
            'hasFrame': not owner.video_item.image.isNull() if owner.video_item else False,
            'keyNames': list(status.state.keys) if status and owner.capture else [],
            'frames': status.frames if status else 0,
            'update': {
                'phase': owner.update_phase,
                'current': __version__,
                'latest': owner.update_latest,
                'url': owner.update_url,
                'message': owner.update_message,
                'detail': owner.update_detail,
                'progress': round(owner.update_progress, 4),
                'canAutoUpdate': owner.install_env.can_auto_update,
                'autoUpdateReason': owner.install_env.reason,
                'busy': owner.update_phase in ('checking', 'downloading', 'verifying', 'extracting', 'installing'),
                'bannerVisible': bool(
                    owner.update_phase in ('available', 'downloading', 'verifying', 'extracting', 'installing')
                    and not owner.update_banner_dismissed
                    and not owner.capture
                ),
            },
        }
        if state != self.snapshot:
            self.snapshot = state
            self.changed.emit()

    @Slot()
    def toggleTheme(self):
        self.owner.set_theme('dark' if self.owner.theme == 'light' else 'light')

    @Slot(str)
    def setTheme(self, value):
        self.owner.set_theme(value)

    @Slot(bool)
    def setReduceMotion(self, value):
        self.owner.reduce_motion = value
        self.owner.save_preferences()
        self.publish()

    @Slot()
    def toggleSettings(self):
        self.owner.toggle_settings()

    @Slot(str)
    def openSettingsTab(self, tab):
        self.owner.open_settings_tab(tab)

    @Slot()
    def drawerClosed(self):
        self.owner.drawer_closed()

    @Slot(str)
    def setTab(self, tab):
        if tab in ('devices', 'input', 'display'):
            if self.owner.recording_shortcut:
                self.owner.cancel_shortcut_recording()
            self.owner.settings_tab = tab
            self.publish()

    @Slot()
    def toggleCapture(self):
        self.owner.toggle_capture()

    @Slot()
    def toggleVideo(self):
        self.owner.toggle_video()

    @Slot()
    def toggleFullscreen(self):
        self.owner.toggle_video_fullscreen()

    @Slot(bool)
    def setFullscreen(self, value):
        self.owner.set_video_fullscreen(value)

    @Slot()
    def toggleVideoFullscreen(self):
        self.owner.toggle_video_fullscreen()

    @Slot()
    def toggleWindowFullscreen(self):
        self.owner.toggle_window_fullscreen()

    @Slot()
    def checkUpdates(self):
        self.owner.check_updates(manual=True)

    @Slot()
    def openUpdateUrl(self):
        self.owner.open_update_url()

    @Slot()
    def startAutoUpdate(self):
        self.owner.start_auto_update()

    @Slot()
    def cancelAutoUpdate(self):
        self.owner.cancel_auto_update()

    @Slot()
    def dismissUpdateBanner(self):
        self.owner.dismiss_update_banner()

    @Slot()
    def requestKeyframe(self):
        self.owner.request_keyframe()

    @Slot()
    def refreshPorts(self):
        self.owner.refresh()

    @Slot(str, str)
    def setPort(self, profile, value):
        if profile in ('dt07', 'vt13'):
            self.owner.values[profile+'_port'] = value.strip()
            self.publish()

    @Slot(str)
    def toggleLink(self, profile):
        self.owner.toggle_link(profile)

    @Slot(str, str, bool)
    def applyInput(self, gain, wheel, invert):
        self.owner.apply_input(gain, wheel, invert)

    @Slot(str, str, str, bool, bool)
    def applyInputAxes(self, gain_x, gain_y, wheel, invert, link_gain):
        self.owner.apply_input_axes(gain_x, gain_y, wheel, invert, link_gain)

    @Slot(int)
    def setQuality(self, index):
        if index in range(len(VIDEO_QUALITIES)):
            self.owner.video_quality = index
            if self.owner.video:
                self.owner.video.set_display_size(VIDEO_QUALITIES[index][1])
            self.owner.save_workspace()
            self.publish()

    @Slot(int)
    def setFps(self, value):
        if value in DISPLAY_RATES:
            self.owner.display_fps = value
            self.owner.video_timer.setInterval(round(1000/value))
            if self.owner.video and not self.owner.recorder.recording:
                self.owner.video.set_target_fps(value)
            self.owner.save_workspace()
            self.publish()

    @Slot(str)
    def setVideoFit(self, mode):
        self.owner.set_video_fit(mode)

    @Slot(str)
    def setDecodeMode(self, mode):
        self.owner.set_decode_mode(mode)

    @Slot()
    def toggleTelemetry(self):
        self.owner.toggle_telemetry()

    @Slot(bool)
    def setShowTelemetry(self, value):
        self.owner.set_show_telemetry(value)

    @Slot(bool, float, int, int, str)
    def setCrosshair(self, enabled, opacity, offset_x, offset_y, color):
        self.owner.set_crosshair(enabled, opacity, offset_x, offset_y, color)

    @Slot(float)
    def setCrosshairScale(self, scale):
        self.owner.set_crosshair_scale(scale)

    @Slot()
    def resetCrosshairOffset(self):
        self.owner.set_crosshair(
            self.owner.crosshair_enabled, self.owner.crosshair_opacity,
            0, 0, self.owner.crosshair_color,
        )

    @Slot()
    def takeScreenshot(self):
        self.owner.take_screenshot()

    @Slot()
    def toggleRecording(self):
        self.owner.toggle_recording()

    @Slot()
    def openCaptureDir(self):
        self.owner.open_capture_dir()

    @Slot(str)
    def startShortcutRecording(self, action):
        self.owner.start_shortcut_recording(action)

    @Slot()
    def cancelShortcutRecording(self):
        self.owner.cancel_shortcut_recording()

    @Slot()
    def resetShortcuts(self):
        self.owner.reset_shortcuts()


class App(QObject):
    def __init__(self, options: Options, controller_factory=None, motion_factory=None,
                 update_checker=None, url_opener=None, capture_dir=None,
                 update_downloader=None, update_applier=None, install_env=None):
        super().__init__()
        if sys.platform.startswith('linux') and os.environ.get('DISPLAY'):
            os.environ.setdefault('QT_QPA_PLATFORM', 'xcb')
        if sys.platform == 'win32':
            # Prevent Windows DWM / AMD D3D11 FLIP_DISCARD DirectFlip fullscreen blackout stalls.
            os.environ.setdefault('QT_D3D_NO_FLIP', '1')
        os.environ.setdefault('QT_QUICK_CONTROLS_STYLE', 'Basic')
        # Python-painted items share the GUI thread; avoid a render-thread/GIL
        # lock inversion during native resize, capture and window screenshots.
        os.environ.setdefault('QSG_RENDER_LOOP', 'basic')
        self.software = options.software_rendering or os.environ.get('QT_QUICK_BACKEND') == 'software'
        if self.software:
            os.environ['QT_QUICK_BACKEND'] = 'software'
            if QGuiApplication.instance() is None:
                QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        _set_windows_app_id()
        self.qt = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
        self.qt.setApplicationName('RoboMaster Dual')
        self.qt.setApplicationVersion(__version__)
        self.qt.setOrganizationName('RoboMasterDual')
        self.qt.setFont(QFont('Microsoft YaHei UI' if sys.platform == 'win32' else 'Noto Sans CJK SC', 10))
        self.app_icon = _load_app_icon()
        if not self.app_icon.isNull():
            self.qt.setWindowIcon(self.app_icon)
        self.options = options

        # Load persisted preferences and workspace settings; explicit CLI flags win.
        preferences = load_preferences()
        workspace = load_workspace_settings()
        use_cli_gain = options.gain_explicit or options.gain != 1.0
        use_cli_wheel = options.wheel_gain_explicit or options.wheel_gain != 100.0
        use_cli_invert = options.invert_y_explicit or not options.invert_y
        gain_x = float(options.gain) if use_cli_gain else float(workspace['gain_x'])
        gain_y = float(options.gain) if use_cli_gain else float(workspace['gain_y'])
        wheel_gain = float(options.wheel_gain) if use_cli_wheel else float(workspace['wheel_gain'])
        invert_y = bool(options.invert_y) if use_cli_invert else bool(workspace['invert_y'])
        self.link_gain = True if use_cli_gain else bool(workspace['link_gain'])
        self.inputs = InputBuffer(gain_x, invert_y, wheel_gain, gain_y=gain_y)

        # First-time PyAV/FFmpeg imports can hold the Python interpreter lock.
        # Warm the CPU decoder before any controller can be armed; no USB opens.
        self._video_preload_error = ''
        self.hw_decoders = []
        try:
            from .video import _decoder, available_hw_decoders
            _decoder()
            self.hw_decoders = available_hw_decoders()
        except Exception as error:
            self._video_preload_error = str(error)

        self.controller_factory = controller_factory or DualController
        self.motion_factory = motion_factory or relative_motion
        self.update_checker = update_checker or check_for_updates
        self.update_downloader = update_downloader or download_and_verify_update
        self.update_applier = update_applier or apply_prepared_update
        self.install_env = install_env or detect_install_environment()
        self.url_opener = url_opener or (lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.capture_dir = Path(capture_dir) if capture_dir is not None else None
        self.controller = self.video = self.motion = None
        self.theme = options.theme or preferences['theme']
        self.reduce_motion = preferences['reduce_motion']
        self.settings_open = False
        self.settings_tab = 'devices'
        self.window_fullscreen = False
        self.video_fullscreen = False
        self._restore_maximized = False
        self._video_return_to_window_fullscreen = False
        self._fullscreen_observed = False
        self.capture = False
        self._resume_capture = False
        self._closing_for_capture = False
        self._closing = False
        self._initialized = False
        self._backend_pending = False
        self._last_route_generation = None
        self._observed_route_generation = None
        self._observed_route_source = None
        self._observed_decode_fallback = False
        self._physical_keys = {}
        self._physical_buttons = set()
        self._consumed_shortcut_keys = set()
        self._ports_queue = queue.SimpleQueue()
        self._scan_thread = None
        self._update_queue = queue.SimpleQueue()
        self._update_thread = None
        self._update_download_queue = queue.SimpleQueue()
        self._update_download_thread = None
        self._update_cancel = threading.Event()
        self._media_queue = queue.SimpleQueue()
        self.update_phase = 'idle'
        self.update_latest = ''
        self.update_url = LATEST_RELEASE_PAGE_URL
        self.update_message = f'当前版本 v{__version__} · 点击检查 GitHub 更新'
        self.update_detail = ''
        self.update_progress = -1.0
        self.update_banner_dismissed = False
        self.devices = []
        self.values = {
            'dt07_port': options.dt07_port or (options.port if options.profile == 'dt07' else '') or '',
            'vt13_port': options.vt13_port or (options.port if options.profile != 'dt07' else '') or '',
            'gain': f'{gain_x:g}',
            'gain_x': f'{gain_x:g}',
            'gain_y': f'{gain_y:g}',
            'wheel': f'{wheel_gain:g}',
        }
        self.running = True
        self.shortcuts = dict(workspace['shortcuts'])
        self.recording_shortcut = None
        self.message = f'连接设备后，按 {self.shortcuts["capture"]} 开始键鼠控制'
        self.error = False
        self.notice_level = 'info'
        self.notice_visible = False
        self._notice_until = 0.0

        self.preferences_writer = PreferenceWriter()
        self._preferences_dirty = False
        self.preferences_timer = QTimer(self)
        self.preferences_timer.setSingleShot(True)
        self.preferences_timer.setInterval(120)
        self.preferences_timer.timeout.connect(self._persist_preferences)

        self.workspace_writer = WorkspaceSettingsWriter()
        self._workspace_dirty = False
        self.workspace_timer = QTimer(self)
        self.workspace_timer.setSingleShot(True)
        self.workspace_timer.setInterval(150)
        self.workspace_timer.timeout.connect(self._persist_workspace)

        self.video_message = self._video_preload_error or '图传未连接'
        self.video_quality = int(workspace['video_quality'])
        self.display_fps = int(workspace['display_fps'])
        self.video_fit = str(workspace['video_fit'])
        self.decode_mode = str(workspace['decode_mode'])
        self.last_decode_backend = 'software'
        self.show_telemetry = bool(workspace['show_telemetry'])
        self.crosshair_enabled = bool(workspace['crosshair_enabled'])
        self.crosshair_scale = float(workspace['crosshair_scale'])
        self.crosshair_opacity = float(workspace['crosshair_opacity'])
        self.crosshair_offset_x = int(workspace['crosshair_offset_x'])
        self.crosshair_offset_y = int(workspace['crosshair_offset_y'])
        self.crosshair_color = str(workspace['crosshair_color'])
        self.window_width = int(workspace['window_width'])
        self.window_height = int(workspace['window_height'])
        self.window_maximized = bool(workspace['window_maximized'])

        self._video_stopping = False
        self._video_resync = None
        self._latest_frame = None
        self.video_item = None
        self.recorder = VideoRecorder()
        self._recording_stopping = False

        # Telemetry rolling metrics (updated every ~0.5s in _poll)
        now = time.monotonic()
        self._telemetry_at = now
        self._telemetry_video_frames = 0
        self._telemetry_video_bytes = 0
        self._telemetry_ctrl_frames = 0
        self._video_fps = 0.0
        self._video_bitrate_mbps = 0.0
        self._control_hz = 0.0

        self.bridge = Bridge(self)
        self.bridge.publish()
        qmlRegisterType(VideoItem, 'RoboMaster', 1, 0, 'VideoSurface')
        self.engine = QQmlApplicationEngine(self)
        # Destroy QML contexts before their bridge, including interpreter exit.
        self.bridge.setParent(self.engine)
        self.qml_errors = []
        self.engine.warnings.connect(lambda errors: self.qml_errors.extend(error.toString() for error in errors))
        self.engine.rootContext().setContextProperty('bridge', self.bridge)
        self.engine.load(QUrl.fromLocalFile(str(Path(__file__).parent/'qml/Main.qml')))
        if not self.engine.rootObjects():
            raise RuntimeError('Qt Quick 界面加载失败：'+'; '.join(self.qml_errors))
        self.window = self.engine.rootObjects()[0]
        if sys.platform == 'win32':
            # Prevent Windows DWM / Direct3D11 exclusive-fullscreen scanout blackout on F10/F11.
            self.window.setProperty('_q_has_border_in_fullscreen', True)
        if not self.app_icon.isNull():
            self.window.setIcon(self.app_icon)
        self.video_item = self.window.findChild(VideoItem, 'videoSurface')
        self.video_item.fit_mode = self.video_fit
        # The software renderer uses fast scaling to keep input service timely.
        self.video_item.smooth_scaling = not self.software
        self.video_item.setSmooth(not self.software)
        self._apply_saved_window_geometry()
        _apply_windows_rounded_corners(self.window)
        self.window.activeChanged.connect(self._focus_changed)
        self.window.visibilityChanged.connect(self._visibility_changed)
        self.window.widthChanged.connect(self._geometry_changed)
        self.window.heightChanged.connect(self._geometry_changed)
        self.window.screenChanged.connect(self._geometry_changed)
        self.window.closing.connect(self._on_window_closing)
        self.window.sceneGraphError.connect(self._render_error)
        self.window.frameSwapped.connect(self._first_frame)
        self.qt.installEventFilter(self)
        self.qt.aboutToQuit.connect(self.close)
        self.heartbeat_timer = QTimer(self)
        self.heartbeat_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.heartbeat_timer.setInterval(8)
        self.heartbeat_timer.timeout.connect(self._heartbeat)
        self.status_timer = QTimer(self)
        self.status_timer.setInterval(33)
        self.status_timer.timeout.connect(self._poll)
        self.video_timer = QTimer(self)
        self.video_timer.setInterval(round(1000 / self.display_fps))
        self.video_timer.timeout.connect(self._present_video)
        self.scan_timer = QTimer(self)
        self.scan_timer.setInterval(1500)
        self.scan_timer.timeout.connect(self.refresh)
        self.heartbeat_timer.start()
        self.status_timer.start()
        self.video_timer.start()
        self.scan_timer.start()
        self.bridge.publish()

    def _apply_saved_window_geometry(self):
        screen = self.window.screen() or self.qt.primaryScreen()
        max_w, max_h = (screen.availableGeometry().width(), screen.availableGeometry().height()) if screen else (3840, 2160)
        width = max(640, min(self.window_width, max_w))
        height = max(480, min(self.window_height, max_h))
        if width != self.window.width() or height != self.window.height():
            self.window.resize(width, height)
        if self.window_maximized and not self.options.smoke_seconds:
            self.window.showMaximized()
        else:
            self.window.show()

    def _workspace_payload(self):
        return {
            'version': 1,
            'gain_x': self.inputs.gain_x,
            'gain_y': self.inputs.gain_y,
            'link_gain': self.link_gain,
            'wheel_gain': self.inputs.wheel_gain,
            'invert_y': self.inputs.invert_y,
            'video_quality': self.video_quality,
            'display_fps': self.display_fps,
            'video_fit': self.video_fit,
            'decode_mode': self.decode_mode,
            'show_telemetry': self.show_telemetry,
            'crosshair_enabled': self.crosshair_enabled,
            'crosshair_scale': self.crosshair_scale,
            'crosshair_opacity': self.crosshair_opacity,
            'crosshair_offset_x': self.crosshair_offset_x,
            'crosshair_offset_y': self.crosshair_offset_y,
            'crosshair_color': self.crosshair_color,
            'window_width': self.window_width,
            'window_height': self.window_height,
            'window_maximized': self.window_maximized,
            'shortcuts': dict(self.shortcuts),
        }

    def save_workspace(self):
        self._workspace_dirty = True
        self.workspace_timer.start()

    def _persist_workspace(self):
        if not self._closing:
            self.workspace_writer.submit(self._workspace_payload())

    @Slot()
    def _first_frame(self):
        if not self._initialized and not self._backend_pending and not self._closing:
            self._backend_pending = True
            QTimer.singleShot(0, self._initialize_backend)

    def _initialize_backend(self):
        if self._initialized or self._closing:
            return
        self._initialized = True
        try:
            self.controller = self.controller_factory(
                self.inputs,
                dt07_port=self.values['dt07_port'] or None, vt13_port=self.values['vt13_port'] or None,
                baud=self.options.baud, rate=self.options.rate,
                log_path=self.options.record, demo=self.options.demo,
            )
            if self.options.profile != 'auto':
                self.controller.disconnect_link('vt13' if self.options.profile == 'dt07' else 'dt07')
            self.controller.start()
            self.refresh()
            if self.options.video or self.options.video_file:
                self.toggle_video()
            if (not self.options.demo and not self.options.smoke_seconds
                    and not os.environ.get('ROBOMASTER_NO_UPDATE_CHECK')):
                self.check_updates(manual=False)
        except (ValueError, OSError, RuntimeError) as error:
            self.tell(str(error), True)
        if self.options.smoke_seconds:
            QTimer.singleShot(round(self.options.smoke_seconds*1000), self.window.close)

    def tell(self, message, error=False, *, level=None, duration=None, show_toast=True):
        resolved = level if level in ('info', 'warning', 'error') else ('error' if error else 'info')
        self.message = message
        self.notice_level = resolved
        self.error = (resolved == 'error')
        self.notice_visible = bool(show_toast and message)
        ttl = duration if duration is not None else (4.5 if resolved in ('error', 'warning') else 2.6)
        self._notice_until = time.monotonic() + ttl
        self.bridge.publish()

    def save_preferences(self):
        self._preferences_dirty = True
        self.preferences_timer.start()

    def _persist_preferences(self):
        if not self._closing:
            self.preferences_writer.submit(self.theme, self.reduce_motion)

    def set_theme(self, theme):
        if theme not in ('light', 'dark'):
            raise ValueError('主题必须为 light 或 dark')
        self.theme = theme
        self.save_preferences()
        self.bridge.publish()

    def refresh(self):
        if self._closing or self._scan_thread and self._scan_thread.is_alive():
            return
        def scan():
            try:
                self._ports_queue.put(([device.to_dict() for device in discover()], None))
            except Exception as error:
                self._ports_queue.put((None, str(error)))
        self._scan_thread = threading.Thread(target=scan, name='ui-port-inventory', daemon=True)
        self._scan_thread.start()

    def check_updates(self, manual=True):
        if self._closing or (self._update_thread and self._update_thread.is_alive()):
            return
        if self._update_download_thread and self._update_download_thread.is_alive():
            return
        if manual:
            self.update_phase = 'checking'
            self.update_message = '正在连接 GitHub 检查最新版本…'
            self.update_detail = ''
            self.update_progress = -1.0
            self.update_banner_dismissed = False
            self.bridge.publish()
        def worker():
            try:
                info = self.update_checker(__version__)
                if not isinstance(info, UpdateInfo):
                    raise TypeError('更新检查返回了无效结果')
            except Exception as error:
                info = UpdateInfo(phase='error', current_version=__version__,
                                  release_url=LATEST_RELEASE_PAGE_URL,
                                  message=f'检查更新失败：{error}')
            self._update_queue.put((manual, info))
        self._update_thread = threading.Thread(target=worker, name='ui-update-check', daemon=True)
        self._update_thread.start()

    def start_auto_update(self):
        if self._closing:
            return
        if self._update_download_thread and self._update_download_thread.is_alive():
            return
        if not self.install_env.can_auto_update:
            self.tell(self.install_env.reason or '当前环境不支持自动安装，请前往 GitHub 手动下载', True)
            return
        target = self.update_latest
        if not target:
            self.tell('请先检查并确认可用新版本', True)
            return
        if self.capture:
            self.end_capture('正在准备自动更新，控制已释放')
        self._update_cancel = threading.Event()
        cancel_evt = self._update_cancel
        self.update_phase = 'downloading'
        self.update_progress = 0.0
        self.update_detail = '正在连接 GitHub 下载校验文件…'
        self.update_message = f'正在下载 v{target}…'
        self.update_banner_dismissed = False
        self.bridge.publish()

        def on_progress(stage, downloaded, total, speed_bps):
            self._update_download_queue.put(('progress', stage, int(downloaded), int(total), float(speed_bps)))

        def worker():
            try:
                prepared = self.update_downloader(
                    target,
                    self.install_env.platform,
                    current_version=__version__,
                    cancel_event=cancel_evt,
                    on_progress=on_progress,
                )
                self._update_download_queue.put(('ready', prepared))
            except UpdateCancelled as err:
                self._update_download_queue.put(('cancelled', str(err)))
            except Exception as err:
                self._update_download_queue.put(('error', str(err)))

        self._update_download_thread = threading.Thread(
            target=worker, name='ui-update-download', daemon=True,
        )
        self._update_download_thread.start()

    def cancel_auto_update(self):
        if self._update_download_thread and self._update_download_thread.is_alive():
            self._update_cancel.set()
            self.update_detail = '正在取消下载…'
            self.bridge.publish()

    def _finish_update_exit(self):
        if not self._closing:
            self.window.close()

    def open_update_url(self):
        url = safe_release_url(self.update_url)
        if self.capture:
            self.end_capture('正在打开 GitHub 发布页，控制已释放')
        try:
            opened = self.url_opener(url)
            if opened is False:
                raise RuntimeError('系统未能打开默认浏览器')
        except Exception as error:
            self.tell(f'无法打开 GitHub 页面：{error}', True)

    def dismiss_update_banner(self):
        if not self.update_banner_dismissed:
            self.update_banner_dismissed = True
            self.bridge.publish()

    def toggle_link(self, profile):
        if not self.controller or profile not in ('dt07', 'vt13'):
            return
        try:
            link = getattr(self.controller.status, profile)
            if self.options.profile != 'auto' and self.options.profile != profile:
                raise ValueError('当前为单路模式；使用 --profile auto 可启用双路')
            self.end_capture('控制已释放，正在更新设备连接', show_toast=False)
            if link.enabled and link.phase in ('connected', 'opening'):
                self.controller.disconnect_link(profile)
            elif link.phase != 'closing':
                self.controller.connect_link(profile, self.values[profile+'_port'] or None)
        except (ValueError, OSError, RuntimeError) as error:
            self.tell(str(error), True)

    def apply_input(self, gain, wheel, invert):
        self.apply_input_axes(gain, gain, wheel, invert, True)

    def apply_input_axes(self, gain_x, gain_y, wheel, invert, link_gain=True):
        try:
            gx = float(gain_x)
            gy = gx if link_gain else float(gain_y)
            wh = float(wheel)
            InputBuffer(gx, invert, wh, gain_y=gy)
            self.inputs.gain_x = gx
            self.inputs.gain_y = gy
            self.inputs.wheel_gain = wh
            self.inputs.invert_y = bool(invert)
            self.link_gain = bool(link_gain)
            self.values.update(gain=f'{gx:g}', gain_x=f'{gx:g}', gain_y=f'{gy:g}', wheel=f'{wh:g}')
            self.save_workspace()
            self.tell('输入参数已应用并保存')
        except ValueError:
            self.tell('鼠标倍率和滚轮数值须为有限正数', True)
            self._resume_capture = False

    def set_video_fit(self, mode):
        if mode not in VALID_VIDEO_FITS:
            return
        self.video_fit = mode
        if self.video_item:
            self.video_item.set_fit_mode(mode)
        self.save_workspace()
        self.tell('画面填充已切换为：' + ('裁切铺满' if mode == 'cover' else '等比完整'))

    def set_decode_mode(self, mode):
        if mode not in VALID_DECODE_MODES:
            return
        self.decode_mode = mode
        self._observed_decode_fallback = False
        if self.video and self.video.alive:
            self.video.set_decode_mode(mode)
        self.save_workspace()
        self.tell(f'视频解码已切换为：{DECODE_MODE_LABELS[mode]}')

    def set_show_telemetry(self, enabled):
        self.show_telemetry = bool(enabled)
        self.save_workspace()
        self.bridge.publish()

    def toggle_telemetry(self):
        self.set_show_telemetry(not self.show_telemetry)
        self.tell('实时性能浮层已开启' if self.show_telemetry else '实时性能浮层已关闭')

    def set_crosshair(self, enabled, opacity, offset_x, offset_y, color, scale=None):
        self.crosshair_enabled = bool(enabled)
        if scale is not None and math.isfinite(scale):
            self.crosshair_scale = max(0.4, min(3.0, float(scale)))
        if math.isfinite(opacity):
            self.crosshair_opacity = max(0.1, min(1.0, float(opacity)))
        self.crosshair_offset_x = max(-200, min(200, int(offset_x)))
        self.crosshair_offset_y = max(-200, min(200, int(offset_y)))
        if isinstance(color, str) and color.lower() in VALID_CROSSHAIR_COLORS:
            self.crosshair_color = color.lower()
        self.save_workspace()
        self.bridge.publish()

    def set_crosshair_scale(self, scale):
        if math.isfinite(scale):
            self.crosshair_scale = max(0.4, min(3.0, float(scale)))
            self.save_workspace()
            self.bridge.publish()

    def _capture_directory(self) -> Path:
        return self.capture_dir if self.capture_dir is not None else default_capture_dir()

    def take_screenshot(self):
        if self._closing:
            return
        rgb_data = None
        if self._latest_frame is not None:
            rgb_data = (self._latest_frame.rgb, self._latest_frame.width, self._latest_frame.height)
        elif self.video_item and self.video_item.latest_rgb is not None:
            rgb_data = self.video_item.latest_rgb
        if rgb_data is None:
            self.tell('当前没有图传画面，无法截图', True)
            return
        rgb, width, height = rgb_data
        save_screenshot_async(
            rgb, width, height,
            output_dir=self._capture_directory(),
            on_done=lambda path, err: self._media_queue.put(('screenshot', path, err)),
        )

    def toggle_recording(self):
        if self._closing or self._recording_stopping:
            return
        if self.recorder.recording:
            self._recording_stopping = True
            self.bridge.publish()
            def finish():
                saved, count, err = self.recorder.stop(timeout=5.0)
                self._media_queue.put(('record_done', saved, count, err))
            threading.Thread(target=finish, name='vt13-record-stop', daemon=True).start()
            return
        has_source = (self.video and self.video.alive and not self._video_stopping) or (
            self._latest_frame is not None or (self.video_item and self.video_item.latest_rgb is not None)
        )
        if not has_source:
            self.tell('请先连接图传后再开始录屏', True)
            return
        try:
            self.recorder.start(output_dir=self._capture_directory())
            if self.video:
                self.video.set_target_fps(None)
            if self._latest_frame is not None:
                self.recorder.push(self._latest_frame.rgb, self._latest_frame.width,
                                   self._latest_frame.height, self._latest_frame.captured_at)
            elif self.video_item and self.video_item.latest_rgb is not None:
                rgb, width, height = self.video_item.latest_rgb
                self.recorder.push(rgb, width, height)
            self.tell(f'开始录屏（按 {self.shortcuts["record_video"]} 停止）')
        except Exception as error:
            self.tell(f'无法启动录屏：{error}', True)

    def open_capture_dir(self):
        target = self._capture_directory()
        try:
            target.mkdir(parents=True, exist_ok=True)
            if self.capture:
                self.end_capture('正在打开截图/录像目录，控制已释放')
            opened = self.url_opener(QUrl.fromLocalFile(str(target)).toString())
            if opened is False:
                raise RuntimeError('系统未能打开文件管理器')
        except Exception as error:
            self.tell(f'无法打开目录：{error}', True)

    def start_shortcut_recording(self, action):
        if action not in DEFAULT_SHORTCUTS:
            return
        if self.recording_shortcut == action:
            self.recording_shortcut = None
        else:
            if self.capture:
                self.end_capture('正在修改快捷键，控制已释放', show_toast=False)
            self.recording_shortcut = action
        self.bridge.publish()

    def cancel_shortcut_recording(self):
        if self.recording_shortcut is not None:
            self.recording_shortcut = None
            self.bridge.publish()

    def reset_shortcuts(self):
        self.recording_shortcut = None
        self.shortcuts = dict(DEFAULT_SHORTCUTS)
        self.save_workspace()
        self.tell('所有快捷键已恢复默认')

    def open_settings(self):
        if self.settings_open:
            return
        resume = self.capture and self.inputs.active
        self.end_capture('控制已暂停，可安全调整设置', show_toast=False)
        self._resume_capture = resume
        self.settings_open = True
        self.bridge.publish()

    def open_settings_tab(self, tab):
        if tab in ('devices', 'input', 'display'):
            self.settings_tab = tab
        if self.settings_open:
            self.bridge.publish()
        else:
            self.open_settings()

    def close_settings(self, start_control=False):
        self.recording_shortcut = None
        self.settings_open = False
        self._closing_for_capture = start_control
        self.bridge.publish()

    def toggle_settings(self):
        self.close_settings() if self.settings_open else self.open_settings()

    def drawer_closed(self):
        if self.settings_open or self._closing:
            return
        resume = self._resume_capture or self._closing_for_capture
        self._resume_capture = self._closing_for_capture = False
        if resume:
            self.begin_capture()

    def toggle_capture(self):
        if self.capture:
            self.end_capture()
        elif self.settings_open:
            self.close_settings(start_control=True)
        else:
            self.begin_capture()

    def begin_capture(self):
        if self._closing or not self.window.isActive() or self.window.visibility() == QQuickWindow.Visibility.Minimized:
            self.tell(f'请将窗口切回前台，再按 {self.shortcuts["capture"]} 开始控制', True)
            return False
        status = self.controller.status if self.controller else None
        if not status or not status.active_source or status.switching:
            self.tell('请先连接可用控制设备', True)
            return False
        try:
            if self.motion is None:
                self.motion = self.motion_factory(self.qt, self._motion)
            self.motion.start(self.window)
            if not self.window.setMouseGrabEnabled(True):
                raise RuntimeError('窗口未能捕获鼠标')
            self.window.setCursor(QCursor(Qt.CursorShape.BlankCursor))
        except (OSError, RuntimeError) as error:
            self.end_capture(f'鼠标捕获失败：{error}', show_toast=False)
            self.tell(f'鼠标捕获失败：{error}', True)
            return False
        self.inputs.arm()
        # A key already held before capture or route handover must be released first.
        for source, bit in self._physical_keys.items():
            self.inputs.key(source, bit, True)
        for button in self._physical_buttons:
            self.inputs.button(button, True)
        self.inputs.clear_pending()
        self.capture = True
        self._last_route_generation = status.route_generation
        self.tell(
            f'键鼠正在发送 · {self.shortcuts["settings"]} 设置 · {self.shortcuts["capture"]} 停止',
            show_toast=False,
        )
        return True

    def end_capture(self, message=None, *, show_toast=False):
        if message is None:
            message = f'控制已释放，按 {self.shortcuts["capture"]} 开始'
        self.capture = False
        self._resume_capture = self._closing_for_capture = False
        if self.controller:
            self.controller.release()
        else:
            self.inputs.disarm()
        if self.motion:
            self.motion.stop()
        if hasattr(self, 'window'):
            self.window.setMouseGrabEnabled(False)
            self.window.unsetCursor()
        self.tell(message, show_toast=show_toast)

    def _motion(self, dx, dy):
        if self.capture and self.window.isActive():
            self.inputs.motion(dx, dy)

    def _focus_changed(self):
        if self._closing:
            return
        if not self.window.isActive():
            if self.recording_shortcut:
                self.cancel_shortcut_recording()
            self.end_capture('窗口已失焦，控制已释放', show_toast=self.capture)
            self._physical_keys.clear()
            self._physical_buttons.clear()
            self._consumed_shortcut_keys.clear()

    def _visibility_changed(self):
        if self._closing:
            return
        visibility = self.window.visibility()
        if visibility in (QQuickWindow.Visibility.Minimized, QQuickWindow.Visibility.Hidden):
            self.end_capture('窗口已隐藏，控制已释放', show_toast=False)
            return
        if visibility == QQuickWindow.Visibility.FullScreen:
            self._fullscreen_observed = True
            if not self.window_fullscreen:
                self.window_fullscreen = True
                self.bridge.publish()
            return
        if self._fullscreen_observed and (self.window_fullscreen or self.video_fullscreen) and visibility in (
                QQuickWindow.Visibility.Windowed, QQuickWindow.Visibility.Maximized):
            self._fullscreen_observed = False
            self.window_fullscreen = False
            self.video_fullscreen = False
            self._video_return_to_window_fullscreen = False
            if self.capture:
                self.end_capture('窗口模式已切换，控制已释放', show_toast=False)
            else:
                self.bridge.publish()
        if visibility in (QQuickWindow.Visibility.Windowed, QQuickWindow.Visibility.Maximized):
            maximized = visibility == QQuickWindow.Visibility.Maximized
            if maximized != self.window_maximized:
                self.window_maximized = maximized
                self.save_workspace()

    def _geometry_changed(self, *unused):
        if self._closing:
            return
        if self.capture:
            self.end_capture('窗口尺寸或显示器已改变，控制已释放', show_toast=True)
        if (not self.window_fullscreen
                and self.window.visibility() == QQuickWindow.Visibility.Windowed
                and self.window.width() >= 640 and self.window.height() >= 480):
            if self.window.width() != self.window_width or self.window.height() != self.window_height:
                self.window_width = int(self.window.width())
                self.window_height = int(self.window.height())
                self.save_workspace()

    def _restore_window_mode(self):
        self._fullscreen_observed = False
        self.window_fullscreen = False
        self.video_fullscreen = False
        self._video_return_to_window_fullscreen = False
        self.bridge.publish()
        if self._restore_maximized:
            self.window.showMaximized()
        else:
            self.window.showNormal()
        self.window.update()
        self.window.requestUpdate()

    def set_window_fullscreen(self, enabled):
        enabled = bool(enabled)
        if enabled:
            if self.window_fullscreen and not self.video_fullscreen and (
                    self.window.visibility() == QQuickWindow.Visibility.FullScreen):
                return
            was_video_fullscreen = self.video_fullscreen
            self.end_capture(
                '已切换为页面全屏，控制已释放' if was_video_fullscreen else '页面全屏已开启，控制已释放',
                show_toast=False,
            )
            if not self.window_fullscreen:
                self._restore_maximized = self.window.visibility() == QQuickWindow.Visibility.Maximized
                self._fullscreen_observed = False
            self.window_fullscreen = True
            self.video_fullscreen = False
            self._video_return_to_window_fullscreen = False
            self.bridge.publish()
            if self.window.visibility() != QQuickWindow.Visibility.FullScreen:
                self.window.showFullScreen()
            self.window.update()
            self.window.requestUpdate()
        else:
            if not self.window_fullscreen and not self.video_fullscreen and (
                    self.window.visibility() != QQuickWindow.Visibility.FullScreen):
                return
            self.end_capture('已退出页面全屏，控制已释放', show_toast=False)
            self._restore_window_mode()

    def toggle_window_fullscreen(self):
        self.set_window_fullscreen(True if self.video_fullscreen else not self.window_fullscreen)

    def set_video_fullscreen(self, enabled):
        enabled = bool(enabled)
        if enabled == self.video_fullscreen and (
                not enabled or self.window.visibility() == QQuickWindow.Visibility.FullScreen):
            return
        if enabled:
            self.end_capture('图传全屏已开启，控制已释放', show_toast=False)
            if self.window_fullscreen:
                self._video_return_to_window_fullscreen = True
            else:
                self._restore_maximized = self.window.visibility() == QQuickWindow.Visibility.Maximized
                self._video_return_to_window_fullscreen = False
                self._fullscreen_observed = False
            self.window_fullscreen = True
            self.video_fullscreen = True
            self.bridge.publish()
            if self.window.visibility() != QQuickWindow.Visibility.FullScreen:
                self.window.showFullScreen()
            self.window.update()
            self.window.requestUpdate()
        else:
            self.end_capture('已退出图传全屏，控制已释放', show_toast=False)
            if self._video_return_to_window_fullscreen:
                self._video_return_to_window_fullscreen = False
                self.video_fullscreen = False
                self.window_fullscreen = True
                self.bridge.publish()
                self.window.update()
                self.window.requestUpdate()
            else:
                self._restore_window_mode()

    def toggle_video_fullscreen(self):
        self.set_video_fullscreen(not self.video_fullscreen)

    def set_fullscreen(self, enabled):
        self.set_video_fullscreen(enabled)

    def toggle_fullscreen(self):
        self.toggle_video_fullscreen()

    def _heartbeat(self):
        if not self.running:
            self.window.close()
            return
        if self.capture:
            if self.window.isActive() and self.inputs.active:
                self.inputs.heartbeat()
            else:
                self.end_capture('输入看门狗或窗口焦点检查已释放控制', show_toast=True)

    def _update_telemetry(self, now, status, video_status):
        dt = now - self._telemetry_at
        if dt < 0.5:
            return
        v_frames = video_status.frames_decoded if video_status else 0
        v_bytes = video_status.bytes_received if video_status else 0
        c_frames = status.frames if status else 0
        if video_status and video_status.phase == 'streaming' and v_frames >= self._telemetry_video_frames:
            self._video_fps = (v_frames - self._telemetry_video_frames) / dt
            self._video_bitrate_mbps = max(0, v_bytes - self._telemetry_video_bytes) * 8.0 / (dt * 1_000_000.0)
        else:
            self._video_fps = 0.0
            self._video_bitrate_mbps = 0.0
        if status and status.active_source and c_frames >= self._telemetry_ctrl_frames:
            self._control_hz = (c_frames - self._telemetry_ctrl_frames) / dt
        else:
            self._control_hz = 0.0
        self._telemetry_at = now
        self._telemetry_video_frames = v_frames
        self._telemetry_video_bytes = v_bytes
        self._telemetry_ctrl_frames = c_frames

    def _poll(self):
        now = time.monotonic()
        while not self.preferences_writer.errors.empty():
            self.tell('偏好保存失败：'+self.preferences_writer.errors.get(), True)
        while not self.workspace_writer.errors.empty():
            self.tell('工作台配置保存失败：'+self.workspace_writer.errors.get(), True)
        while not self._ports_queue.empty():
            devices, error = self._ports_queue.get()
            if error:
                self.tell('串口枚举失败：'+error, True)
            else:
                self.devices = devices
        while not self._update_queue.empty():
            manual, info = self._update_queue.get()
            if info.phase == 'error' and not manual:
                continue
            self.update_phase = info.phase
            self.update_latest = info.latest_version
            self.update_url = safe_release_url(info.release_url)
            self.update_message = info.message
            self.update_detail = ''
            self.update_progress = -1.0
            if info.phase == 'available':
                self.update_banner_dismissed = False
        while not self._update_download_queue.empty():
            event = self._update_download_queue.get()
            kind = event[0]
            if kind == 'progress':
                _, stage, downloaded, total, speed_bps = event
                self.update_phase = stage
                if stage == 'downloading':
                    if total > 0:
                        pct = min(1.0, max(0.0, downloaded / total))
                        self.update_progress = pct
                        speed_txt = _format_speed(speed_bps)
                        self.update_message = f'正在下载 v{self.update_latest}… {round(pct * 100)}%'
                        self.update_detail = (
                            f'{_format_bytes_mb(downloaded)} / {_format_bytes_mb(total)}'
                            + (f' · {speed_txt}' if speed_txt else '')
                        )
                    else:
                        self.update_progress = -1.0
                        self.update_message = f'正在下载 v{self.update_latest}…'
                        self.update_detail = _format_bytes_mb(downloaded) if downloaded else '正在连接下载服务器…'
                elif stage == 'verifying':
                    self.update_progress = -1.0
                    self.update_message = f'正在校验 v{self.update_latest} 完整性 (SHA-256)…'
                    self.update_detail = _format_bytes_mb(total) if total else ''
                elif stage == 'extracting':
                    self.update_progress = -1.0
                    self.update_message = f'校验通过，正在解压 v{self.update_latest}…'
                    self.update_detail = '正在核验安装包文件清单'
            elif kind == 'cancelled':
                self.update_phase = 'available'
                self.update_progress = -1.0
                self.update_detail = ''
                self.update_message = f'发现新版本 v{self.update_latest}（当前 v{__version__}）'
                self.tell('已取消自动下载，可随时重试或前往 GitHub 手动下载')
            elif kind == 'error':
                self.update_phase = 'error'
                self.update_progress = -1.0
                self.update_detail = ''
                self.update_message = event[1]
                self.tell(event[1], True)
            elif kind == 'ready':
                prepared = event[1]
                if self.capture:
                    self.end_capture('更新已就绪，控制已释放', show_toast=False)
                self.update_phase = 'installing'
                self.update_progress = 1.0
                self.update_message = f'v{prepared.version} 已准备就绪，正在退出并安装重启…'
                self.update_detail = '所有个人设置均会保留'
                self.bridge.publish()
                try:
                    self.update_applier(prepared, self.install_env)
                    QTimer.singleShot(150, self._finish_update_exit)
                except Exception as err:
                    self.update_phase = 'error'
                    self.update_progress = -1.0
                    self.update_detail = ''
                    self.update_message = f'无法启动自动安装：{err}'
                    self.tell(self.update_message, True)
        while not self._media_queue.empty():
            event = self._media_queue.get()
            if event[0] == 'screenshot':
                _, saved_path, err = event
                if err or saved_path is None:
                    self.tell(f'截图失败：{err or "未知错误"}', True)
                else:
                    self.tell(f'截图已保存：{saved_path.name}')
            elif event[0] == 'record_done':
                _, saved_path, count, err = event
                self._recording_stopping = False
                if self.video:
                    self.video.set_target_fps(self.display_fps)
                if err or saved_path is None:
                    self.tell(f'录屏结束：{err or "未生成视频文件"}', True)
                else:
                    self.tell(f'录屏已保存：{saved_path.name}（{count} 帧）')

        status = self.controller.status if self.controller else None
        if status:
            # Notify clearly when automatic routing switches control source mid-session.
            if not status.switching:
                current = status.active_source
                if current:
                    if self._observed_route_source and current != self._observed_route_source:
                        label = 'DT07 优先控制链路已恢复' if current == 'dt07' else 'DT07 不可用，已切至 VT13 备用控制链路'
                        self.tell(f'{label} · 请松开后重新按键', level='warning', duration=4.5)
                    self._observed_route_source = current
                    self._observed_route_generation = status.route_generation
                elif self._observed_route_generation is not None and status.route_generation != self._observed_route_generation:
                    self._observed_route_generation = status.route_generation
                    self.tell('控制链路已断开，键鼠已释放', level='warning', duration=4.5)
            if self.capture and not status.switching and not status.active_source:
                self.end_capture('控制链路已断开，键鼠已释放', show_toast=True)
            if self.capture and status.route_generation != self._last_route_generation:
                self.inputs.clear_pending()
                self._last_route_generation = status.route_generation
            if (self._resume_capture or self._closing_for_capture) and (
                    not self.window.isActive() or not status.active_source or status.switching):
                self._resume_capture = self._closing_for_capture = False

        video_status = self.video.status if self.video else None
        if video_status:
            self.last_decode_backend = video_status.decode_backend
            if video_status.decode_fallback and not self._observed_decode_fallback:
                self._observed_decode_fallback = True
                self.tell('硬件解码不可用，已自动回退软件解码', level='warning', duration=4.5)
            elif not video_status.decode_fallback:
                self._observed_decode_fallback = False
            if video_status.phase == 'streaming' and video_status.resyncs != self._video_resync:
                self._video_resync = video_status.resyncs
                if self.controller:
                    self.controller.cancel_keyframe()
            if self._video_stopping and not self.video.alive:
                self._video_stopping = False
                self.video = None
                self._latest_frame = None
                self.video_item.present(None)
                self.video_message = '图传已停止'

        self._update_telemetry(now, status, video_status)
        if self.notice_visible and now > self._notice_until:
            self.notice_visible = False
            self.error = False
        elif self.error and now > self._notice_until:
            self.error = False
        self.bridge.publish()

    def request_keyframe(self):
        if self.controller and not self._video_stopping:
            self.controller.request_keyframe()
            self.tell('已请求新的图传关键帧')

    def toggle_video(self):
        if self.video and self.video.alive:
            self._video_stopping = True
            self.video.request_stop()
            if self.controller:
                self.controller.cancel_keyframe()
            self.video_message = '正在停止图传…'
        elif self.options.demo and not self.options.video_file:
            self.video_message = '离线演示 · 未打开 USB'
        else:
            try:
                from .video import VideoOptions, VideoReceiver
                self.video_item.present(None)
                self._latest_frame = None
                self._video_resync = None
                self._video_stopping = False
                self._observed_decode_fallback = False
                self.video = VideoReceiver(
                    VideoOptions(
                        bus=self.options.usb_bus, address=self.options.usb_address,
                        source_file=self.options.video_file,
                        max_size=VIDEO_QUALITIES[self.video_quality][1],
                        decode_mode=self.decode_mode,
                        target_fps=None if (self.options.video_file or self.recorder.recording) else self.display_fps,
                    ),
                    request_keyframe=self.request_keyframe,
                )
                self.video.start()
            except (ValueError, OSError, RuntimeError, ImportError) as error:
                self.tell('图传启动失败：'+str(error), True)
        self.bridge.publish()

    def _present_video(self):
        if self.video and not self._video_stopping:
            frame = self.video.latest_frame
            if frame and frame.seq != self.video_item.sequence:
                self._latest_frame = frame
                self.video_item.present(frame)
                if self.recorder.recording:
                    self.recorder.push(frame.rgb, frame.width, frame.height, frame.captured_at)
            elif frame is None and self.video_item.sequence is not None:
                self._latest_frame = None
                self.video_item.present(None)

    def _focus_in_text_input(self) -> bool:
        focus = self.window.activeFocusItem() if hasattr(self, 'window') else None
        if focus is None:
            return False
        name = focus.metaObject().className() if focus.metaObject() else ''
        return 'TextInput' in name or 'TextField' in name or 'TextEdit' in name

    def _dispatch_shortcut(self, action: str):
        if self._closing:
            return
        if action == 'capture':
            self.toggle_capture()
        elif action == 'settings':
            self.toggle_settings()
        elif action == 'video':
            self.toggle_video()
        elif action == 'window_fullscreen':
            self.toggle_window_fullscreen()
        elif action == 'video_fullscreen':
            self.toggle_video_fullscreen()
        elif action == 'screenshot':
            self.take_screenshot()
        elif action == 'record_video':
            self.toggle_recording()
        elif action == 'telemetry':
            self.toggle_telemetry()

    def eventFilter(self, watched, event):
        kind = event.type()
        # Only this window's events may become robot inputs.
        if watched is not getattr(self, 'window', None):
            return False
        if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if event.isAutoRepeat():
                return self.capture or bool(self.recording_shortcut)
            down, key = kind == QEvent.Type.KeyPress, event.key()
            if self.recording_shortcut:
                if not down:
                    return True
                if key == Qt.Key.Key_Escape:
                    self.cancel_shortcut_recording()
                    return True
                combo = format_qt_event(key, event.modifiers())
                if combo is None:
                    return True
                ok, result = validate_shortcut_binding(self.recording_shortcut, combo, self.shortcuts)
                if not ok:
                    self.tell(result, True)
                    return True
                action = self.recording_shortcut
                self.shortcuts[action] = result
                self.recording_shortcut = None
                self.save_workspace()
                self.tell(f'已将「{ACTION_LABELS[action]}」快捷键设为 {result}')
                return True
            if not down and key in self._consumed_shortcut_keys:
                self._consumed_shortcut_keys.discard(key)
                return True
            if down:
                combo = format_qt_event(key, event.modifiers())
                if combo:
                    matched = next((act for act, bind in self.shortcuts.items() if bind == combo), None)
                    if matched:
                        # While typing inside a settings text field, don't hijack bare alphanumeric/symbol keys.
                        in_text = self.settings_open and self._focus_in_text_input()
                        safe_in_text = (combo == 'Esc' or combo.startswith(('F', 'Alt+'))
                                        or (combo.startswith('Ctrl+') and matched != 'capture'))
                        if not in_text or safe_in_text:
                            self._consumed_shortcut_keys.add(key)
                            if matched in ('window_fullscreen', 'video_fullscreen'):
                                # Defer window-state transitions until Win32 WM_KEYDOWN/WM_SYSKEYDOWN returns cleanly.
                                QTimer.singleShot(0, lambda action=matched: self._dispatch_shortcut(action))
                            else:
                                self._dispatch_shortcut(matched)
                            return True
            bits = {getattr(Qt.Key, 'Key_'+value.name): int(value) for value in Key if value not in (Key.SHIFT, Key.CTRL)}
            bits.update({Qt.Key.Key_Shift: int(Key.SHIFT), Qt.Key.Key_Control: int(Key.CTRL)})
            if key in bits:
                source = int(event.nativeScanCode()) or int(key)
                if down:
                    self._physical_keys[source] = bits[key]
                else:
                    self._physical_keys.pop(source, None)
                if self.capture:
                    self.inputs.key(source, bits[key], down)
            return self.capture
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            button = {Qt.MouseButton.LeftButton: 1, Qt.MouseButton.RightButton: 3}.get(event.button())
            if button:
                down = kind == QEvent.Type.MouseButtonPress
                self._physical_buttons.add(button) if down else self._physical_buttons.discard(button)
                if self.capture:
                    self.inputs.button(button, down)
            return self.capture
        if kind == QEvent.Type.Wheel and self.capture:
            self.inputs.wheel(event.angleDelta().y()/120)
            return True
        if kind == QEvent.Type.MouseMove and self.capture:
            return True  # Native motion is the sole relative-delta producer.
        return False

    def _render_error(self, code, message):
        print('Qt renderer error:', code, message, file=sys.stderr)
        self.close()
        self.qt.exit(2)

    @Slot()
    def _on_window_closing(self):
        self.close()

    def close(self):
        if self._closing:
            return not (self.controller and self.controller.alive
                        or self.video and self.video.alive
                        or self.recorder.alive
                        or self.preferences_writer.alive
                        or self.workspace_writer.alive)
        self._closing = True
        self._update_cancel.set()
        self.end_capture('正在退出，控制已释放', show_toast=False)
        for timer in (self.heartbeat_timer, self.status_timer, self.video_timer,
                      self.scan_timer, self.preferences_timer, self.workspace_timer):
            timer.stop()
        if self.recorder.recording or self.recorder.alive:
            self.recorder.stop(timeout=3.0)
        if self.video:
            self.video.request_stop()
        if self.controller:
            self.controller.request_stop()
        video_done = self.video is None or self.video.join(3)
        control_done = self.controller is None or self.controller.join(3)
        if self._preferences_dirty:
            self.preferences_writer.submit(self.theme, self.reduce_motion)
        preferences_done = self.preferences_writer.close()
        while not self.preferences_writer.errors.empty():
            print('偏好保存失败：'+self.preferences_writer.errors.get(), file=sys.stderr)
        if self._workspace_dirty:
            self.workspace_writer.submit(self._workspace_payload())
        workspace_done = self.workspace_writer.close()
        while not self.workspace_writer.errors.empty():
            print('工作台配置保存失败：'+self.workspace_writer.errors.get(), file=sys.stderr)
        if self.motion:
            self.motion.close()
        self.qt.removeEventFilter(self)
        self.running = False
        return video_done and control_done and preferences_done and workspace_done

    def run(self):
        try:
            return self.qt.exec()
        finally:
            self.close()
