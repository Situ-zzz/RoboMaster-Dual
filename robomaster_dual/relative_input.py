"""Native relative motion only. Qt retains keyboard/buttons and OS shortcuts."""
import ctypes as C
import ctypes.util
import sys
from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QSocketNotifier


class WindowsMotion(QAbstractNativeEventFilter):
    def __init__(self, app, callback):
        super().__init__()
        from ctypes import wintypes as W
        class Device(C.Structure):
            _fields_ = [('page', W.USHORT), ('usage', W.USHORT), ('flags', W.DWORD), ('target', W.HWND)]
        class Header(C.Structure):
            _fields_ = [('kind', W.DWORD), ('size', W.DWORD), ('device', W.HANDLE), ('wparam', W.WPARAM)]
        class Mouse(C.Structure):
            _fields_ = [('flags', W.USHORT), ('buttons', W.ULONG), ('rawbuttons', W.ULONG),
                        ('x', W.LONG), ('y', W.LONG), ('extra', W.ULONG)]
        self.Device, self.Header, self.Mouse, self.W = Device, Header, Mouse, W
        self.app, self.callback = app, callback
        self.user = C.WinDLL('user32', use_last_error=True)
        self.user.RegisterRawInputDevices.argtypes = [C.POINTER(Device), W.UINT, W.UINT]
        self.user.RegisterRawInputDevices.restype = W.BOOL
        self.user.GetRawInputData.argtypes = [W.HANDLE, W.UINT, C.c_void_p, C.POINTER(W.UINT), W.UINT]
        self.user.GetRawInputData.restype = W.UINT
        self.user.ClipCursor.argtypes = [C.POINTER(W.RECT)]
        self.user.ClipCursor.restype = W.BOOL
        self.user.GetClientRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
        self.user.ClientToScreen.argtypes = [W.HWND, C.POINTER(W.POINT)]
        self.kernel = C.WinDLL('kernel32')
        self.kernel.GetTickCount.restype = W.DWORD
        self.active = False
        self.app.installNativeEventFilter(self)

    def start(self, window):
        hwnd = int(window.winId())
        device = self.Device(1, 2, 0, hwnd)
        if not self.user.RegisterRawInputDevices(C.byref(device), 1, C.sizeof(device)):
            raise OSError(C.get_last_error(), '无法注册 Windows Raw Input')
        self.active = True
        self.started = self.kernel.GetTickCount()
        rect = self.W.RECT()
        if not self.user.GetClientRect(hwnd, C.byref(rect)):
            self.stop()
            raise RuntimeError('无法读取窗口范围')
        origin = self.W.POINT(0, 0)
        self.user.ClientToScreen(hwnd, C.byref(origin))
        rect.left += origin.x
        rect.right += origin.x
        rect.top += origin.y
        rect.bottom += origin.y
        if not self.user.ClipCursor(C.byref(rect)):
            self.stop()
            raise RuntimeError('当前桌面不允许限制鼠标范围')

    def nativeEventFilter(self, event_type, message):
        if self.active:
            msg = C.cast(int(message), C.POINTER(self.W.MSG)).contents
            if msg.message == 0xFF and ((msg.time - self.started) & 0xFFFFFFFF) < 0x80000000:
                size = self.W.UINT()
                hsize = C.sizeof(self.Header)
                if self.user.GetRawInputData(msg.lParam, 0x10000003, None, C.byref(size), hsize) == 0 and size.value:
                    data = C.create_string_buffer(size.value)
                    if self.user.GetRawInputData(msg.lParam, 0x10000003, data, C.byref(size), hsize) == size.value:
                        head = self.Header.from_buffer_copy(data)
                        if head.kind == 0 and size.value >= hsize + C.sizeof(self.Mouse):
                            mouse = self.Mouse.from_buffer_copy(data, hsize)
                            if not mouse.flags & 1:  # Absolute tablet coordinates are not relative motion.
                                self.callback(mouse.x, mouse.y)
        return False, 0

    def stop(self):
        if self.active:
            self.active = False
            self.user.ClipCursor(None)
            device = self.Device(1, 2, 1, None)  # RIDEV_REMOVE requires a null target.
            self.user.RegisterRawInputDevices(C.byref(device), 1, C.sizeof(device))

    def close(self):
        self.stop()
        self.app.removeNativeEventFilter(self)


class X11Motion(QObject):
    def __init__(self, app, callback):
        super().__init__()
        self.app, self.callback = app, callback
        self.display = None
        self.notifier = None

    def start(self, window):
        if self.app.platformName() != 'xcb':
            raise RuntimeError('当前会话不支持相对输入；请使用 Ubuntu 的 X11 或 XWayland 会话')
        self.x = C.CDLL(ctypes.util.find_library('X11') or 'libX11.so.6')
        self.xi = C.CDLL(ctypes.util.find_library('Xi') or 'libXi.so.6')
        class Mask(C.Structure):
            _fields_ = [('deviceid', C.c_int), ('length', C.c_int), ('mask', C.POINTER(C.c_ubyte))]
        class Cookie(C.Structure):
            _fields_ = [('type', C.c_int), ('serial', C.c_ulong), ('send_event', C.c_int),
                        ('display', C.c_void_p), ('extension', C.c_int), ('evtype', C.c_int),
                        ('cookie', C.c_uint), ('data', C.c_void_p)]
        class Valuators(C.Structure):
            _fields_ = [('length', C.c_int), ('mask', C.POINTER(C.c_ubyte)), ('values', C.POINTER(C.c_double))]
        class RawEvent(C.Structure):
            _fields_ = [('type', C.c_int), ('serial', C.c_ulong), ('send_event', C.c_int),
                        ('display', C.c_void_p), ('extension', C.c_int), ('evtype', C.c_int),
                        ('time', C.c_ulong), ('deviceid', C.c_int), ('sourceid', C.c_int),
                        ('detail', C.c_int), ('flags', C.c_int), ('valuators', Valuators),
                        ('raw_values', C.POINTER(C.c_double))]
        self.Cookie, self.RawEvent = Cookie, RawEvent
        specs = {
            'XOpenDisplay': ([C.c_char_p], C.c_void_p),
            'XCloseDisplay': ([C.c_void_p], C.c_int),
            'XDefaultRootWindow': ([C.c_void_p], C.c_ulong),
            'XConnectionNumber': ([C.c_void_p], C.c_int),
            'XPending': ([C.c_void_p], C.c_int),
            'XNextEvent': ([C.c_void_p, C.c_void_p], C.c_int),
            'XFlush': ([C.c_void_p], C.c_int),
            'XSync': ([C.c_void_p, C.c_int], C.c_int),
            'XQueryExtension': ([C.c_void_p, C.c_char_p, C.POINTER(C.c_int), C.POINTER(C.c_int), C.POINTER(C.c_int)], C.c_int),
            'XGetEventData': ([C.c_void_p, C.POINTER(Cookie)], C.c_int),
            'XFreeEventData': ([C.c_void_p, C.POINTER(Cookie)], None),
        }
        for name, (args, result) in specs.items():
            func = getattr(self.x, name)
            func.argtypes, func.restype = args, result
        self.xi.XIQueryVersion.argtypes = [C.c_void_p, C.POINTER(C.c_int), C.POINTER(C.c_int)]
        self.xi.XISelectEvents.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(Mask), C.c_int]
        self.display = self.x.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError('无法连接 X11 显示服务')
        try:
            opcode, event, error = C.c_int(), C.c_int(), C.c_int()
            if not self.x.XQueryExtension(self.display, b'XInputExtension', C.byref(opcode), C.byref(event), C.byref(error)):
                raise RuntimeError('X11 未提供 XInput 扩展')
            major, minor = C.c_int(2), C.c_int(1)
            if self.xi.XIQueryVersion(self.display, C.byref(major), C.byref(minor)) or (major.value, minor.value) < (2, 1):
                raise RuntimeError('相对输入需要 XInput 2.1 或更新版本')
            self.opcode = opcode.value
            bits = (C.c_ubyte * 4)()
            bits[17 >> 3] |= 1 << (17 & 7)  # XI_RawMotion, XIAllMasterDevices.
            mask = Mask(1, 4, bits)
            if self.xi.XISelectEvents(self.display, self.x.XDefaultRootWindow(self.display), C.byref(mask), 1):
                raise RuntimeError('无法订阅 XInput 原始移动事件')
            self.x.XSync(self.display, 1)  # Discard motion queued before capture starts.
            self.notifier = QSocketNotifier(self.x.XConnectionNumber(self.display), QSocketNotifier.Type.Read, self)
            self.notifier.activated.connect(self._drain)
        except BaseException:
            self.stop()
            raise

    def _drain(self, *unused):
        event = (C.c_long * 24)()
        while self.display and self.x.XPending(self.display):
            self.x.XNextEvent(self.display, C.byref(event))
            cookie = C.cast(C.byref(event), C.POINTER(self.Cookie))
            if cookie.contents.type != 35 or cookie.contents.extension != self.opcode:
                continue
            if self.x.XGetEventData(self.display, cookie):
                try:
                    if cookie.contents.evtype == 17:
                        raw = C.cast(cookie.contents.data, C.POINTER(self.RawEvent)).contents
                        axes, index = {}, 0
                        for axis in range(raw.valuators.length * 8):
                            if raw.valuators.mask[axis >> 3] & (1 << (axis & 7)):
                                axes[axis] = raw.raw_values[index]
                                index += 1
                        self.callback(axes.get(0, 0), axes.get(1, 0))
                finally:
                    self.x.XFreeEventData(self.display, cookie)

    def stop(self):
        if self.notifier:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.display:
            display, self.display = self.display, None
            self.x.XCloseDisplay(display)

    close = stop


def relative_motion(app, callback):
    if sys.platform == 'win32':
        return WindowsMotion(app, callback)
    if sys.platform.startswith('linux'):
        return X11Motion(app, callback)
    raise RuntimeError('当前操作系统不支持相对鼠标捕获')
