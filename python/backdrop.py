"""Live Windows backdrop, composited behind the note. No screen capture."""
import ctypes as ct
from ctypes import wintypes as wt
import winreg


class Accent(ct.Structure):
    _fields_ = [("state", wt.DWORD), ("flags", wt.DWORD), ("color", wt.DWORD), ("animation", wt.DWORD)]


class Attribute(ct.Structure):
    _fields_ = [("key", ct.c_int), ("policy", ct.POINTER(Accent)), ("size", ct.c_size_t)]


class Contrast(ct.Structure):
    _fields_ = [("size", wt.UINT), ("flags", wt.DWORD), ("scheme", wt.LPWSTR)]


u, g = ct.WinDLL("user32"), ct.WinDLL("gdi32")
u.CreateWindowExW.restype = wt.HWND
u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ct.c_int, ct.c_int,
                              ct.c_int, ct.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, ct.c_void_p]
u.GetWindowRect.argtypes = [wt.HWND, ct.POINTER(wt.RECT)]
u.SetWindowRgn.argtypes = [wt.HWND, wt.HRGN, wt.BOOL]
u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT]
u.SetLayeredWindowAttributes.argtypes = [wt.HWND, wt.DWORD, ct.c_ubyte, wt.DWORD]
u.ShowWindow.argtypes = [wt.HWND, ct.c_int]
u.DestroyWindow.argtypes = [wt.HWND]
g.CreateRoundRectRgn.argtypes = [ct.c_int] * 6
g.CreateRoundRectRgn.restype = wt.HRGN
g.DeleteObject.argtypes = [wt.HANDLE]
accent = getattr(u, "SetWindowCompositionAttribute", None)
if accent:
    accent.argtypes = [wt.HWND, ct.POINTER(Attribute)]


def effects_enabled():
    info = Contrast(ct.sizeof(Contrast))
    if u.SystemParametersInfoW(0x0042, info.size, ct.byref(info), 0) and info.flags & 1:
        return False  # SPI_GETHIGHCONTRAST
    try:
        path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return bool(winreg.QueryValueEx(key, "EnableTransparency")[0])
    except OSError:
        return True


class Backdrop:
    """Windows chooses the blur radius. Mix its live blur with the unfiltered scene."""
    def __init__(self):
        self.hwnd = None
        self.visible = False
        self.failed = accent is None
        self.size = self.strength = None

    def create(self):
        # Layered, topmost tool window. Never activate it or intercept clicks.
        # SS_WHITERECT supplies a predictable colour key, not a white overlay.
        self.hwnd = u.CreateWindowExW(0x080800a8, "STATIC", "", 0x80000006, 0, 0, 1, 1,
                                     None, None, None, None)
        # ACCENT_ENABLE_BLURBEHIND. The region flag keeps the blur itself
        # clipped to the rounded mask, including on Windows 11.
        policy = Accent(3, 0x10, 0x01000000, 0)
        attr = Attribute(19, ct.pointer(policy), ct.sizeof(policy))
        return self.hwnd and accent(self.hwnd, ct.byref(attr))

    def sync(self, above, amount, diameter):
        if not amount or self.failed or (not self.visible and not effects_enabled()):
            self.hide()
            return
        rect = wt.RECT()
        if not u.GetWindowRect(above, ct.byref(rect)):
            self.hide()
            return
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if w < 2 or h < 2:
            self.hide()
            return
        if not self.hwnd and not self.create():
            self.disable()
            return
        if self.size != (w, h, diameter):
            region = g.CreateRoundRectRgn(0, 0, w+1, h+1, diameter, diameter)
            if not region or not u.SetWindowRgn(self.hwnd, region, True):
                if region:
                    g.DeleteObject(region)
                self.disable()
                return
            # On success Windows takes ownership of the region.
            self.size = w, h, diameter
        if self.strength != amount:
            alpha = (amount*255+50)//100
            if not u.SetLayeredWindowAttributes(self.hwnd, 0xffffff, alpha, 3):
                self.disable()
                return
            self.strength = amount
        if not u.SetWindowPos(self.hwnd, above, rect.left, rect.top, w, h, 0x50):
            self.disable()
            return
        self.visible = True

    def hide(self):
        if self.visible:
            u.ShowWindow(self.hwnd, 0)
            self.visible = False

    def disable(self):
        self.hide()
        if self.hwnd:
            u.DestroyWindow(self.hwnd)
            self.hwnd = None
        self.failed = True
