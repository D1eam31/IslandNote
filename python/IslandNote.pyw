"""IslandNote for Windows. Python/Tk and a local backup module, standard library only."""
from bisect import bisect_right
from datetime import datetime, timedelta
from dataclasses import replace
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import re
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from urllib.parse import urlsplit
import webbrowser
import winreg

import backup
import desktop
from backdrop import Backdrop
import display_settings as display
from note_browser import NoteBrowser, LabelEditor
from markdown_view import Markdown


BG, FG, SUB = "#182232", "#f6faff", "#b7c7dc"
ACCENT, TINT, SHELL = "#95f5da", "#23464b", "#26354a"
KEY = "#010203"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "IslandNote-Python"

# Only side docks leave a visible, click-through marker while idle.
EDGE_HEIGHT = 3
TAB_WIDTH, TAB_HEIGHT, TAB_HIT = 4, 64, 6
POLL_MS = 22
OPEN_MS, CLOSE_MS = 225, 165

# The Tk transparent-color window is layered on Windows. The preview should
# neither accept focus nor intercept a click intended for a browser tab below.
GWL_EXSTYLE = -20
PREVIEW_FLAGS = 0x00000020 | 0x08000000  # WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
SW_SHOWNOACTIVATE = 4
user32 = ctypes.WinDLL("user32")
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowLongW.restype = wintypes.LONG
set_window_owner = user32["SetWindowLongPtrW" if ctypes.sizeof(wintypes.HWND) == 8 else "SetWindowLongW"]
set_window_owner.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.HWND]
set_window_owner.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetForegroundWindow.restype = wintypes.HWND


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("bounds", wintypes.RECT), ("work", wintypes.RECT),
                ("flags", wintypes.DWORD), ("device", wintypes.WCHAR * 32)]


MonitorCallback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
                                     ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                       MonitorCallback, wintypes.LPARAM]


def monitors(root):
    """Return desktop and usable rectangles, primary first, in Tk's coordinate space."""
    found = []

    @MonitorCallback
    def collect(handle, dc, rect, data):
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            bounds, work = [(r.left, r.top, r.right, r.bottom) for r in (info.bounds, info.work)]
            if work[2] > work[0] and work[3] > work[1]:
                found.append((not (info.flags & 1), info.device, bounds, work))
        return True

    if user32.EnumDisplayMonitors(None, None, collect, 0) and found:
        return {name: (bounds, work) for _, name, bounds, work in sorted(found)}
    screen = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
    area = wintypes.RECT()
    if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
        return {"": (screen, (area.left, area.top, area.right, area.bottom))}
    return {"": (screen, screen)}


def monitor_at(screens, x, y):
    # Use the full display for hit testing, including the taskbar. Gaps can
    # occur between displays with different scaling or vertical offsets.
    def distance(name):
        l, t, r, b = screens[name][0]
        return max(l-x, 0, x-r+1)**2 + max(t-y, 0, y-b+1)**2
    return min(screens, key=distance)


def startup_command():
    python = Path(sys.executable).with_name("pythonw.exe")
    return f'"{python}" "{Path(__file__).resolve()}"'


def autostart():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, RUN_NAME)[0] == startup_command()
    except OSError:
        return False


PREFIX = re.compile(r"(?<![a-z0-9_@./%+\\-])(?:https?://|www\.)", re.I)
STOP = re.compile(r"[\s\x00-\x1f\x7f<>\"'\x60\\，。！？、；：‘’“”《》〈〉（）【】「」『』…—\u200b-\u200f\ufeff]")


def links(text):
    """Yield offsets and validated web targets, keeping balanced brackets in paths."""
    pos = 0
    while match := PREFIX.search(text, pos):
        start, pos = match.span()
        stop = STOP.search(text, pos)
        end = stop.start() if stop else len(text)
        counts = {"(": 0, "[": 0, "{": 0}
        pairs = {")": "(", "]": "[", "}": "{"}
        while pos < end:
            char = text[pos]
            if char in counts:
                counts[char] += 1
            elif char in pairs:
                key = pairs[char]
                if not counts[key]:
                    break
                counts[key] -= 1
            pos += 1
        raw = text[start:pos].rstrip(".,;:?!")
        if len(raw) <= len(match.group()) or len(raw) > 32768:
            continue
        url = "https://" + raw if raw.lower().startswith("www.") else raw
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
                continue
            if parsed.port is not None and not 1 <= parsed.port <= 65535:
                continue
        except ValueError:
            continue
        yield start, start + len(raw), url


def blank():
    return {"title": "", "body": "", "offset": 0.0}


def load(path):
    if not path.exists():
        return [blank()], 0
    return backup.decode(path.read_bytes())


def save(path, notes, selected):
    raw = json.dumps({"notes": notes, "selected": selected}, ensure_ascii=False).encode("utf-8")
    backup.write_atomic(path, raw)


def directories(home):
    # A marker travels with portable installations. Existing installations keep their old folder.
    if (home / "IslandNote.portable").is_file():
        return home / "data", home / "backup"
    folder = Path(os.environ["LOCALAPPDATA"]) / "IslandNote-Python"
    return folder, folder / "backup"


def check_data(path, history):
    try:
        backup.decode(path.read_bytes())
        return True
    except FileNotFoundError:
        if not backup.available(history):
            return True
        reason = "找不到便签文件。"
    except ValueError:
        reason = "便签文件损坏。原文件将另存到备份目录。"
    for source in backup.available(history):
        try:
            backup.decode(source.read_bytes())
        except (ValueError, OSError):
            continue
        if not messagebox.askyesno("恢复便签", reason + "\n恢复最近可用的备份吗？\n" + source.name,
                                   default="no"):
            return False
        backup.restore(path, history, source)
        return True
    raise ValueError("没有可用的便签备份，未覆盖原文件。")


def glass_shell(canvas, w, h, px):
    """Draw a cool reflected rim, with the strongest light at the upper left."""
    radius = min(px(36), h//2, w//2)
    for depth, color in enumerate(("#8098b4", "#405773", "#364b66", "#30435c",
                                    "#2d3e55", "#2a3a50", "#28374c", SHELL)):
        d = px(depth)
        if d >= radius:
            break
        r, x, y = radius, w-d, h-d
        canvas.create_polygon(d,r, d,d, r,d, w-r,d, x,d, x,r, x,h-r, x,y,
                              w-r,y, r,y, d,y, d,h-r, smooth=True, splinesteps=24, fill=color, outline="")
    r = radius
    for y, colors in ((1, ("#a6dbec", "#e1f2ff", "#a9c0dc", "#8096b3", "#637693", "#576989")),
                      (h-2, ("#455873", "#4a607b", "#627e98", "#7f9eb5", "#9ac5d6", "#708ca6"))):
        for i, color in enumerate(colors):
            canvas.create_line(r+(w-2*r)*i/6, y, r+(w-2*r)*(i+1)/6, y, fill=color, width=px(1))
    canvas.create_line(1, r/2, 1,1, r/2,1, r,1, smooth=True, fill="#a6dbec", width=px(1))
    canvas.create_line(w-2, h-r/2, w-2,h-2, w-r/2,h-2, w-r,h-2, smooth=True, fill="#80a7bb", width=px(1))


def pill(widget, accent):
    """A reusable rounded button image with a light-catching upper edge."""
    w, h = widget.winfo_reqwidth(), widget.winfo_reqheight()
    img = tk.PhotoImage(master=widget, width=w, height=h)
    start, end = ((57, 104, 107), (34, 64, 73)) if accent else ((66, 85, 110), (39, 53, 74))
    r = min(w, h) / 2
    for y in range(h):
        dy = max(0, abs(y+.5-h/2)-(h/2-r))
        pad = round(r - math.sqrt(max(0, r*r-dy*dy)))
        color = "#%02x%02x%02x" % tuple(round(a+(b-a)*y/h) for a,b in zip(start, end))
        if y == 0:
            color = "#85c6c5" if accent else "#8296b2"
        img.put(color, to=(pad, y, w-pad, y+1))
    return img


class Foreground(tk.Toplevel):
    """Keep the text opaque over a translucent, fully interactive Tk window.

    Tk's -alpha normally fades all controls. A colour-keyed, click-through
    window paints just their foreground. The peer shares the Text buffer,
    formatting and link tags, without duplicating the document or its undo log.
    """
    def __init__(self, island):
        super().__init__(island.root, bg=BG)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True, "-transparentcolor", BG)
        self.body = island.body
        self.peer = self._w + ".ink"
        # Tk can replay undo through the newest peer, which must therefore be
        # writable. Disable input bindings and focus instead of disabling edits.
        self.body.peer_create(self.peer, state="normal", bg=BG, fg=FG, takefocus=False,
                              exportselection=False, highlightthickness=0, borderwidth=0,
                              wrap="char", selectbackground=TINT, inactiveselectbackground=TINT)
        self.tk.call("bindtags", self.peer, ())
        self.peer_style = None
        self.entry = island.entry
        self.title_ink = tk.Entry(self, textvariable=island.title, font=self.entry.cget("font"),
                                  bg=BG, fg=FG, bd=0, selectbackground=TINT,
                                  exportselection=False, takefocus=False)
        self.bar = island.bar
        self.thumb = tk.Frame(self, bg="#555d69")
        self.labels = {}
        for frame in (island.heading.master, island.status.master, island.empty):
            for widget in frame.winfo_children():
                if isinstance(widget, tk.Label):
                    self.labels[widget] = tk.Label(self, **{
                        key: widget.cget(key) for key in ("font", "anchor", "padx", "pady", "compound")})
        self.update_idletasks()
        self.hwnd = user32.GetAncestor(self.winfo_id(), 2)
        # Keep ink above its owner even when the user clicks the underlying editor.
        set_window_owner(self.hwnd, -8, island.hwnd)  # GWLP_HWNDPARENT
        style = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style | PREVIEW_FLAGS)

    def bounds(self, widget):
        x = y = 0
        child = widget
        while child is not self.master:
            x += child.winfo_x()
            y += child.winfo_y()
            child = child.master
        return ("-x", x, "-y", y, "-width", widget.winfo_width(), "-height", widget.winfo_height())

    def refresh(self):
        self.geometry(self.master.winfo_geometry())
        for source, label in self.labels.items():
            if source.winfo_ismapped():
                label.configure(text=source.cget("text"), fg=source.cget("fg"), bg=BG,
                                image=source.cget("image"))
                self.tk.call("place", label, *self.bounds(source))
            else:
                label.place_forget()
        if self.entry.winfo_ismapped():
            self.tk.call("place", self.title_ink, *self.bounds(self.entry))
            self.title_ink.xview(self.entry.index("@0"))
            if self.entry.selection_present():
                self.title_ink.selection_range(self.entry.index("sel.first"), self.entry.index("sel.last"))
            else:
                self.title_ink.selection_clear()
        else:
            self.title_ink.place_forget()
        if self.body.winfo_ismapped():
            style = tuple(arg for key in ("font", "spacing1", "spacing2", "spacing3", "padx", "pady")
                          for arg in ("-" + key, self.body.cget(key)))
            if style != self.peer_style:
                self.tk.call(self.peer, "configure", *style)
                self.peer_style = style
            self.tk.call("place", self.peer, *self.bounds(self.body))
        else:
            self.tk.call("place", "forget", self.peer)
        if not self.winfo_ismapped():
            self.update_idletasks()
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        self.sync_view()

    def sync_view(self):
        if self.bar.find_all() and self.bar.winfo_ismapped():
            x, y, right, bottom = self.bar.coords("all")
            _, left, _, top, *_ = self.bounds(self.bar)
            self.thumb.place(x=left+x, y=top+y, width=right-x, height=bottom-y)
        else:
            self.thumb.place_forget()
        if self.body.winfo_ismapped():
            # Tk measures wrapped lines lazily in each view. Fractions can differ
            # for a long note, so align the first visible line and its pixel offset.
            first = self.body.index("@0,0")
            line = self.body.dlineinfo(first)
            if line:
                self.tk.call(self.peer, "yview", first)
                target = self.tk.call(self.peer, "dlineinfo", first)
                if target and target[1] != line[1]:
                    self.tk.call(self.peer, "yview", "scroll", target[1] - line[1], "pixels")
            self.tk.call(self.peer, "tag", "remove", "sel", "1.0", "end")
            selection = self.body.tag_ranges("sel")
            if selection:
                self.tk.call(self.peer, "tag", "add", "sel", *selection)


class Island:
    def __init__(self, root, path, history=None):
        self.root, self.path = root, path
        root.withdraw()
        self.history = history or path.parent / "backup"
        self.backup_error = False
        self.notes, self.i = load(path)
        self.scale = max(1, root.winfo_fpixels("1i") / 96)
        self.settings_path = path.with_name("settings.json")
        self.screens = monitors(root)
        self.display = display.load(self.settings_path, display.limits(1200, 900))
        self.area = self.work_area()
        self.next_area_check = 0
        self.measure()
        self.drag = self.drag_target = None
        self.intent = desktop.HoverIntent()
        self.suppressed = False
        self.next_fullscreen_check = self.hold_until = 0
        self.capture_key = self.notice = self.notice_job = None
        self.key_conflict = False
        self.phase = "hidden"
        self.wait_for_exit = False
        self.editing = self.pinned = self.busy = False
        self.dirty = self.error = False
        self.hover_job = self.leave_job = self.anim_job = self.save_job = self.toast_job = None
        self.progress = 0.0
        self.foreground = self.foreground_job = self.settings_dialog = self.prepare_job = None
        self.backdrop = Backdrop()
        self.title = tk.StringVar(root)
        self.title.trace_add("write", self.changed)
        root.title("便签岛 · IslandNote")
        root.overrideredirect(True)
        root.configure(bg=KEY)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", KEY)
        # On Windows, Tk may activate its newly created borderless wrapper even
        # while withdrawn. Release that initial activation before receiving input.
        root.update_idletasks()
        self.hwnd = user32.GetAncestor(root.winfo_id(), 2)  # GA_ROOT
        self.preview_style(True)
        if user32.GetForegroundWindow() == self.hwnd:
            root.attributes("-alpha", 0)
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            root.withdraw()
            root.attributes("-alpha", 1)
        self.canvas = tk.Canvas(root, bg=KEY, bd=0, highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.card = tk.Frame(root, bg=SHELL)
        self.build()
        self.markdown = Markdown(self, links)
        root.bind("<Configure>", self.sync_glass, add="+")
        root.bind("<FocusIn>", self.sync_glass, add="+")
        self.style_body()
        self.read()
        root.bind("<Enter>", self.enter)
        root.bind("<Leave>", self.leave)
        root.bind("<Control-Return>", lambda e: self.finish())
        root.bind("<Control-n>", lambda e: self.new())
        root.bind("<Control-Tab>", lambda e: self.step(1))
        root.bind("<Control-comma>", lambda e: self.show_settings())
        root.bind("<Control-f>", self.browse)
        root.bind("<Escape>", self.escape)
        root.bind("<Alt-F4>", lambda e: self.close())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.hourly_backup()
        self.hide()
        self.pointer_job = root.after(POLL_MS, self.watch_pointer)
        root.bind("<Destroy>", self.stop_jobs, add="+")

    def stop_jobs(self, event):
        if event.widget is self.root:
            self.markdown.cancel()
            if self.capture_key:
                self.capture_key.close()
            self.backdrop.disable()
            for job in ("pointer_job", "backup_job", "hover_job", "leave_job", "notice_job",
                        "anim_job", "save_job", "toast_job", "foreground_job", "prepare_job"):
                self.cancel(job)

    def save_version(self, force=False):
        try:
            result = backup.snapshot(self.path, self.history, force=force)
            self.backup_error = False
            return result
        except (OSError, ValueError):
            self.backup_error = True
            return None
        finally:
            self.update_status()

    def hourly_backup(self):
        self.save_version()
        now = datetime.now()
        next_hour = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        delay = int((next_hour - now).total_seconds() * 1000) + 1000
        self.backup_job = self.root.after(delay, self.hourly_backup)

    def manual_backup(self):
        self.remember()
        self.flush()
        if self.error:
            return
        if self.save_version(force=True):
            self.toast("已备份到本机")
        elif not self.backup_error:
            self.toast("还没有保存的便签")

    def open_history(self):
        try:
            self.history.mkdir(parents=True, exist_ok=True)
            os.startfile(str(self.history))
        except OSError:
            self.toast("无法打开备份目录")

    def restore_version(self):
        self.busy = True
        try:
            self.remember()
            self.flush()
            if self.error:
                return
            if not backup.available(self.history):
                self.toast("还没有可用备份")
                return
            choice = filedialog.askopenfilename(parent=self.root, title="选择便签岛备份",
                                                initialdir=str(self.history), filetypes=[("便签备份", "*.json")])
            if not choice:
                return
            source = Path(choice)
            if messagebox.askyesno("恢复便签", "用以下版本替换全部便签吗？\n" + source.name +
                                   "\n恢复前将备份当前内容。", default="no", parent=self.root):
                self.notes, self.i = backup.restore(self.path, self.history, source)
                self.backup_error = False
                self.read()
                self.toast("已恢复便签")
        except (OSError, ValueError):
            messagebox.showerror("恢复失败", "请检查备份文件和目录权限。当前便签未被替换。", parent=self.root)
        finally:
            self.busy = False
            self.leave()

    @property
    def note(self):
        return self.notes[self.i]

    @property
    def open(self):
        return self.phase == "open"

    def px(self, n):
        return round(self.scale * n)

    def font(self, n, bold=False):
        return ("Microsoft YaHei UI", -self.px(n), "bold" if bold else "normal")

    def work_area(self):
        return self.screens.get(self.display.monitor, next(iter(self.screens.values())))[1]

    def size_limits(self):
        left, top, right, bottom = self.area
        return display.limits(max(self.display.width, int((right-left) / self.scale)),
                              max(self.display.height, int((bottom-top) / self.scale)))

    def measure(self):
        left, top, right, bottom = self.area
        self.width = min(self.px(self.display.width), right-left)
        self.height = min(self.px(self.display.height), bottom-top)
        self.small = (min(self.width, self.px(168)),
                      min(self.height, self.px(TAB_HEIGHT if self.display.vertical else 34)))

    def check_area(self):
        # Reposition an idle side marker too, even if the mouse never goes near it.
        now = time.monotonic()
        if now < self.next_area_check or self.drag or self.busy or self.anim_job:
            return
        self.next_area_check = now + 1
        self.screens = monitors(self.root)
        area = self.work_area()
        if area != self.area:
            self.area = area
            self.measure()
            if self.open:
                self.draw(1)
                self.place_card()
            else:
                self.hide()

    def style_body(self):
        gap = self.px(self.display.line_gap)
        # spacing2 applies to soft wraps, spacing3 + spacing1 to explicit newlines.
        self.body.configure(font=self.font(self.display.font_size), spacing1=gap//2,
                            spacing2=gap, spacing3=gap-gap//2)
        self.markdown.configure()

    @property
    def translucent(self):
        return self.backdrop.visible or bool(self.display.transparency)

    def prepare_glass(self):
        # Build the hidden text peer during the dwell, not on the last frame
        # of the first expansion. Neither native layer is visible in preview.
        self.prepare_job = None
        if self.phase == "preview" and self.foreground is None:
            self.foreground = Foreground(self)

    def sync_glass(self, event=None):
        if not self.open or self.progress != 1 or (event and event.widget is not self.root):
            return
        was_translucent = self.translucent
        self.backdrop.sync(self.hwnd, self.display.blur, self.px(36))
        # The glass has a translucent tint even at the solid end of the slider.
        # The existing foreground window keeps all text and links fully opaque.
        opacity = (1 - self.display.transparency / 100) * (.72 if self.backdrop.visible else 1)
        if abs(self.root.attributes("-alpha") - opacity) > .001:
            self.root.attributes("-alpha", opacity)
        if self.settings_dialog and self.settings_dialog.winfo_exists():
            self.settings_dialog.blur_status(not self.display.blur or self.backdrop.visible)
        if event and self.translucent != was_translucent:
            self.show_foreground(self.translucent)

    def refresh_foreground(self, event=None):
        if self.open and self.translucent and self.foreground_job is None and self.card.winfo_ismapped():
            self.foreground_job = self.root.after_idle(self.paint_foreground)

    def paint_foreground(self):
        try:
            if self.foreground is None:
                self.foreground = Foreground(self)
            self.foreground.refresh()
            if self.settings_dialog and self.settings_dialog.winfo_ismapped():
                self.settings_dialog.lift(self.foreground)
        finally:
            self.foreground_job = None

    def show_foreground(self, enabled):
        self.cancel("foreground_job")
        if enabled:
            self.refresh_foreground()
        elif self.foreground is not None:
            self.foreground.withdraw()

    def preview_display(self, prefs):
        old = self.display
        self.display = prefs
        self.area = self.work_area()
        if (old.font_size, old.line_gap) != (prefs.font_size, prefs.line_gap):
            self.style_body()
        self.measure()
        if self.open:
            self.draw(1)
            self.place_card()

    def show_settings(self):
        if not self.open or self.busy or self.drag:
            return
        self.settle_opening()
        self.busy = True
        self.cancel("leave_job")
        self.cancel("anim_job")
        self.remember()
        try:
            dialog = display.SettingsDialog(self.root, self.display, self.size_limits(),
                                            self.px, self.font, self.preview_display, self.settings_path, self.area)
            self.settings_dialog = dialog
            dialog.blur_status(not self.display.blur or self.backdrop.visible)
            dialog.show()
            if dialog.saved:
                self.toast("显示设置已保存")
            if self.editing:
                self.body.focus_set()
        finally:
            self.settings_dialog = None
            self.busy = False
            self.leave()

    def place_card(self):
        self.card.place(x=self.px(17), y=self.px(9), width=self.width-self.px(34),
                        height=self.height-self.px(18))
        # Finish mapping the text and resolving the final animation frame
        # before synchronizing the native backdrop and its sharp text peer.
        self.root.update_idletasks()
        self.sync_glass()
        self.show_foreground(self.translucent)

    def caption(self, limit):
        text = self.note["title"].strip() or "随手记"
        return text if len(text) <= limit else text[:limit - 1] + "…"

    def draw(self, progress):
        self.progress = progress
        self.reflection_x = None
        if progress < 1 or not self.open:
            self.root.attributes("-alpha", 1 - min(progress, 1) * self.display.transparency / 100)
        left, top, right, bottom = self.area
        w, h = (min(limit, b+self.px(14), round(a + (b-a)*progress))
                for a, b, limit in zip(self.small, (self.width, self.height), (right-left, bottom-top)))
        left, top = self.display.origin(self.area, (w, h))
        self.root.geometry(f"{w}x{h}+{left}+{top}")
        c = self.canvas
        c.delete("all")
        glass_shell(c, w, h, self.px)
        if 0 < progress < 1:
            # A reflected highlight follows the opening glass, from the docked side.
            span = min(w*.28, self.px(88))
            x = span + (w-2*span) * (1-progress if self.display.edge == "right" else progress)
            y = h-self.px(3) if self.display.edge == "bottom" else self.px(2)
            for fraction, color in ((.8, "#7392ae"), (.48, "#b0d9df"), (.19, "#f4ffff")):
                c.create_line(x-span*fraction, y, x+span*fraction, y, fill=color, width=self.px(1))
        if not progress:
            p = self.px
            middle = h//2
            c.create_oval(p(14), middle-p(4), p(22), middle+p(4), fill=ACCENT, outline="")
            title_y = middle - p(9) if self.display.vertical else middle
            c.create_text(w/2, title_y, text=self.caption(8), font=self.font(13, True), fill=FG)
            if self.display.vertical:
                c.create_text(w/2, middle+p(11), text="悬停展开", font=self.font(11), fill=SUB)
            dx, dy = {"top": (0, 1), "bottom": (0, -1), "left": (1, 0), "right": (-1, 0)}[self.display.edge]
            x, y = w-p(20), middle
            c.create_line(x-p(dx*2+dy*4), y-p(dy*2-dx*4), x+p(2*dx), y+p(2*dy),
                          x-p(dx*2-dy*4), y-p(dy*2+dx*4), fill=SUB, width=p(1.5))

    def reflect(self):
        # Shift two fine highlights in opposite directions along the glass rim.
        # Repaint only the highlights, only while the pointer is moving.
        if not self.backdrop.visible or self.drag or self.busy:
            return
        x = self.root.winfo_pointerxy()[0] - self.root.winfo_rootx()
        if self.reflection_x is not None and abs(x-self.reflection_x) < self.px(3):
            return
        self.reflection_x = x
        c, w = self.canvas, self.width
        c.delete("reflection")
        span = min(w//5, self.px(90))
        margin = span + self.px(20)
        center = max(margin, min(w-margin, x))
        for x, y, colors in (
                (center, self.px(2), ("#546d88", "#7394ae", "#9cc9da", "#c8f5ff", "#efffff")),
                (w-center, self.height-self.px(3), ("#435977", "#577893", "#729eb1", "#9bc9cb"))):
            for i, color in enumerate(colors):
                r = round(span * (1-i/len(colors))**2)
                c.create_line(x-r, y, x+r, y, width=self.px(1), fill=color, tags="reflection")

    def animate(self, opening):
        self.cancel("anim_job")
        start, initial, target = time.monotonic(), self.progress, int(opening)
        duration = (OPEN_MS if opening else CLOSE_MS) if desktop.animations_enabled() else 0
        self.card.place_forget()

        def frame():
            self.anim_job = None
            t = min(1.0, (time.monotonic()-start)*1000/duration) if duration else 1
            eased = desktop.spring(t) if opening else t*t*(3-2*t)
            self.draw(target if t == 1 else initial + (target-initial)*eased)
            if t < 1:
                if opening and t >= .55 and not self.card.winfo_ismapped():
                    # Reveal the content during the small settling motion.
                    self.card.place(x=self.px(17), y=self.px(9), width=self.width-self.px(34),
                                    height=self.height-self.px(18))
                self.anim_job = self.root.after(14, frame)
            elif opening:
                self.place_card()
                self.root.after_idle(self.restore)
                if self.key_conflict:
                    self.toast("快捷键被占用 · 点「…」更换")
                self.leave()
            else:
                self.hide()
        frame()

    def settle_opening(self):
        # A visible header must respond even during the spring's last few frames.
        if self.open and self.anim_job:
            self.cancel("anim_job")
            self.draw(1)
            self.place_card()
            self.restore()

    def cancel(self, attr):
        job = getattr(self, attr)
        if job is not None:
            self.root.after_cancel(job)
            setattr(self, attr, None)

    def inside(self):
        x, y = self.root.winfo_pointerxy()
        return (0 <= x-self.root.winfo_rootx() < self.root.winfo_width() and
                0 <= y-self.root.winfo_rooty() < self.root.winfo_height())

    def at_edge(self):
        x, y = self.root.winfo_pointerxy()
        if self.display.vertical:
            w, h = self.px(TAB_HIT), self.small[1]
        else:
            w, h = self.small[0], self.px(EDGE_HEIGHT)
        left, top = self.display.origin(self.area, (w, h))
        return left <= x < left+w and top <= y < top+h

    def show_passive(self):
        self.root.update_idletasks()
        self.preview_style(True)
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)

    def preview_style(self, enabled):
        style = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        updated = style | PREVIEW_FLAGS if enabled else style & ~PREVIEW_FLAGS
        if updated != style:
            user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, updated)

    def check_fullscreen(self, now, force=False):
        if not force and now < self.next_fullscreen_check:
            return self.suppressed
        self.next_fullscreen_check = now + .18
        screen, _ = self.screens.get(self.display.monitor, next(iter(self.screens.values())))
        active = not (self.pinned or self.editing or self.busy or self.drag) and desktop.fullscreen(screen)
        if active != self.suppressed:
            self.suppressed = active
            if active:
                if self.notice:
                    self.notice.withdraw()
                self.cancel("anim_job")
                if self.open:
                    self.remember()
                    self.flush()
                self.show_foreground(False)
                self.card.place_forget()
                self.preview_style(True)
                self.progress = 0
                self.root.attributes("-alpha", 1)
            self.wait_for_exit = self.at_edge()
            self.hide()
        return active

    def watch_pointer(self):
        # A leave event can be missed during a resize, popup or drag. Recheck
        # the actual pointer, including at the transparent corners of the pill.
        self.check_area()
        now = time.monotonic()
        paused = self.check_fullscreen(now)
        if self.capture_key and self.capture_key.take():
            self.quick_capture()
        if paused:
            self.pointer_job = self.root.after(70, self.watch_pointer)
            return
        if self.phase == "hidden":
            at_edge = self.at_edge()
            pressed = at_edge and desktop.mouse_pressed()
            if not at_edge:
                self.wait_for_exit = False
            elif pressed:
                self.wait_for_exit = True
            ready = self.intent.sample(self.root.winfo_pointerxy(), now, self.scale,
                                       at_edge and not self.wait_for_exit)
            if ready and not self.check_fullscreen(now, force=True):
                if self.notice:
                    self.notice.withdraw()
                self.phase = "preview"
                self.draw(0)
                self.show_passive()
                delay = self.display.dwell_ms - (time.monotonic()-self.intent.since)*1000
                self.hover_job = self.root.after(max(1, math.ceil(delay)), self.expand)
                if self.foreground is None and (self.display.transparency or self.display.blur):
                    self.prepare_job = self.root.after_idle(self.prepare_glass)
        elif self.phase in ("preview", "open"):
            if self.phase == "preview" and desktop.mouse_pressed():
                self.wait_for_exit = True
                self.hide()
            elif self.inside():
                self.reflect()
                self.enter()
            else:
                self.leave()
        self.pointer_job = self.root.after(POLL_MS, self.watch_pointer)

    def hide(self):
        self.backdrop.hide()
        self.intent.reset()
        self.cancel("prepare_job")
        self.cancel("hover_job")
        self.cancel("leave_job")
        self.phase = "hidden"
        if self.suppressed or not self.display.vertical:
            self.root.withdraw()
            return
        w, h = self.px(TAB_WIDTH), self.small[1]
        x, y = self.display.origin(self.area, (w, h))
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.canvas.delete("all")
        self.canvas.create_line(w/2, w/2, w/2, h-w/2, fill=ACCENT, width=w, capstyle="round")
        self.show_passive()

    def enter(self, event=None):
        self.cancel("leave_job")

    def leave(self, event=None):
        if self.drag or self.inside() or time.monotonic() < self.hold_until:
            return
        if self.phase == "preview":
            self.hide()
        elif self.open and not self.pinned and not self.busy and self.leave_job is None:
            if self.display.leave_ms:
                self.leave_job = self.root.after(self.display.leave_ms, self.collapse)
            else:
                # Let pending menu commands (including opening settings) run first.
                self.leave_job = self.root.after_idle(self.collapse)

    def expand(self):
        self.hover_job = None
        if self.phase != "preview" or self.check_fullscreen(time.monotonic(), force=True):
            return
        if not self.inside() or desktop.mouse_pressed():
            self.hide()
            return
        self.phase = "open"
        self.preview_style(False)
        self.animate(True)

    def collapse(self, force=False):
        self.cancel("leave_job")
        if self.drag:
            return
        if force:
            self.wait_for_exit = self.at_edge()
            if self.phase == "preview":
                self.hide()
                return
        if not self.open or (not force and (self.inside() or self.pinned or self.busy)):
            return
        if force and self.pinned:
            self.pin()
        if not self.editing:
            self.remember()
        self.finish()
        self.phase = "closing"
        self.hold_until = 0
        self.backdrop.hide()
        self.show_foreground(False)
        self.preview_style(True)
        self.animate(False)

    def begin_drag(self, event):
        if not self.open or self.busy:
            return
        self.settle_opening()
        self.cancel("leave_job")
        self.screens = monitors(self.root)
        pointer = event.x_root, event.y_root
        grab = event.x_root - self.root.winfo_rootx(), event.y_root - self.root.winfo_rooty()
        self.drag = pointer, grab, event.widget is self.heading
        self.drag_target = None

    def move_drag(self, event):
        if not self.drag:
            return
        start, grab, _ = self.drag
        x, y = event.x_root, event.y_root
        if not self.drag_target and max(abs(x-start[0]), abs(y-start[1])) < self.px(4):
            return
        if self.drag_target is None and not self.editing:
            self.handle.focus_set()
        name = monitor_at(self.screens, x, y)
        area = self.screens[name][1]
        left, top, right, bottom = area
        w = min(self.px(self.display.width), right-left)
        h = min(self.px(self.display.height), bottom-top)
        px = max(left, min(right-w, x-grab[0]))
        py = max(top, min(bottom-h, y-grab[1]))
        if (w, h) != (self.width, self.height):
            self.width, self.height = w, h
            self.canvas.delete("all")
            glass_shell(self.canvas, w, h, self.px)
            self.place_card()
        self.root.geometry(f"{w}x{h}+{px}+{py}")
        target = replace(self.display, monitor=name).docked(area, (w, h), (x, y), grab)
        if not self.drag_target or (self.drag_target.edge, self.drag_target.monitor) != (target.edge, name):
            self.cancel("toast_job")
            prefix = ""
            if len(self.screens) > 1:
                prefix = "主屏 · " if name == next(iter(self.screens)) else "副屏 · "
            self.status.configure(text=prefix + "松开停靠" + display.EDGES[target.edge])
            self.refresh_foreground()
        self.drag_target = target

    def end_drag(self, event):
        if not self.drag:
            return
        self.move_drag(event)
        rename = self.drag[2]
        target = self.drag_target
        self.drag = self.drag_target = None
        if target:
            self.dock(target)
        elif rename:
            self.edit(True)
        self.leave()

    def dock(self, target):
        try:
            target.save(self.settings_path)
        except OSError:
            self.preview_display(self.display)
            self.toast("未能保存停靠位置")
            return
        self.preview_display(target)
        self.toast("已停靠" + display.EDGES[target.edge])

    def center(self, event=None):
        if self.open and not self.busy:
            self.drag = self.drag_target = None
            self.dock(replace(self.display, edge="top", position=50))
            self.leave()

    def next_screen(self):
        self.screens = monitors(self.root)
        names = list(self.screens)
        index = names.index(self.display.monitor) if self.display.monitor in names else 0
        self.dock(replace(self.display, monitor=names[(index+1) % len(names)]))
        self.leave()

    def escape(self, event=None):
        if self.drag:
            self.drag = self.drag_target = None
            self.preview_display(self.display)
            self.update_status()
            self.leave()
        elif self.editing:
            self.finish()
        else:
            self.collapse(True)
        return "break"

    def build(self):
        p = self.px
        self.card.columnconfigure(0, weight=1)
        self.card.rowconfigure(2, weight=1)
        top = tk.Frame(self.card, bg=SHELL)
        top.grid(row=0, sticky="ew", pady=(0, p(7)))
        bottom = tk.Frame(self.card, bg=SHELL)
        bottom.grid(row=4, sticky="ew", pady=(p(8), 0))
        inset = tk.Canvas(self.card, bg=SHELL, width=1, height=1, highlightthickness=0)
        inset.grid(row=2, sticky="nsew")

        def draw_inset(event):
            w, h = event.width-1, event.height-1
            r = min(p(21), w//2, h//2)
            inset.delete("all")
            inset.create_polygon(0,r, 0,0, r,0, w-r,0, w,0, w,r, w,h-r, w,h, w-r,h, r,h, 0,h, 0,h-r,
                                 smooth=True, splinesteps=18, fill=BG, outline="#43566e")
            inset.create_line(r, 1, w-r, 1, fill="#111b2b")
        inset.bind("<Configure>", draw_inset)

        def button(frame, text, action, side="left", accent=False):
            b = tk.Label(frame, text=text, cursor="hand2", font=self.font(13, accent),
                         padx=p(9), pady=p(6), bg=frame.cget("bg"), fg=ACCENT if accent else FG)
            if text == "固定":
                b.configure(text="已固定")
            b.hover = pill(b, False)
            # Keep pixel dimensions even when the idle button has no visible fill.
            b.normal = pill(b, True) if accent else tk.PhotoImage(master=b, width=1, height=1)
            b.configure(text=text, image=b.normal, compound="center", width=b.winfo_reqwidth(),
                        height=b.winfo_reqheight(), padx=0, pady=0, bd=0)
            def highlight(active):
                b.configure(image=b.hover if active else b.normal)
                self.refresh_foreground()
            b.bind("<Enter>", lambda e: highlight(True))
            b.bind("<Leave>", lambda e: highlight(False))
            b.bind("<Button-1>", lambda e: action())
            if side:
                b.pack(side=side)
            return b

        button(top, "•••", self.menu, "right")
        button(top, "＋", self.new, "right")
        button(top, "搜索", self.browse, "right")
        self.pin_button = button(top, "固定", self.pin, "right")
        self.handle = tk.Label(top, text="●", fg=ACCENT, bg=SHELL, font=self.font(11),
                               cursor="fleur", padx=p(6), pady=p(5))
        self.handle.pack(side="left")
        self.heading = tk.Label(top, font=self.font(16, True), fg=FG, bg=SHELL, anchor="w", cursor="fleur")
        for widget in (top, self.handle, self.heading):
            widget.bind("<ButtonPress-1>", self.begin_drag)
            widget.bind("<B1-Motion>", self.move_drag)
            widget.bind("<ButtonRelease-1>", self.end_drag)
        self.handle.bind("<Double-Button-1>", self.center)
        self.entry = tk.Entry(top, font=self.font(16, True), fg=FG, bg=SHELL, bd=0, insertbackground=ACCENT,
                              textvariable=self.title, selectbackground=TINT)
        self.entry.bind("<Return>", lambda e: self.body.focus_set())
        for event in ("<KeyRelease>", "<ButtonRelease-1>", "<B1-Motion>"):
            self.entry.bind(event, self.refresh_foreground)
        self.content = tk.Frame(self.card, bg=BG)
        self.content.grid(row=2, sticky="nsew", padx=p(10), pady=p(10))
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)
        self.bar = tk.Canvas(self.content, width=p(8), bg=BG, highlightthickness=0, cursor="hand2")
        self.bar.grid(row=0, column=1, sticky="ns")
        self.bar.bind("<Configure>", lambda e: self.scrolled(*self.body.yview()))
        for action in ("<Button-1>", "<B1-Motion>"):
            self.bar.bind(action, lambda e: self.body.yview_moveto(e.y / self.bar.winfo_height()))
        self.body = tk.Text(self.content, bg=BG, fg=FG, cursor="xterm",
                            bd=0, height=1, width=1, wrap="char",
                            padx=p(3), insertbackground=ACCENT, selectbackground=TINT,
                            highlightthickness=0, undo=True, maxundo=100, yscrollcommand=self.scrolled)
        self.body.tag_configure("link", foreground=ACCENT, underline=True)
        self.body.tag_configure("found", background="#865b21", foreground="#fff1be")
        self.body.tag_bind("link", "<Enter>", self.hover_link)
        self.body.tag_bind("link", "<Motion>", self.hover_link)
        self.body.tag_bind("link", "<Leave>", self.leave_link)
        self.body.tag_bind("link", "<Button-1>", self.click_link)
        self.body.bind("<Control-Return>", lambda e: self.finish())
        self.body.bind("<Control-Tab>", lambda e: self.step(1))
        self.body.bind("<<Modified>>", self.modified)
        self.body.bind("<<Selection>>", self.refresh_foreground)
        # Switching between two equally sized widgets need not send Configure.
        for event in ("<Configure>", "<Map>", "<Unmap>"):
            self.root.bind(event, self.refresh_foreground)
        self.body.bind("<<Paste>>", lambda e: None if self.editing else self.paste())
        self.empty = tk.Frame(self.content, bg=BG)
        tk.Label(self.empty, text="把常看的内容放在这里", font=self.font(17, True), bg=BG, fg=FG).pack()
        tk.Label(self.empty, text="拖动标题贴边，点右上角「…」调整显示。", font=self.font(13),
                 bg=BG, fg=SUB).pack(pady=(p(6), p(18)))
        button(self.empty, "  粘贴剪贴板文字  ", self.paste, None, True).pack()
        button(bottom, "‹", lambda: self.step(-1))
        self.index = tk.Label(bottom, font=self.font(12), bg=SHELL, fg=SUB)
        self.index.pack(side="left")
        self.index.configure(cursor="hand2")
        self.index.bind("<Button-1>", self.browse)
        button(bottom, "›", lambda: self.step(1))
        self.edit_button = button(bottom, " 编辑 ", lambda: self.finish() if self.editing else self.edit(),
                                  "right", True)
        button(bottom, "复制", self.copy, "right")
        self.status = tk.Label(bottom, fg=SUB, bg=SHELL, font=self.font(12), anchor="w")
        self.status.pack(side="left", fill="x", expand=True, padx=p(9))
        self.popup = tk.Menu(self.root, tearoff=False, font=self.font(13))
        self.popup.add_command(label="便签列表与搜索…", accelerator="Ctrl+F",
                               command=lambda: self.root.after_idle(self.browse))
        self.popup.add_command(label="分类与标签…",
                               command=lambda: self.root.after_idle(self.browse, None, True))
        self.render_markdown = tk.BooleanVar(self.root, self.display.markdown)
        self.popup.add_checkbutton(label="Markdown 渲染", variable=self.render_markdown,
                                   command=self.toggle_markdown)
        self.popup.add_separator()
        self.popup.add_command(label="重命名", command=lambda: self.edit(True))
        self.popup.add_command(label="从剪贴板新建", command=self.paste)
        self.popup.add_command(label="删除当前便签…", command=self.delete)
        self.popup.add_separator()
        self.popup.add_command(label="移到下一块显示器", command=self.next_screen)
        self.popup.add_command(label="显示设置…", accelerator="Ctrl+,",
                               command=lambda: self.root.after_idle(self.show_settings))
        self.key_menu = tk.Menu(self.popup, tearoff=False, font=self.font(13))
        self.key_choice = tk.StringVar(self.root, self.display.hotkey)
        for key in (*desktop.CaptureKey.MODIFIERS, "off"):
            self.key_menu.add_radiobutton(label="关闭" if key == "off" else key,
                                          variable=self.key_choice, value=key,
                                          command=lambda key=key: self.set_capture_key(key))
        self.key_menu.add_separator()
        self.key_menu.add_command(label="按快捷键收藏剪贴板文字", state="disabled")
        self.popup.add_cascade(label="全局快捷键", menu=self.key_menu)
        self.popup.add_separator()
        self.popup.add_command(label="立即备份", command=self.manual_backup)
        self.popup.add_command(label="打开备份文件夹", command=self.open_history)
        self.popup.add_command(label="从备份恢复…", command=self.restore_version)
        self.popup.add_separator()
        self.startup = tk.BooleanVar(self.root)
        self.popup.add_checkbutton(label="开机启动", variable=self.startup, command=self.set_startup)
        self.popup.add_command(label="退出便签岛", command=lambda: self.root.after_idle(self.close))

    def set_capture_key(self, name, startup=False):
        old = self.capture_key
        if old and old.registered and name == old.name:
            return
        candidate = None if name == "off" else desktop.CaptureKey(name)
        if candidate and not candidate.registered:
            self.key_choice.set(old.name if old else "")
            self.key_conflict = not old
            if not startup:
                self.toast(f"{name} 已被占用")
        else:
            prefs = replace(self.display, hotkey=name)
            if not startup:
                try:
                    prefs.save(self.settings_path)
                except OSError:
                    if candidate:
                        candidate.close()
                    self.key_choice.set(old.name if old else self.display.hotkey)
                    self.toast("快捷键未保存")
                    return
            if old:
                old.close()
            self.capture_key, self.display = candidate, prefs
            self.key_choice.set(name)
            self.key_conflict = False
            if not startup:
                self.toast(f"按 {name} 收藏" if candidate else "已关闭全局快捷键")
        self.key_menu.entryconfigure("end", label=(f"{name} 已被占用，请更换或重试"
                                     if self.key_conflict else "按快捷键收藏剪贴板文字"))

    def notify_capture(self, message):
        if self.suppressed:
            return
        if self.open and not self.busy:
            self.toast(message)
            return
        self.cancel("notice_job")
        if not self.notice:
            self.notice = tk.Toplevel(self.root, bg=SHELL)
            self.notice.withdraw()
            self.notice.overrideredirect(True)
            self.notice.attributes("-topmost", True, "-alpha", .96)
            self.notice_label = tk.Label(self.notice, font=self.font(13, True), bg=SHELL,
                                         fg=ACCENT, padx=self.px(16), pady=self.px(10))
            self.notice_label.pack()
            self.notice.update_idletasks()
            self.notice_hwnd = user32.GetAncestor(self.notice.winfo_id(), 2)
            style = user32.GetWindowLongW(self.notice_hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(self.notice_hwnd, GWL_EXSTYLE, style | PREVIEW_FLAGS)
        self.notice_label.configure(text=message)
        self.notice.update_idletasks()
        w, h = self.notice.winfo_reqwidth(), self.notice.winfo_reqheight()
        gap = self.px(16)
        x, y = self.display.origin(self.area, (w+2*gap, h+2*gap))
        self.notice.geometry(f"{w}x{h}+{x+gap}+{y+gap}")
        self.notice.update_idletasks()
        user32.ShowWindow(self.notice_hwnd, SW_SHOWNOACTIVATE)
        self.notice_job = self.root.after(1450, self.notice.withdraw)

    def quick_capture(self):
        if self.busy or self.drag:
            self.notify_capture("请关闭弹窗或结束拖动后再收藏")
            return
        try:
            text = self.root.clipboard_get().replace("\r\n", "\n")
        except tk.TclError:
            text = ""
        if not text.strip():
            self.notify_capture("剪贴板里没有文字")
            return
        self.remember()
        self.snapshot()
        # Preserve the active editor, selection and undo history. Commit a
        # separate document first so a failed save cannot publish a phantom row.
        keep = self.open or self.editing
        first = not self.path.exists()
        item = dict(blank(), body=text)
        notes = [item] if not keep and first and self.notes == [blank()] else [*self.notes, item]
        selected = self.i if keep else len(notes)-1
        try:
            save(self.path, notes, selected)
        except (OSError, ValueError):
            self.notify_capture("收藏失败，请检查保存目录")
            return
        self.cancel("save_job")
        self.notes, self.i = notes, selected
        self.dirty = self.error = False
        if keep:
            self.index.configure(text=f"{self.i+1} / {len(notes)}")
        else:
            self.read()
            if self.phase == "preview":
                self.draw(0)
        if first:
            self.save_version()
        self.notify_capture(f"已收藏第 {len(notes)} 条便签")

    def save_order(self, notes, current):
        # Write before switching the live list. Keep editor state and undo history.
        first = not self.path.exists()
        save(self.path, notes, current)
        self.notes, self.i = notes, current
        self.index.configure(text=f"{self.i+1} / {len(notes)}")
        self.refresh_foreground()
        if first:
            self.save_version()

    def browse(self, event=None, labels=False):
        if self.busy or self.drag or not self.open:
            return "break"
        self.settle_opening()
        self.busy = True
        self.cancel("leave_job")
        try:
            self.remember()
            self.flush()
            if self.error:
                return "break"
            if labels:
                LabelEditor(self.root, self.notes, self.i, self.px, self.font,
                            self.area, self.save_order).show()
                if self.editing:
                    self.body.focus_set()
                return "break"
            browser = NoteBrowser(self.root, self.notes, self.i, self.px, self.font, self.area,
                                  save_order=self.save_order)
            index = browser.show()
            if index is None:
                if self.editing:
                    self.body.focus_set()
                return "break"
            self.i = index
            self.read()
            self.changed()
            self.root.update_idletasks()
            if browser.query_text:
                match = re.search(re.escape(browser.query_text), self.note["body"], re.IGNORECASE)
                if match:
                    a, b = self.markdown.layout.match(*match.span())
                    start = f"1.0+{a}c"
                    self.body.tag_add("found", start, f"1.0+{b}c")
                    self.body.see(start)
                    self.refresh_foreground()
            self.hold_until = time.monotonic() + 1.5
            self.body.focus_set()
        finally:
            self.busy = False
            self.leave()
        return "break"

    def set_startup(self):
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                if self.startup.get():
                    winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, startup_command())
                else:
                    winreg.DeleteValue(key, RUN_NAME)
            self.toast("已开启开机启动" if self.startup.get() else "已关闭开机启动")
        except OSError:
            self.startup.set(autostart())
            self.toast("无法更改开机启动")

    def scrolled(self, a, b):
        a, b = float(a), float(b)
        self.bar.delete("all")
        if b - a < .999:
            h = self.bar.winfo_height()
            self.bar.create_rectangle(2, a*h, self.px(6), max(b*h, a*h+6), outline="", fill="#555d69")
        if self.translucent and self.foreground is not None and self.open:
            self.foreground.sync_view()

    def restore(self):
        if not self.editing:
            self.body.yview_moveto(self.note["offset"])

    def remember(self):
        if not self.editing and self.body.winfo_ismapped():
            value = self.body.yview()[0]
            if value != self.note["offset"]:
                self.note["offset"] = value
                self.changed()

    def toggle_markdown(self):
        prefs = replace(self.display, markdown=self.render_markdown.get())
        try:
            prefs.save(self.settings_path)
        except OSError:
            self.render_markdown.set(self.display.markdown)
            self.toast("渲染设置未保存")
            return
        self.remember()
        self.display = prefs
        if self.editing:
            self.markdown.live()
        else:
            self.read()
        self.toast("Markdown 渲染已开启" if prefs.markdown else "已切换到纯文本")

    def read(self):
        self.editing = False
        self.title.set(self.note["title"])
        self.entry.pack_forget()
        self.heading.configure(text=self.caption(15))
        self.heading.pack(side="left", fill="x", expand=True, padx=self.px(7))
        self.index.configure(text=f"{self.i+1} / {len(self.notes)}")
        self.edit_button.configure(text=" 编辑 ")
        text = self.note["body"]
        self.body.configure(state="normal", cursor="xterm")
        self.targets = self.markdown.read(text)
        self.link_starts = [tuple(map(int, key.split("."))) for key in self.targets]
        self.body.configure(state="disabled")
        if text:
            self.empty.grid_remove()
            self.body.grid(row=0, column=0, sticky="nsew")
            self.root.after_idle(self.restore)
        else:
            self.body.grid_remove()
            self.empty.grid(row=0, column=0)
        self.update_status()

    def link_at(self, event):
        idx = self.body.index(f"@{event.x},{event.y}")
        span = self.body.tag_prevrange("link", f"{idx}+1c")
        if span and self.body.compare(idx, "<", span[1]) and span[0] in self.targets:
            # Tk merges adjacent ranges of the same tag. Resolve the clicked label.
            index = bisect_right(self.link_starts, tuple(map(int, idx.split(".")))) - 1
            line, column = self.link_starts[index]
            return self.targets[f"{line}.{column}"]

    def hover_link(self, event):
        self.body.configure(cursor="hand2")
        url = self.link_at(event)
        if url and not self.error:
            host = urlsplit(url).hostname
            if self.status.cget("text") != host:
                self.cancel("toast_job")
                self.status.configure(text=host)
                self.refresh_foreground()

    def leave_link(self, event):
        self.body.configure(cursor="xterm")
        self.update_status()

    def click_link(self, event):
        url = self.link_at(event)
        if url:
            try:
                if not webbrowser.open(url):
                    self.toast("请检查默认浏览器")
            except (webbrowser.Error, OSError):
                self.toast("无法打开网页")
        return "break"

    def edit(self, heading=False):
        if not self.editing:
            self.remember()
            self.editing = True
            self.heading.pack_forget()
            self.entry.pack(side="left", fill="x", expand=True, padx=self.px(7))
            self.empty.grid_remove()
            self.body.grid(row=0, column=0, sticky="nsew")
            self.body.configure(state="normal")
            self.body.tag_remove("found", "1.0", "end")
            self.markdown.edit(self.note["body"])
            self.edit_button.configure(text=" 完成 ")
            self.update_status()
        if heading:
            self.entry.focus_force()
            self.entry.select_range(0, "end")
        else:
            self.body.focus_force()

    def modified(self, event=None):
        if self.body.edit_modified():
            self.body.edit_modified(False)
            if self.editing:
                self.markdown.schedule()
                self.changed()

    def snapshot(self):
        if self.editing:
            text = self.body.get("1.0", "end-1c")
            title = self.title.get().strip()
            if text != self.note["body"]:
                self.note.update(body=text, offset=0.0)
                self.dirty = True
            if title != self.note["title"]:
                self.note["title"] = title
                self.dirty = True

    def finish(self):
        self.flush()
        if self.editing:
            self.read()
        return "break"

    def changed(self, *args):
        if args and not self.editing:
            return
        self.dirty = True
        self.cancel("save_job")
        self.save_job = self.root.after(360, self.flush)
        self.update_status()

    def flush(self):
        self.cancel("save_job")
        self.snapshot()
        if self.dirty:
            try:
                first_save = not self.path.exists()
                save(self.path, self.notes, self.i)
                self.dirty = self.error = False
                if first_save:
                    self.save_version()
            except (OSError, ValueError):
                self.error = True
        self.update_status()

    def update_status(self):
        self.cancel("toast_job")
        msg = "仅保存在本机"
        if self.editing:
            msg = "正在保存…" if self.dirty else "本地自动保存"
        elif self.note["body"]:
            msg = f"{len(self.note['body'])} 字符"
            if self.targets:
                msg += f"  ·  {len(self.targets)} 个链接"
        if self.backup_error:
            msg = "备份失败，请检查目录"
        self.status.configure(text="保存失败，请检查磁盘" if self.error else msg)
        self.refresh_foreground()

    def toast(self, msg):
        if not self.error:
            self.cancel("toast_job")
            self.status.configure(text=msg)
            self.refresh_foreground()
            self.toast_job = self.root.after(1800, self.update_status)

    def pin(self):
        self.pinned = not self.pinned
        self.pin_button.configure(text="已固定" if self.pinned else "固定", fg=ACCENT if self.pinned else FG)
        self.refresh_foreground()
        if not self.pinned:
            self.leave()

    def step(self, direction):
        self.remember()
        self.snapshot()
        self.i = (self.i + direction) % len(self.notes)
        self.read()
        self.changed()
        return "break"

    def new(self):
        self.notes.append(blank())
        self.step(len(self.notes) - 1 - self.i)
        self.edit()
        return "break"

    def delete(self):
        self.busy = True
        self.snapshot()
        if messagebox.askyesno("删除便签", "确定删除当前便签及正文吗？", default="no", parent=self.root):
            self.flush()
            if self.error or (self.path.exists() and self.save_version(force=True) is None):
                messagebox.showerror("未删除", "保存或备份失败，已保留便签。", parent=self.root)
                self.busy = False
                self.leave()
                return
            self.notes.pop(self.i)
            if not self.notes:
                self.notes.append(blank())
            self.i = min(self.i, len(self.notes)-1)
            self.read()
            self.changed()
            self.flush()
        self.busy = False
        self.leave()

    def paste(self):
        try:
            text = self.root.clipboard_get().replace("\r\n", "\n")
        except tk.TclError:
            text = ""
        if not text.strip():
            self.toast("请先复制文字")
            return "break"
        self.remember()
        self.snapshot()
        if self.note["body"]:
            self.notes.append(blank())
            self.i = len(self.notes) - 1
        self.note.update(body=text, offset=0.0)
        self.read()
        self.changed()
        self.flush()
        return "break"

    def copy(self):
        self.snapshot()
        if self.note["body"]:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(self.note["body"])
                self.toast("已复制全文")
            except tk.TclError:
                self.toast("暂时无法复制")

    def menu(self):
        self.screens = monitors(self.root)
        self.popup.entryconfigure("移到下一块显示器", state="normal" if len(self.screens) > 1 else "disabled")
        self.startup.set(autostart())
        self.busy = True
        try:
            self.popup.tk_popup(*self.root.winfo_pointerxy())
        finally:
            self.busy = False
            self.leave()

    def close(self):
        self.remember()
        self.flush()
        if self.error and not messagebox.askyesno("保存失败", "仍有更改未写入磁盘，确认退出吗？",
                                                  default="no", parent=self.root):
            return
        self.root.destroy()


def main(home=None):
    import msvcrt
    root = tk.Tk()
    root.withdraw()
    folder, history = directories(home or Path(__file__).resolve().parents[1])
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "instance.lock").open("a+b") as lock:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                prefs = display.load(folder / "settings.json", display.limits(1200, 900))
                screens = monitors(root)
                name = prefs.monitor if prefs.monitor in screens else next(iter(screens))
                left, top, right, bottom = screens[name][1]
                location = "主屏" if name == next(iter(screens)) else f"副屏 {name.split('DISPLAY')[-1]}"
                span = bottom-top if prefs.vertical else right-left
                length = round((TAB_HEIGHT if prefs.vertical else 168) * root.winfo_fpixels("1i") / 96)
                percent = round(((span-length)*prefs.position + 50*length) / max(1, span))
                direction = "从上往下" if prefs.vertical else "从左往右"
                messagebox.showinfo("便签岛", f"便签岛已在运行。请把鼠标移到{location}工作区{display.EDGES[prefs.edge]}"
                                    f"{direction}约 {percent}% 的位置，停留 {prefs.dwell_ms / 1000:g} 秒。")
                return
            path = folder / "notes.json"
            if not check_data(path, history):
                return
            island = Island(root, path, history)
            island.set_capture_key(island.display.hotkey, startup=True)
            try:
                root.mainloop()
            finally:
                if island.capture_key:
                    island.capture_key.close()
    except (OSError, ValueError, tk.TclError) as exc:
        messagebox.showerror("便签岛", f"无法打开便签。原有数据保留在 {folder}\n{exc}")


if __name__ == "__main__":
    main()
