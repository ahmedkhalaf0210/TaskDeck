# -*- coding: utf-8 -*-
"""وظائف خاصة بويندوز. على الأنظمة الأخرى تعيد قيماً محايدة."""
import sys

from PySide6.QtCore import QAbstractNativeEventFilter

IS_WINDOWS = sys.platform == "win32"
WM_HOTKEY = 0x0312
HOTKEY_ID = 0x7D01

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32")

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    def _sig(fn, restype, *argtypes):
        fn.restype, fn.argtypes = restype, list(argtypes)

    _sig(kernel32.GetTickCount, wintypes.DWORD)
    _sig(user32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
    _sig(user32.GetLastInputInfo, wintypes.BOOL, ctypes.POINTER(LASTINPUTINFO))
    _sig(user32.OpenInputDesktop, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _sig(user32.CloseDesktop, wintypes.BOOL, wintypes.HANDLE)
    _sig(user32.GetForegroundWindow, wintypes.HWND)
    _sig(user32.SetForegroundWindow, wintypes.BOOL, wintypes.HWND)
    _sig(user32.GetClassNameW, ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _sig(user32.IsZoomed, wintypes.BOOL, wintypes.HWND)
    _sig(user32.GetWindowRect, wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    _sig(user32.MonitorFromWindow, wintypes.HANDLE, wintypes.HWND, wintypes.DWORD)
    _sig(user32.GetMonitorInfoW, wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(MONITORINFO))
    _sig(user32.RegisterHotKey, wintypes.BOOL, wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    _sig(user32.UnregisterHotKey, wintypes.BOOL, wintypes.HWND, ctypes.c_int)
    _sig(shell32.SHQueryUserNotificationState, ctypes.c_long, ctypes.POINTER(ctypes.c_int))


def idle_seconds():
    """المدة منذ آخر حركة ماوس أو ضغطة لوحة مفاتيح."""
    if not IS_WINDOWS:
        return 0.0
    info = LASTINPUTINFO(); info.cbSize = ctypes.sizeof(info)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0


def mouse_down():
    """هل زر الماوس مضغوط في أي برنامج؟"""
    return IS_WINDOWS and any(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x01, 0x02))


def screen_locked():
    if not IS_WINDOWS:
        return False
    desk = user32.OpenInputDesktop(0, False, 0x0100)
    if not desk:
        return True
    user32.CloseDesktop(desk)
    return False


def fullscreen_active():
    """هل يوجد فيديو أو لعبة أو عرض تقديمي بملء الشاشة؟"""
    if not IS_WINDOWS:
        return False
    state = ctypes.c_int()
    if shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value in (2, 3, 4):
        return True
    hwnd = user32.GetForegroundWindow()
    if not hwnd or user32.IsZoomed(hwnd):      # النافذة المكبّرة العادية ليست ملء شاشة
        return False
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, name, 64)
    if name.value in ("Progman", "WorkerW", "Shell_TrayWnd"):   # سطح المكتب
        return False
    rect, info = wintypes.RECT(), MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    monitor = user32.MonitorFromWindow(hwnd, 2)
    if not (user32.GetWindowRect(hwnd, ctypes.byref(rect))
            and user32.GetMonitorInfoW(monitor, ctypes.byref(info))):
        return False
    m = info.rcMonitor
    return (rect.left <= m.left and rect.top <= m.top
            and rect.right >= m.right and rect.bottom >= m.bottom)


def force_foreground(hwnd):
    if IS_WINDOWS:
        user32.SetForegroundWindow(hwnd)


class HotKey(QAbstractNativeEventFilter):
    """اختصار عام Ctrl+Alt+T يعمل من داخل أي برنامج."""
    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.registered = False

    def register(self):
        if IS_WINDOWS:
            mods = 0x0001 | 0x0002 | 0x4000      # Alt + Ctrl + بدون تكرار
            self.registered = bool(user32.RegisterHotKey(None, HOTKEY_ID, mods, ord("T")))
        return self.registered

    def unregister(self):
        if self.registered:
            user32.UnregisterHotKey(None, HOTKEY_ID)
            self.registered = False

    def nativeEventFilter(self, event_type, message):
        if IS_WINDOWS and bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.callback()
                return True, 0
        return False, 0
