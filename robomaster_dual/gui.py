"""Qt Quick desktop shell; protocol writers and video decoding stay on workers."""
from dataclasses import dataclass
import math
import os
from pathlib import Path
import queue
import sys
import threading
import time

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer, QUrl, Qt, QEvent, QRectF, QSizeF
from PySide6.QtGui import QGuiApplication, QFont, QImage, QPainter, QCursor, QDesktopServices
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem, QQuickWindow, QSGRendererInterface
from . import __version__
from .appearance import load_preferences, PreferenceWriter
from .controller import DualController
from .devices import discover
from .input import InputBuffer
from .protocol import DEFAULT_BAUD, DEFAULT_RATE, Key
from .relative_input import relative_motion
from .updater import LATEST_RELEASE_PAGE_URL, UpdateInfo, check_for_updates, safe_release_url

VIDEO_QUALITIES = [('原始', None), ('540p', (960, 540)), ('720p', (1280, 720)), ('1080p', (1920, 1080))]
DISPLAY_RATES = [15, 30, 60]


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


class VideoItem(QQuickPaintedItem):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = QImage()
        self.sequence = None
        self.smooth_scaling = True
        self.setOpaquePainting(True)

    def present(self, frame):
        if frame is None:
            self.image = QImage()
            self.sequence = None
        else:
            self.image = QImage(frame.rgb, frame.width, frame.height,
                                frame.width * 3, QImage.Format.Format_RGB888).copy()
            self.sequence = frame.seq
        self.update()

    def paint(self, painter):
        painter.fillRect(self.boundingRect(), Qt.GlobalColor.black)
        if not self.image.isNull() and self.width() > 0 and self.height() > 0:
            size = QSizeF(self.image.size()).scaled(self.width(), self.height(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRectF((self.width()-size.width())/2, (self.height()-size.height())/2, size.width(), size.height())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.smooth_scaling)
            painter.drawImage(target, self.image)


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
        state = {'version': __version__, 'theme': owner.theme, 'reduceMotion': owner.reduce_motion,
                 'software': owner.software, 'demo': owner.options.demo, 'capturing': owner.capture,
                 'fullscreen': owner.video_fullscreen, 'windowFullscreen': owner.window_fullscreen,
                 'settingsOpen': owner.settings_open, 'tab': owner.settings_tab,
                 'ready': bool(active and not status.switching), 'source': active or '',
                 'routeMessage': status.message if status else '正在准备界面…',
                 'notice': owner.message, 'noticeError': owner.error,
                 'dt07': link('dt07'), 'vt13': link('vt13'), 'ports': owner.devices,
                 'dt07Port': owner.values['dt07_port'], 'vt13Port': owner.values['vt13_port'],
                 'gain': owner.values['gain'], 'wheel': owner.values['wheel'],
                 'invertY': owner.inputs.invert_y, 'quality': owner.video_quality, 'fps': owner.display_fps,
                 'videoRunning': bool(owner.video and owner.video.alive and not owner._video_stopping),
                 'videoPhase': video.phase if video else 'disconnected',
                 'videoMessage': video.error or video.message if video else owner.video_message,
                 'videoFrames': video.frames_decoded if video else 0,
                 'videoSize': f'{video.source_width} × {video.source_height}' if video and video.source_width else '',
                 'hasFrame': not owner.video_item.image.isNull() if owner.video_item else False,
                 'keyNames': list(status.state.keys) if status and owner.capture else [],
                 'frames': status.frames if status else 0,
                 'update': {
                     'phase': owner.update_phase,
                     'current': __version__,
                     'latest': owner.update_latest,
                     'url': owner.update_url,
                     'message': owner.update_message,
                     'bannerVisible': bool(owner.update_phase == 'available'
                                           and not owner.update_banner_dismissed
                                           and not owner.capture),
                 }}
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

    @Slot()
    def drawerClosed(self):
        self.owner.drawer_closed()

    @Slot(str)
    def setTab(self, tab):
        if tab in ('devices', 'input', 'display'):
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

    @Slot(int)
    def setQuality(self, index):
        if index in range(len(VIDEO_QUALITIES)):
            self.owner.video_quality = index
            if self.owner.video:
                self.owner.video.set_display_size(VIDEO_QUALITIES[index][1])
            self.publish()

    @Slot(int)
    def setFps(self, value):
        if value in DISPLAY_RATES:
            self.owner.display_fps = value
            self.owner.video_timer.setInterval(round(1000/value))
            self.publish()


class App(QObject):
    def __init__(self, options: Options, controller_factory=None, motion_factory=None,
                 update_checker=None, url_opener=None):
        super().__init__()
        if sys.platform.startswith('linux') and os.environ.get('DISPLAY'):
            os.environ.setdefault('QT_QPA_PLATFORM', 'xcb')
        os.environ.setdefault('QT_QUICK_CONTROLS_STYLE', 'Basic')
        # Python-painted items share the GUI thread; avoid a render-thread/GIL
        # lock inversion during native resize, capture and window screenshots.
        os.environ.setdefault('QSG_RENDER_LOOP', 'basic')
        self.software = options.software_rendering or os.environ.get('QT_QUICK_BACKEND') == 'software'
        if self.software:
            os.environ['QT_QUICK_BACKEND'] = 'software'
            if QGuiApplication.instance() is None:
                QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        self.qt = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
        self.qt.setApplicationName('RoboMaster Dual')
        self.qt.setApplicationVersion(__version__)
        self.qt.setOrganizationName('RoboMasterDual')
        self.qt.setFont(QFont('Microsoft YaHei UI' if sys.platform == 'win32' else 'Noto Sans CJK SC', 10))
        self.options = options
        self.inputs = InputBuffer(options.gain, options.invert_y, options.wheel_gain)
        # First-time PyAV/FFmpeg imports can hold the Python interpreter lock.
        # Warm the CPU decoder before any controller can be armed; no USB opens.
        self._video_preload_error = ''
        try:
            from .video import _decoder
            _decoder()
        except Exception as error:
            self._video_preload_error = str(error)
        self.controller_factory = controller_factory or DualController
        self.motion_factory = motion_factory or relative_motion
        self.update_checker = update_checker or check_for_updates
        self.url_opener = url_opener or (lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.controller = self.video = self.motion = None
        preferences = load_preferences()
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
        self._physical_keys = {}
        self._physical_buttons = set()
        self._ports_queue = queue.SimpleQueue()
        self._scan_thread = None
        self._update_queue = queue.SimpleQueue()
        self._update_thread = None
        self.update_phase = 'idle'
        self.update_latest = ''
        self.update_url = LATEST_RELEASE_PAGE_URL
        self.update_message = f'当前版本 v{__version__} · 点击检查 GitHub 更新'
        self.update_banner_dismissed = False
        self.devices = []
        self.values = {'dt07_port': options.dt07_port or (options.port if options.profile == 'dt07' else '') or '',
                       'vt13_port': options.vt13_port or (options.port if options.profile != 'dt07' else '') or '',
                       'gain': f'{options.gain:g}', 'wheel': f'{options.wheel_gain:g}'}
        self.running = True
        self.message = '连接设备后，按 F8 开始键鼠控制'
        self.error = False
        self._notice_until = 0
        self.preferences_writer = PreferenceWriter()
        self._preferences_dirty = False
        self.preferences_timer = QTimer(self)
        self.preferences_timer.setSingleShot(True)
        self.preferences_timer.setInterval(120)
        self.preferences_timer.timeout.connect(self._persist_preferences)
        self.video_message = self._video_preload_error or '图传未连接'
        self.video_quality = 1
        self.display_fps = 30
        self._video_stopping = False
        self._video_resync = None
        self.video_item = None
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
        self.video_item = self.window.findChild(VideoItem, 'videoSurface')
        # The software renderer uses fast scaling to keep input service timely.
        self.video_item.smooth_scaling = not self.software
        self.video_item.setSmooth(not self.software)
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
        self.video_timer.setInterval(33)
        self.video_timer.timeout.connect(self._present_video)
        self.scan_timer = QTimer(self)
        self.scan_timer.setInterval(1500)
        self.scan_timer.timeout.connect(self.refresh)
        self.heartbeat_timer.start()
        self.status_timer.start()
        self.video_timer.start()
        self.scan_timer.start()
        self.bridge.publish()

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
            self.controller = self.controller_factory(self.inputs,
                dt07_port=self.values['dt07_port'] or None, vt13_port=self.values['vt13_port'] or None,
                baud=self.options.baud, rate=self.options.rate,
                log_path=self.options.record, demo=self.options.demo)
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

    def tell(self, message, error=False):
        self.message, self.error = message, error
        self._notice_until = time.monotonic()+4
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
        if manual:
            self.update_phase = 'checking'
            self.update_message = '正在连接 GitHub 检查最新版本…'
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
            self.end_capture('控制已释放，正在更新设备连接')
            if link.enabled and link.phase in ('connected', 'opening'):
                self.controller.disconnect_link(profile)
            elif link.phase != 'closing':
                self.controller.connect_link(profile, self.values[profile+'_port'] or None)
        except (ValueError, OSError, RuntimeError) as error:
            self.tell(str(error), True)

    def apply_input(self, gain, wheel, invert):
        try:
            first, second = float(gain), float(wheel)
            InputBuffer(first, invert, second)
            self.inputs.gain, self.inputs.wheel_gain, self.inputs.invert_y = first, second, invert
            self.values.update(gain=f'{first:g}', wheel=f'{second:g}')
            self.tell('输入参数已应用')
        except ValueError:
            self.tell('鼠标倍率和滚轮数值须为有限正数', True)
            self._resume_capture = False

    def open_settings(self):
        if self.settings_open:
            return
        resume = self.capture and self.inputs.active
        self.end_capture('控制已暂停，可安全调整设置')
        self._resume_capture = resume
        self.settings_open = True
        self.bridge.publish()

    def close_settings(self, start_control=False):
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
            self.tell('请将窗口切回前台，再按 F8 开始控制', True)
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
            self.end_capture(f'鼠标捕获失败：{error}')
            self.error = True
            self.bridge.publish()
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
        self.tell('键鼠正在发送 · Esc 设置 · F8 停止')
        return True

    def end_capture(self, message='控制已释放，按 F8 开始'):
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
        self.tell(message)

    def _motion(self, dx, dy):
        if self.capture and self.window.isActive():
            self.inputs.motion(dx, dy)

    def _focus_changed(self):
        if self._closing:
            return
        if not self.window.isActive():
            self.end_capture('窗口已失焦，控制已释放')
            self._physical_keys.clear()
            self._physical_buttons.clear()

    def _visibility_changed(self):
        if self._closing:
            return
        visibility = self.window.visibility()
        if visibility in (QQuickWindow.Visibility.Minimized, QQuickWindow.Visibility.Hidden):
            self.end_capture('窗口已隐藏，控制已释放')
            return
        if visibility == QQuickWindow.Visibility.FullScreen:
            self._fullscreen_observed = True
            if not self.window_fullscreen:
                self.window_fullscreen = True
                self.bridge.publish()
        elif self._fullscreen_observed and (self.window_fullscreen or self.video_fullscreen) and visibility in (
                QQuickWindow.Visibility.Windowed, QQuickWindow.Visibility.Maximized):
            self._fullscreen_observed = False
            self.window_fullscreen = False
            self.video_fullscreen = False
            self._video_return_to_window_fullscreen = False
            if self.capture:
                self.end_capture('窗口模式已切换，控制已释放')
            else:
                self.bridge.publish()

    def _geometry_changed(self, *unused):
        if self.capture and not self._closing:
            self.end_capture('窗口尺寸或显示器已改变，控制已释放')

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

    def set_window_fullscreen(self, enabled):
        enabled = bool(enabled)
        if enabled:
            if self.window_fullscreen and not self.video_fullscreen and (
                    self.window.visibility() == QQuickWindow.Visibility.FullScreen):
                return
            was_video_fullscreen = self.video_fullscreen
            self.end_capture('已切换为页面全屏，控制已释放' if was_video_fullscreen else '页面全屏已开启，控制已释放')
            if not self.window_fullscreen:
                self._restore_maximized = self.window.visibility() == QQuickWindow.Visibility.Maximized
                self._fullscreen_observed = False
            self.window_fullscreen = True
            self.video_fullscreen = False
            self._video_return_to_window_fullscreen = False
            self.bridge.publish()
            if self.window.visibility() != QQuickWindow.Visibility.FullScreen:
                self.window.showFullScreen()
        else:
            if not self.window_fullscreen and not self.video_fullscreen and (
                    self.window.visibility() != QQuickWindow.Visibility.FullScreen):
                return
            self.end_capture('已退出页面全屏，控制已释放')
            self._restore_window_mode()

    def toggle_window_fullscreen(self):
        # F10 switches from video fullscreen to page fullscreen, or toggles page fullscreen.
        self.set_window_fullscreen(True if self.video_fullscreen else not self.window_fullscreen)

    def set_video_fullscreen(self, enabled):
        enabled = bool(enabled)
        if enabled == self.video_fullscreen and (
                not enabled or self.window.visibility() == QQuickWindow.Visibility.FullScreen):
            return
        if enabled:
            self.end_capture('图传全屏已开启，控制已释放')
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
        else:
            self.end_capture('已退出图传全屏，控制已释放')
            if self._video_return_to_window_fullscreen:
                self._video_return_to_window_fullscreen = False
                self.video_fullscreen = False
                self.window_fullscreen = True
                self.bridge.publish()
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
                self.end_capture('输入看门狗或窗口焦点检查已释放控制')

    def _poll(self):
        while not self.preferences_writer.errors.empty():
            self.tell('偏好保存失败：'+self.preferences_writer.errors.get(), True)
        while not self._ports_queue.empty():
            devices, error = self._ports_queue.get()
            if error:
                self.tell('串口枚举失败：'+error, True)
            else:
                self.devices = devices
        while not self._update_queue.empty():
            manual, info = self._update_queue.get()
            if info.phase == 'error' and not manual:
                # Keep startup check silent when offline at competition venues.
                continue
            self.update_phase = info.phase
            self.update_latest = info.latest_version
            self.update_url = safe_release_url(info.release_url)
            self.update_message = info.message
            if info.phase == 'available':
                self.update_banner_dismissed = False
        if self.controller:
            status = self.controller.status
            if self.capture and not status.switching and not status.active_source:
                self.end_capture('控制链路已断开，键鼠已释放')
            if self.capture and status.route_generation != self._last_route_generation:
                self.inputs.clear_pending()
                self._last_route_generation = status.route_generation
            if (self._resume_capture or self._closing_for_capture) and (not self.window.isActive() or not status.active_source or status.switching):
                self._resume_capture = self._closing_for_capture = False
        if self.video:
            status = self.video.status
            if status.phase == 'streaming' and status.resyncs != self._video_resync:
                self._video_resync = status.resyncs
                if self.controller:
                    self.controller.cancel_keyframe()
            if self._video_stopping and not self.video.alive:
                self._video_stopping = False
                self.video = None
                self.video_item.present(None)
                self.video_message = '图传已停止'
        if self.error and time.monotonic() > self._notice_until:
            self.error = False
        self.bridge.publish()

    def request_keyframe(self):
        if self.controller and not self._video_stopping:
            self.controller.request_keyframe()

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
                self._video_resync = None
                self._video_stopping = False
                self.video = VideoReceiver(VideoOptions(bus=self.options.usb_bus, address=self.options.usb_address,
                    source_file=self.options.video_file, max_size=VIDEO_QUALITIES[self.video_quality][1]),
                    request_keyframe=self.request_keyframe)
                self.video.start()
            except (ValueError, OSError, RuntimeError, ImportError) as error:
                self.tell('图传启动失败：'+str(error), True)
        self.bridge.publish()

    def _present_video(self):
        if self.video and not self._video_stopping:
            frame = self.video.latest_frame
            if frame and frame.seq != self.video_item.sequence:
                self.video_item.present(frame)
            elif frame is None and self.video_item.sequence is not None:
                self.video_item.present(None)

    def eventFilter(self, watched, event):
        kind = event.type()
        # Only this window's events may become robot inputs.
        if watched is not getattr(self, 'window', None):
            return False
        if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if event.isAutoRepeat():
                return self.capture
            down, key = kind == QEvent.Type.KeyPress, event.key()
            if down and key in (Qt.Key.Key_F8, Qt.Key.Key_F9, Qt.Key.Key_F10, Qt.Key.Key_F11, Qt.Key.Key_Escape):
                if key == Qt.Key.Key_F8:
                    self.toggle_capture()
                elif key == Qt.Key.Key_F9:
                    self.toggle_video()
                elif key == Qt.Key.Key_F10:
                    self.toggle_window_fullscreen()
                elif key == Qt.Key.Key_F11:
                    self.toggle_video_fullscreen()
                else:
                    self.toggle_settings()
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
            return not (self.controller and self.controller.alive or self.video and self.video.alive or self.preferences_writer.alive)
        self._closing = True
        self.end_capture('正在退出，控制已释放')
        for timer in (self.heartbeat_timer, self.status_timer, self.video_timer, self.scan_timer, self.preferences_timer):
            timer.stop()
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
        if self.motion:
            self.motion.close()
        self.qt.removeEventFilter(self)
        self.running = False
        return video_done and control_done and preferences_done

    def run(self):
        try:
            return self.qt.exec()
        finally:
            self.close()
