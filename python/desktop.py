"""Win32 desktop integration. No keyboard hooks or clipboard listener."""
import ctypes as ct
from ctypes import wintypes as wt
import os
import threading
import time


user = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32")
user.GetForegroundWindow.restype = wt.HWND
user.GetShellWindow.restype = wt.HWND
user.GetClientRect.argtypes = [wt.HWND, ct.POINTER(wt.RECT)]
user.ClientToScreen.argtypes = [wt.HWND, ct.POINTER(wt.POINT)]
user.IsWindowVisible.argtypes = [wt.HWND]
user.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
user.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
user.GetWindowLongW.argtypes = [wt.HWND, ct.c_int]
user.IsZoomed.argtypes = user.IsIconic.argtypes = [wt.HWND]
user.GetKeyState.restype = ct.c_short
user.RegisterHotKey.argtypes = [wt.HWND, ct.c_int, wt.UINT, wt.UINT]
user.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
kernel.GetCurrentThreadId.restype = wt.DWORD


def covers_screen(rect, screen, zoomed, caption):
    left, top, right, bottom = rect
    x0, y0, x1, y1 = screen
    if left > x0+1 or top > y0+1 or right < x1-1 or bottom < y1-1:
        return False
    # A normal maximized frame can overhang the work area by several pixels.
    if caption and zoomed:
        return False
    return True


def fullscreen(screen):
    hwnd = user.GetForegroundWindow()
    if not hwnd or hwnd == user.GetShellWindow() or user.IsIconic(hwnd) or not user.IsWindowVisible(hwnd):
        return False
    pid = wt.DWORD()
    user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
    if pid.value == os.getpid():
        return False
    name = ct.create_unicode_buffer(128)
    user.GetClassNameW(hwnd, name, len(name))
    if name.value in {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}:
        return False
    r = wt.RECT()
    origin = wt.POINT()
    if not user.GetClientRect(hwnd, ct.byref(r)) or not user.ClientToScreen(hwnd, ct.byref(origin)):
        return False
    caption = user.GetWindowLongW(hwnd, -16) & 0x00c00000 == 0x00c00000
    return covers_screen((origin.x, origin.y, origin.x+r.right, origin.y+r.bottom),
                         screen, user.IsZoomed(hwnd), caption)


def mouse_pressed():
    return user.GetKeyState(1) < 0 or user.GetKeyState(2) < 0


def animations_enabled():
    enabled = wt.BOOL(1)
    user.SystemParametersInfoW(0x1042, 0, ct.byref(enabled), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(enabled.value)


def spring(t):
    """Ease out, overshoot by at most 3.7%, then settle at exactly 1."""
    return 1 + (t-1)**2 * (2*t-1)


class HoverIntent:
    """Require a quiet interval in the thin trigger before showing any pixels."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.anchor = self.previous = None
        self.since = self.quiet_until = 0

    def sample(self, point, now, scale, at_edge):
        fast = False
        if self.previous:
            x, y, stamp = self.previous
            dt = now-stamp
            fast = 0 < dt < .15 and max(abs(point[0]-x), abs(point[1]-y)) > 900*dt*scale
        self.previous = (*point, now)
        if not at_edge:
            self.anchor = None
            return False
        if self.anchor is None or max(abs(a-b) for a,b in zip(point, self.anchor)) > 5*scale:
            self.anchor = point
            self.since = now
            self.quiet_until = now + (.068 if fast else .038)
        return now >= self.quiet_until


class CaptureKey:
    """Register just one OS shortcut on its own message queue, independent of Tk."""
    MESSAGE = 0x0312  # WM_HOTKEY
    ID = 0x4953
    MODIFIERS = {"Alt+V": 1, "Ctrl+Alt+V": 3}

    def __init__(self, name):
        self.name = name
        self.pending = threading.Event()
        self.ready = threading.Event()
        self.registered = False
        self.thread = threading.Thread(target=self._listen, name="IslandNote shortcut", daemon=True)
        self.thread.start()
        self.ready.wait()

    def _listen(self):
        msg = wt.MSG()
        self.tid = kernel.GetCurrentThreadId()
        try:
            # Establish the message queue before reporting success to the UI.
            user.PeekMessageW(ct.byref(msg), None, 0, 0, 0)
            self.registered = bool(user.RegisterHotKey(None, self.ID,
                                   0x4000 | self.MODIFIERS[self.name], ord("V")))  # MOD_NOREPEAT
        finally:
            self.ready.set()
        if not self.registered:
            return
        try:
            while user.GetMessageW(ct.byref(msg), None, 0, 0) > 0:
                if msg.message == self.MESSAGE and msg.wParam == self.ID:
                    self.sequence = user.GetClipboardSequenceNumber()
                    self.timestamp = time.monotonic()
                    self.pending.set()
        finally:
            user.UnregisterHotKey(None, self.ID)
            self.registered = False

    def take(self):
        if not self.pending.is_set():
            return False
        self.pending.clear()
        # Do not capture unrelated clipboard text after a long modal pause.
        return (time.monotonic()-self.timestamp < 1.5 and
                self.sequence == user.GetClipboardSequenceNumber())

    def close(self):
        if self.registered:
            user.PostThreadMessageW(self.tid, 0x0012, 0, 0)  # WM_QUIT
            self.thread.join(timeout=1)
