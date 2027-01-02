"""Display preferences and the preview dialog. Never read or write the note document."""
from dataclasses import asdict, dataclass, replace
import json
import math
import tkinter as tk
from tkinter import messagebox

import backup


EDGES = {"top": "顶部", "bottom": "底部", "left": "左侧", "right": "右侧"}


@dataclass(frozen=True)
class Display:
    position: int = 50
    width: int = 472
    height: int = 372
    dwell_ms: int = 400
    font_size: int = 15
    line_gap: int = 6
    transparency: int = 0
    leave_ms: int = 300
    edge: str = "top"
    monitor: str = ""
    blur: int = 55
    hotkey: str = "Alt+V"
    markdown: bool = True

    @property
    def vertical(self):
        return self.edge in ("left", "right")

    def origin(self, area, size):
        """Anchor the tab, preview and panel to the same fraction of available travel."""
        left, top, right, bottom = area
        width, height = size
        dx, dy = max(0, right-left-width), max(0, bottom-top-height)
        if self.vertical:
            return left + (dx if self.edge == "right" else 0), top + dy*self.position//100
        return left + dx*self.position//100, top + (dy if self.edge == "bottom" else 0)

    def docked(self, area, size, pointer, grab):
        """Choose the edge by pointer distance, then preserve the panel's along-edge position."""
        left, top, right, bottom = area
        x, y = pointer
        distances = {"top": y-top, "bottom": bottom-1-y, "left": x-left, "right": right-1-x}
        edge = min(distances, key=lambda key: (distances[key], key != self.edge))
        if edge in ("left", "right"):
            offset, travel = y - grab[1] - top, bottom - top - size[1]
        else:
            offset, travel = x - grab[0] - left, right - left - size[0]
        position = max(0, min(100, round(offset*100/travel))) if travel > 0 else self.position
        return replace(self, position=position, edge=edge)

    def save(self, path):
        backup.write_atomic(path, json.dumps(asdict(self), indent=2).encode("utf-8"))


def limits(width, height):
    w, h = min(1200, max(1, width)), min(900, max(1, height))
    return {"position": (0, 100), "width": (min(360, w), w),
            "height": (min(250, h), h), "dwell_ms": (100, 2000),
            "font_size": (11, 32), "line_gap": (0, 24),
            "transparency": (0, 85), "leave_ms": (0, 5000), "blur": (0, 100)}


def bounded(values, bounds):
    result = {}
    for name, default in asdict(Display()).items():
        value = values.get(name)
        if name == "markdown":
            result[name] = value if type(value) is bool else default
            continue
        if name == "hotkey":
            result[name] = value if value in ("Alt+V", "Ctrl+Alt+V", "off") else default
            continue
        if name == "monitor":
            result[name] = value if isinstance(value, str) and len(value) <= 32 else default
            continue
        if name == "edge":
            result[name] = value if isinstance(value, str) and value in EDGES else default
            continue
        low, high = bounds[name]
        if type(value) is not int:
            value = default
        result[name] = max(low, min(high, value))
    return Display(**result)


def load(path, bounds):
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        obj = None
    return bounded(obj if isinstance(obj, dict) else {}, bounds)


BG, CARD, FG, SUB, MINT = "#182232", "#29384e", "#f6faff", "#b7c7dc", "#95f5da"


class Control:
    """A slider with an editable value. Delay is shown in seconds but stored in ms."""
    def __init__(self, parent, key, title, unit, value, bounds, px, font, changed):
        self.key, self.changed, self.px = key, changed, px
        self.low, self.high = bounds
        self.seconds = key.endswith("_ms")
        self.step = 50 if self.seconds else 1
        self.value = value
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=px(6))
        tk.Label(row, text=title, font=font(13, True), width=11, anchor="w",
                 fg=FG, bg=BG).pack(side="left")
        field = tk.Frame(row, bg=CARD, padx=px(7), pady=px(5))
        field.pack(side="right", padx=(px(11), 0))
        self.text = tk.StringVar(parent)
        self.entry = tk.Entry(field, textvariable=self.text, font=font(13), width=5,
                              relief="flat", bd=0, bg=CARD, fg=FG, insertbackground=MINT,
                              justify="right", selectbackground="#316b5c")
        self.entry.pack(side="left")
        tk.Label(field, text=unit, font=font(11), bg=CARD, fg=SUB, width=3).pack(side="left")
        self.track = tk.Canvas(row, bg=BG, width=px(180), height=px(32), highlightthickness=0,
                               takefocus=True, cursor="hand2")
        self.track.pack(side="left", fill="x", expand=True)
        for event in ("<Configure>", "<FocusIn>", "<FocusOut>"):
            self.track.bind(event, self.paint)
        for event in ("<Button-1>", "<B1-Motion>"):
            self.track.bind(event, self.slide)
        for widget in (self.entry, self.track):
            widget.bind("<Up>", lambda e: self.adjust(1))
            widget.bind("<Down>", lambda e: self.adjust(-1))
        self.track.bind("<Right>", lambda e: self.adjust(1))
        self.track.bind("<Left>", lambda e: self.adjust(-1))
        self.entry.bind("<FocusOut>", lambda e: self.commit())
        self.entry.bind("<Return>", self.apply_entry)
        self.set(value, notify=False)

    def paint(self, event=None):
        t, p = self.track, self.px
        t.delete("all")
        a, b, y = p(9), t.winfo_width()-p(9), t.winfo_height()//2
        if b <= a:
            return
        x = a + (b-a)*(self.value-self.low)/max(1, self.high-self.low)
        t.create_line(a, y, b, y, width=p(4), fill="#38434d", capstyle="round")
        t.create_line(a, y, x, y, width=p(4), fill=MINT, capstyle="round")
        if t.focus_get() is t:
            r = p(9)
            t.create_oval(x-r, y-r, x+r, y+r, fill="#305449", outline="")
        r = p(6)
        t.create_oval(x-r, y-r, x+r, y+r, fill=MINT, outline="")

    def set(self, value, notify=True):
        self.value = min(self.high, max(self.low, value))
        self.text.set(f"{self.value / 1000:.2f}" if self.seconds else str(self.value))
        self.paint()
        if notify:
            self.changed()

    def slide(self, event):
        self.track.focus_set()
        x = event.x - self.px(9)
        fraction = x / max(1, self.track.winfo_width()-2*self.px(9))
        self.set(self.low + round(fraction*(self.high-self.low)/self.step)*self.step)

    def adjust(self, direction):
        self.set(self.value + direction*self.step)
        return "break"

    def commit(self, notify=True):
        try:
            number = float(self.text.get().strip())
            if not math.isfinite(number):
                raise ValueError
            value = round(number*20)*50 if self.seconds else round(number)
        except (ValueError, OverflowError):
            value = self.value
        self.set(value, notify and value != self.value)

    def apply_entry(self, event):
        self.commit()
        self.track.focus_set()
        return "break"


class SettingsDialog(tk.Toplevel):
    def __init__(self, parent, current, bounds, px, font, preview, path, area):
        super().__init__(parent, bg=BG)
        self.withdraw()
        self.title("便签岛 · 显示设置")
        self.resizable(False, False)
        self.transient(parent)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda e: self.cancel())
        self.original, self.bounds, self.path = current, bounds, path
        self.preview = preview
        self.saved = False
        frame = tk.Frame(self, bg=BG, padx=px(22), pady=px(18))
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text="显示设置", font=font(18, True), fg=FG, bg=BG).pack(anchor="w")
        tk.Label(frame, text="拖动滑块预览效果，也可以输入数值后按回车。",
                 font=font(12), fg=SUB, bg=BG).pack(anchor="w", pady=(px(3), px(10)))
        tabs = tk.Frame(frame, bg=CARD)
        tabs.pack(fill="x", pady=(0, px(6)))
        content = tk.Frame(frame, bg=BG)
        content.pack(fill="x")
        self.controls, self.pages, self.tabs = {}, [], []
        groups = (
            ("位置与时间", (("position", "沿边位置", "%"), ("width", "展开宽度", "px"),
                            ("height", "展开高度", "px"), ("dwell_ms", "悬停展开时间", "秒"),
                            ("leave_ms", "移开收起时间", "秒")),
             "沿边位置从左到右或从上到下，50% 居中。也可以直接拖动便签标题停靠。"),
            ("阅读外观", (("font_size", "正文字号", "px"), ("line_gap", "行间距", "px"),
                          ("transparency", "背景透明度", "%"), ("blur", "背景模糊", "%")),
             "模糊越强，背后的轮廓越柔和。开启后玻璃会透光，两项都设为 0 可完全不透明。"))
        for i, (label, fields, hint) in enumerate(groups):
            tab = tk.Button(tabs, text=label, command=lambda i=i: self.select(i),
                            cursor="hand2", font=font(13, True), relief="flat", bd=0, pady=px(5),
                            activebackground="#38434d", activeforeground=FG)
            tab.pack(side="left", fill="x", expand=True)
            self.tabs.append(tab)
            page = tk.Frame(content, bg=BG)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages.append(page)
            if i == 0:
                self.edge = tk.StringVar(self, current.edge)
                self.edge_buttons = {}
                row = tk.Frame(page, bg=BG)
                row.pack(fill="x", pady=px(6))
                tk.Label(row, text="停靠边缘", font=font(13, True), width=11,
                         anchor="w", fg=FG, bg=BG).pack(side="left")
                for key, text in EDGES.items():
                    button = tk.Radiobutton(row, text=text, variable=self.edge, value=key, indicatoron=False,
                                            command=self.changed, font=font(12), cursor="hand2",
                                            fg=FG, bg=CARD, selectcolor="#316b5c", activebackground="#38434d",
                                            activeforeground=FG, bd=0, highlightthickness=0, pady=px(5))
                    button.pack(side="left", fill="x", expand=True, padx=px(1))
                    self.edge_buttons[key] = button
            for name, title, unit in fields:
                self.controls[name] = Control(page, name, title, unit, getattr(current, name),
                                              bounds[name], px, font, self.changed)
            tip = tk.Label(page, text=hint, font=font(11), fg=SUB, bg=BG, justify="left",
                           wraplength=px(375))
            tip.pack(anchor="w", pady=(px(3), px(15)))
            if i == 1:
                self.reading_tip, self.reading_hint = tip, hint
        # Changing pages should not move the action buttons.
        self.update_idletasks()
        content.grid_rowconfigure(0, minsize=content.winfo_reqheight())
        self.select(0)
        tk.Frame(frame, height=1, bg="#313940").pack(fill="x")
        buttons = tk.Frame(frame, bg=BG)
        buttons.pack(fill="x", pady=(px(15), 0))
        for title, action, side, bg, fg in (
                ("恢复默认", self.defaults, "left", BG, SUB),
                ("保存", self.accept, "right", MINT, "#0d3329"),
                ("取消", self.cancel, "right", CARD, FG)):
            tk.Button(buttons, text=title, command=action, cursor="hand2", bd=0, relief="flat",
                      bg=bg, fg=fg, font=font(13, title == "保存"), padx=px(14), pady=px(6),
                      activebackground="#38434d", activeforeground=FG).pack(
                          side=side, padx=(px(8) if side == "right" else 0, 0))
        self.update_idletasks()
        width, height = self.winfo_reqwidth(), self.winfo_reqheight()
        x0, y0, x1, y1 = area
        left = parent.winfo_rootx()
        right = left + parent.winfo_width()
        x = right + px(16) if right + width + px(28) <= x1 else left - width - px(16)
        y = parent.winfo_rooty() + px(48)
        if x < x0:
            x = (x0+x1-width)//2
            y = (parent.winfo_rooty()-height-px(16) if current.edge == "bottom"
                 else parent.winfo_rooty()+parent.winfo_height()+px(48))
        x = max(x0+px(6), min(x, x1-width-px(12)))
        y = max(y0+px(36), min(y, y1-height-px(14)))
        self.geometry(f"+{x}+{y}")

    def select(self, index):
        for i, tab in enumerate(self.tabs):
            tab.configure(bg=MINT if i == index else CARD, fg="#0d3329" if i == index else SUB)
            if i == index:
                self.pages[i].grid()
            else:
                self.pages[i].grid_remove()
        if self.winfo_ismapped():
            self.tabs[index].focus_set()

    def show(self):
        self.deiconify()
        self.lift()
        self.grab_set()
        self.controls["position"].track.focus_force()
        self.wait_window()

    def current(self):
        return Display(edge=self.edge.get(), monitor=self.original.monitor, hotkey=self.original.hotkey,
                       markdown=self.original.markdown,
                       **{key: control.value for key, control in self.controls.items()})

    def changed(self):
        self.preview(self.current())

    def blur_status(self, available):
        self.reading_tip.configure(text=self.reading_hint if available else
                                   "当前系统未提供模糊效果。已保留设置，暂时只显示透明底色。")

    def defaults(self):
        defaults = bounded({}, self.bounds)
        self.edge.set(defaults.edge)
        for name, control in self.controls.items():
            control.set(getattr(defaults, name), notify=False)
        self.changed()

    def accept(self):
        for control in self.controls.values():
            control.commit(notify=False)
        self.changed()
        try:
            self.current().save(self.path)
        except OSError:
            messagebox.showerror("设置未保存", "请检查数据目录是否可写，或取消本次更改。", parent=self)
            return
        self.saved = True
        self.destroy()

    def cancel(self):
        self.preview(self.original)
        self.destroy()
