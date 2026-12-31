"""Search, pin and reorder notes. Only the visible rows are drawn."""
import re
import time
import tkinter as tk
from tkinter.font import Font


BG, FIELD, FG, SUB, MINT = "#182232", "#233349", "#f6faff", "#b7c7dc", "#95f5da"
ACTIVE, HOVER, LINE = "#244844", "#26374e", "#35475f"


def reorder(notes, current, source, target=None):
    """Plan a move without mutating the live list. A missing target toggles pinning."""
    pinned = notes[source].get("pinned") is True
    boundary = sum(n.get("pinned") is True for n in notes)
    result = notes.copy()
    item = result.pop(source)
    if target is None:
        item = dict(item, pinned=not pinned)
        target = boundary - 1 if pinned else 0
    else:
        low, high = (0, boundary-1) if pinned else (boundary, len(notes)-1)
        if not low <= target <= high:
            return notes, current, source
    result.insert(target, item)
    if current == source:
        current = target
    elif source < current <= target:
        current -= 1
    elif target <= current < source:
        current += 1
    return result, current, target


def search_notes(notes, query):
    """Yield (original index, title position, body position), or None to yield control."""
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    block = 65536
    for index, note in enumerate(notes):
        hits = []
        for key in ("title", "body"):
            text = note[key]
            pos = -1
            # Extend each block just enough to catch a match crossing the boundary.
            for start in range(0, len(text) - len(query) + 1, block):
                match = pattern.search(text, start, start + block + len(query) - 1)
                if match:
                    pos = match.start()
                    break
                yield None
            hits.append(pos)
        yield (index, *hits) if max(hits) >= 0 else None


def snippet(text, hit, fallback):
    """Take a bounded slice before flattening whitespace, even for very long notes."""
    start = max(0, hit - 6)
    part = " ".join(text[start:start+128].split())
    if not part:
        return fallback
    return ("…" if start else "") + part + ("…" if start + 128 < len(text) else "")


def clipped(text, font, width):
    if font.measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low + 1 < high:
        mid = (low + high) // 2
        if font.measure(text[:mid] + "…") <= width:
            low = mid
        else:
            high = mid
    return text[:low] + "…"


class NoteBrowser(tk.Toplevel):
    def __init__(self, parent, notes, current, px, font, area, save_order=None):
        super().__init__(parent, bg=BG)
        self.withdraw()
        self.title("便签岛 · 查找便签")
        self.resizable(False, False)
        self.transient(parent)
        self.attributes("-topmost", True)
        self.notes, self.current, self.px = notes, current, px
        self.save_order = save_order
        self.boundary = sum(n.get("pinned") is True for n in notes)
        self.drag_row = self.scroll_job = self.pin_hover = None
        self.focus_hit = None
        self.result = self.job = self.hover = None
        self.drag_offset = None
        self.query_text = ""
        self.query = tk.StringVar(self)
        self.row_height = px(64)
        self.heading = Font(root=self, font=font(15, True))
        self.detail = Font(root=self, font=font(13))
        self.small = Font(root=self, font=font(11))
        x0, y0, x1, y1 = area
        width = min(px(510), x1 - x0 - px(28))
        self.rows = max(1, min(7, (y1-y0-px(208)) // self.row_height))
        height = self.rows * self.row_height + px(152)
        x = max(x0+px(10), min(parent.winfo_rootx() + (parent.winfo_width()-width)//2,
                               x1-width-px(18)))
        y = max(y0+px(12), min(parent.winfo_rooty() + (parent.winfo_height()-height)//2,
                               y1-height-px(44)))
        # Explicit '+' also for negative absolute coordinates on secondary monitors.
        self.geometry(f"{width}x{height}+{x}+{y}")

        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=px(20), pady=(px(14), px(10)))
        tk.Label(header, text="查找便签", bg=BG, fg=FG, font=font(18, True),
                 pady=0).pack(side="left")
        self.count = tk.Label(header, bg=BG, fg=MINT, font=font(12))
        self.count.pack(side="right")
        field = tk.Frame(self, bg=FIELD, highlightbackground="#48736f",
                         highlightthickness=1, padx=px(10), pady=px(8))
        field.pack(fill="x", padx=px(20))
        glass = tk.Canvas(field, bg=FIELD, highlightthickness=0, width=px(22), height=px(20))
        glass.pack(side="left", padx=(0, px(6)))
        glass.create_oval(px(2), px(2), px(13), px(13), outline=MINT, width=px(2))
        glass.create_line(px(12), px(12), px(17), px(17), fill=MINT, width=px(2))
        self.clear = tk.Button(field, text="清空", takefocus=False, cursor="hand2",
                               bd=0, relief="flat", font=font(12), bg=FIELD, fg=MINT,
                               activebackground=ACTIVE, activeforeground=FG,
                               command=self._clear, pady=0)
        self.entry = tk.Entry(field, textvariable=self.query, font=font(15), bd=0,
                              highlightthickness=0, relief="flat", bg=FIELD, fg=FG,
                              insertbackground=MINT, selectbackground="#316b5c", width=1)
        self.entry.pack(side="left", fill="x", expand=True)
        self.hint = tk.Label(self.entry, text="搜索标题或正文", bg=FIELD, fg="#9cafc6",
                             font=font(14), cursor="xterm", bd=0, padx=0, pady=0)
        for widget in (glass, self.hint):
            widget.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.listing = tk.Canvas(self, height=self.rows*self.row_height,
                                 bg=BG, highlightthickness=0, bd=0)
        self.listing.pack(fill="x", padx=px(12), pady=(px(10), 0))
        self.footer = tk.Label(self, bg=BG, fg=SUB, font=font(12), pady=0)
        self.footer.pack(expand=True)
        self.listing.bind("<Configure>", self._paint)
        self.listing.bind("<Motion>", self._motion)
        self.listing.bind("<Leave>", self._motion)
        self.listing.bind("<Button-1>", self._click)
        self.listing.bind("<B1-Motion>", self._drag)
        self.listing.bind("<ButtonRelease-1>", self._release)
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Escape>", self._escape)
        self.bind("<Return>", self._accept)
        self.bind("<KP_Enter>", self._accept)
        self.entry.bind("<Control-p>", self._pin)
        for key, step in (("Up", -1), ("Down", 1)):
            self.entry.bind(f"<Control-{key}>", lambda e, step=step: self._nudge(step))
        for key, step in (("Up", -1), ("Down", 1), ("Prior", -self.rows), ("Next", self.rows)):
            self.entry.bind(f"<{key}>", lambda e, step=step: self._move(step))
        self.query.trace_add("write", self._filter)
        self._filter()

    def show(self):
        self.deiconify()
        self.lift()
        self.grab_set()
        self.entry.focus_force()
        self.wait_window()
        return self.result

    def destroy(self):
        self._stop_drag()
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        super().destroy()

    def _clear(self):
        self.query.set("")
        self.entry.focus_set()

    def _filter(self, *_):
        self._stop_drag()
        self.focus_hit = self.pin_hover = None
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        raw = self.query.get()
        if raw:
            self.hint.place_forget()
            self.clear.pack(side="right", before=self.entry)
        else:
            self.clear.pack_forget()
            self.hint.place(x=self.px(4), rely=.5, anchor="w")
        self.query_text = raw.strip()
        self._help()
        self.hover = self.drag_offset = None
        self.listing.configure(cursor="")
        if not self.query_text:
            self.matches = range(len(self.notes))
            self.selected = 0 if self.boundary else self.current
            self.first = max(0, min(self.selected-self.rows//2, len(self.notes)-self.rows))
            self._paint()
        else:
            self.matches = []
            self.selected = self.first = 0
            self._scan(search_notes(self.notes, self.query_text))

    def _scan(self, stream):
        deadline = time.monotonic() + .008
        self.job = None
        for hit in stream:
            if hit is not None:
                self.matches.append(hit)
                if hit[0] == self.focus_hit:
                    self.selected = len(self.matches)-1
                    self.first = max(0, self.selected-self.rows+1)
                    self.focus_hit = None
            if time.monotonic() >= deadline:
                self.job = self.after(5, self._scan, stream)
                break
        self._paint()

    def _move(self, step):
        if self.drag_row is not None:
            return "break"
        self.focus_hit = None
        self.hover = None
        self.selected = max(0, min(len(self.matches)-1, self.selected+step))
        self.first = max(self.selected-self.rows+1, min(self.first, self.selected))
        self._paint()
        return "break"

    def _wheel(self, event):
        if self.drag_row is not None:
            return "break"
        self.focus_hit = None
        step = -1 if event.delta > 0 else 1
        distance = min(self.rows, max(1, abs(event.delta)//120)*3)
        self._scroll(self.first + step*distance)
        return "break"

    def _scroll(self, first):
        end = max(0, len(self.matches)-self.rows)
        self.first = max(0, min(end, first))
        self.selected = min(self.first+self.rows-1, max(self.first, self.selected))
        self.hover = None
        self._paint()

    def _thumb(self):
        height = self.rows*self.row_height
        size = max(self.px(18), height*self.rows//len(self.matches))
        travel = height-size
        return travel*self.first//(len(self.matches)-self.rows), size, travel

    def _help(self):
        text = ("搜索中可置顶，清空搜索后可拖动排序" if self.query_text else
                "拖动左侧手柄排序    Ctrl+P  置顶    回车  打开    Esc  关闭")
        self.footer.configure(text=text, fg=SUB)

    def _commit(self, source, target=None):
        notes, current, dest = reorder(self.notes, self.current, source, target)
        if target is not None and dest == source:
            self._paint()
            return
        try:
            if self.save_order:
                self.save_order(notes, current)
        except (OSError, ValueError):
            self.footer.configure(text="排序未保存，已保留原顺序。请检查保存目录", fg="#ffb598")
            self._paint()
            return
        self.notes, self.current = notes, current
        self.boundary = sum(n.get("pinned") is True for n in notes)
        self.hover = self.pin_hover = None
        self._help()
        if self.query_text:
            # An ongoing scan holds the old indices, even when titles are identical.
            if self.job is not None:
                self.after_cancel(self.job)
                self.job = None
            self.focus_hit = dest
            self.matches = []
            self.first = self.selected = 0
            self._scan(search_notes(self.notes, self.query_text))
        else:
            self.selected = dest
            self._move(0)

    def _pin(self, event=None):
        if self.matches and self.drag_row is None:
            source = self.matches[self.selected][0] if self.query_text else self.selected
            self._commit(source)
        return "break"

    def _nudge(self, step):
        if not self.query_text and self.drag_row is None:
            self._commit(self.selected, self.selected+step)
        return "break"

    def _escape(self, event):
        if self.drag_row is None:
            self.destroy()
        else:
            self._stop_drag()
            self._move(0)
        return "break"

    def _stop_drag(self):
        if self.scroll_job is not None:
            self.after_cancel(self.scroll_job)
            self.scroll_job = None
        if self.drag_row is not None:
            self.drag_row = None
            self.listing.configure(cursor="")
            self._help()

    def _track(self, x, y):
        h = self.row_height
        height = self.rows*h
        self.drop = None
        if 0 <= x < self.listing.winfo_width() and 0 <= y < height:
            lo, hi = self.drag_limits
            row = self.first+y//h
            if lo <= row <= hi:
                self.drop = row
            step = -1 if y < self.px(22) else 1 if y >= height-self.px(22) else 0
            if self.drop is not None and step and (self.first > lo if step < 0 else self.first+self.rows <= hi):
                def scroll():
                    self.scroll_job = None
                    self.first += step
                    self._track(x, y)
                self.scroll_job = self.after(110, scroll)
        self._paint()

    def _drag(self, event):
        if self.drag_row is not None:
            if self.scroll_job is not None:
                self.after_cancel(self.scroll_job)
                self.scroll_job = None
            self._track(event.x, event.y)
        elif self.drag_offset is not None:
            travel = self._thumb()[2]
            self._scroll(round((event.y-self.drag_offset)*(len(self.matches)-self.rows)/travel))

    def _release(self, event):
        self.drag_offset = None
        if self.drag_row is not None:
            source = self.drag_row
            self._drag(event)
            self._stop_drag()
            if self.drop is not None:
                self._commit(source, self.drop)
            else:
                self._move(0)
        self._motion(event)

    def _row(self, event):
        if len(self.matches) > self.rows and event.x >= self.listing.winfo_width()-self.px(8):
            return None
        if 0 <= event.y < self.rows*self.row_height:
            index = self.first + event.y//self.row_height
            if index < len(self.matches):
                return index
        return None

    def _motion(self, event):
        if self.drag_row is not None:
            return
        index = None if event.type == tk.EventType.Leave else self._row(event)
        pin = index if event.x >= self.listing.winfo_width()-self.px(82) else None
        handle = index is not None and event.x < self.px(40)
        cursor = ("fleur" if not self.query_text else "arrow") if handle else (
            "hand2" if index is not None else "")
        if self.listing.cget("cursor") != cursor:
            self.listing.configure(cursor=cursor)
        if index != self.hover or pin != self.pin_hover:
            self.hover = index
            self.pin_hover = pin
            self._paint()

    def _click(self, event):
        if len(self.matches) > self.rows and event.x >= self.listing.winfo_width()-self.px(8):
            top, size, _ = self._thumb()
            self.drag_offset = event.y-top if top <= event.y < top+size else size//2
            self._drag(event)
            return
        index = self._row(event)
        if index is not None:
            self.selected = index
            if event.x >= self.listing.winfo_width()-self.px(82):
                self._pin()
            elif event.x < self.px(40):
                if not self.query_text:
                    self.drag_row = self.drop = index
                    self.drag_limits = ((0, self.boundary-1) if index < self.boundary else
                                        (self.boundary, len(self.notes)-1))
                    self.listing.configure(cursor="fleur")
                    self.footer.configure(text="在同组内拖动排序    靠近上下边缘滚动    Esc  取消", fg=MINT)
                self._paint()
            else:
                self._accept()

    def _accept(self, event=None):
        if self.matches and self.drag_row is None:
            self.result = self.matches[self.selected][0] if self.query_text else self.selected
            self.destroy()
        return "break"

    def _paint(self, event=None):
        c, p, count = self.listing, self.px, len(self.matches)
        c.delete("all")
        width, height = c.winfo_width(), self.rows*self.row_height
        total = f"共 {count} 条便签" + (f"  ·  已置顶 {self.boundary} 条" if self.boundary else "")
        self.count.configure(text=(f"找到 {count} 条" if self.query_text else total)
                             + ("  ·  搜索中" if self.job is not None else ""))
        if width <= 1:
            return
        if not count:
            message = "正在搜索…" if self.job is not None else (
                "未找到相关便签，试试其他关键词" if self.query_text else "暂无便签")
            c.create_text(width//2, height//2, text=message, fill=SUB, font=self.detail)
            return
        if count > self.rows:
            y, thumb, _ = self._thumb()
            c.create_line(width-p(3), 0, width-p(3), height, fill=LINE, width=p(2))
            c.create_line(width-p(3), y+p(2), width-p(3), y+thumb-p(2), fill="#6f869f",
                          width=p(4), capstyle="round")
        for row in range(self.first, min(count, self.first+self.rows)):
            idx, title, body = self.matches[row] if self.query_text else (row, -1, -1)
            note = self.notes[idx]
            y = (row-self.first)*self.row_height
            active = row == self.selected
            if active or row == self.hover:
                right, top, bottom, r = width-p(8), y+p(2), y+self.row_height-p(2), p(12)
                c.create_polygon(r, top, right-r, top, right, top, right, top+r,
                                 right, bottom-r, right, bottom, right-r, bottom, r, bottom,
                                 0, bottom, 0, bottom-r, 0, top+r, 0, top,
                                 smooth=True, fill=ACTIVE if active else HOVER)
            if active:
                c.create_line(p(2), y+p(16), p(2), y+p(48), width=p(3),
                              fill=MINT, capstyle="round")
            if self.query_text:
                c.create_text(p(23), y+p(32), text=f"{idx+1:02}", font=self.small, fill=SUB)
            else:
                for x in (18, 24):
                    c.create_line(p(x), y+p(24), p(x), y+p(41), width=p(3),
                                  dash=(p(3), p(4)), fill=MINT if active else "#8296b0")
            pinned = idx < self.boundary
            over_pin = row == self.pin_hover and self.drag_row is None
            action = ("取消置顶" if over_pin else "已置顶") if pinned else "置顶"
            c.create_text(width-p(45), y+p(32), text=action, font=self.detail,
                          fill=FG if over_pin else MINT if pinned else SUB)
            if pinned:
                c.create_line(width-p(56), y+p(47), width-p(34), y+p(47),
                              width=p(2), fill=MINT, capstyle="round")
            if self.boundary and idx == self.boundary and row > self.first:
                c.create_line(p(15), y, width-p(20), y, fill="#496474")
            current = idx == self.current
            if current:
                c.create_text(width-p(87), y+p(20), anchor="e", text="当前",
                              fill=MINT, font=self.small)
            for value, pos, empty, font, right, dy, color in (
                    (note["title"], title, "无标题", self.heading, 123 if current else 87, 20, FG),
                    (note["body"], body, "暂无正文", self.detail, 87, 43, SUB)):
                line = clipped(snippet(value, pos, empty), font, width-p(44+right))
                c.create_text(p(44), y+p(dy), anchor="w", text=line, font=font,
                              fill=MINT if pos >= 0 else color)
        if self.drag_row is not None and self.drop is not None and self.drop != self.drag_row:
            slot = self.drop + (self.drop > self.drag_row)
            y = max(p(2), min(height-p(2), (slot-self.first)*self.row_height))
            c.create_line(p(12), y, width-p(14), y, fill=MINT, width=p(3), capstyle="round")
