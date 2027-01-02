"""Markdown preview and source styling for Tk. No browser, HTML or remote assets."""
from bisect import bisect_right
from collections import defaultdict
import re
from tkinter import TkVersion
from tkinter.font import Font

from md_inline import parse_inline


_REMOVE_MARKERS = str.maketrans("", "", "*_~=[]<>|:\\`")
HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+|$)")
FENCE = re.compile(r" {0,3}(\x60{3,}|~{3,})(.*)")
ITEM = re.compile(r"([ \t]*)([-*+]|\d{1,9}[.)])[ \t]+(?:\[([ xX])\][ \t]+)?")
RULE = re.compile(r" {0,3}(?:-(?:[ \t]*-){2,}|\*(?:[ \t]*\*){2,}|_(?:[ \t]*_){2,})[ \t]*")
QUOTE = re.compile(r" {0,3}(?:>[ \t]?)+")
DIVIDER = re.compile(r":?-{3,}:?")
PIPE = re.compile(r"(?<!\\)\|")


def cells(line):
    """Source offsets of trimmed pipe table cells, ignoring escaped pipes."""
    pipes = [m.start() for m in PIPE.finditer(line)]
    if not pipes:
        return []
    bounds = [-1, *pipes, len(line)]
    parts = []
    for start, end in zip(bounds, bounds[1:]):
        cell = line[start+1:end]
        if (start == -1 or end == len(line)) and not cell.strip():
            continue
        a = end-len(cell.lstrip())
        b = max(a, start+1+len(cell.rstrip()))
        parts.append((a, b))
    return parts


class Layout:
    """All edits here affect a temporary view. The saved string is never replaced."""
    def __init__(self, source, links, enabled=True):
        self.runs = []
        self.changes = []
        self.tables = {}
        if enabled and len(source) <= 524288:
            self._blocks(source, links)
        elif not enabled:
            self.runs = [("link", a, b, url) for a, b, url in links(source)]
        self.starts, self.ends, self.shifts = [], [], []
        pieces = []
        pos = shift = 0
        for a, b, replacement in sorted(self.changes):
            if a < pos:
                continue
            pieces.extend((source[pos:a], replacement))
            shift += len(replacement) - (b-a)
            self.starts.append(a)
            self.ends.append(b)
            self.shifts.append(shift)
            pos = b
        pieces.append(source[pos:])
        self.text = "".join(pieces)

    def offset(self, pos):
        i = bisect_right(self.starts, pos)-1
        if i < 0:
            return pos
        if pos < self.ends[i]:
            return self.starts[i] + (self.shifts[i-1] if i else 0)
        return pos + self.shifts[i]

    def match(self, start, end):
        a, b = self.offset(start), self.offset(end)
        if a == b:
            # The query may only match a hidden link destination.
            for style, lo, hi, _ in self.runs:
                if style == "link" and self.offset(hi) == a:
                    return self.offset(lo), a
            a = min(a, max(0, len(self.text)-1))
            b = min(len(self.text), a+1)
        return a, b

    def _replace(self, a, b, value=""):
        if a < b:
            self.changes.append((a, b, value))

    def _inline(self, line, base, links):
        for style, a, b, value in parse_inline(line, links):
            if style == "hide":
                self._replace(base+a, base+b)
            else:
                self.runs.append((style, base+a, base+b, value))

    def _blocks(self, source, links):
        lines = source.split("\n")
        base = skip = table = 0
        fence = None
        for number, line in enumerate(lines):
            start = base
            end = start+len(line)
            base = min(len(source), end+1)
            if number < skip:
                continue
            # Bound Tk tag/layout work on generated documents. The tail stays literal.
            if len(self.runs) + len(self.changes) > 16000 or table > 96:
                break
            if len(line) > 8192 and len(line.translate(_REMOVE_MARKERS)) < len(line)-1024:
                continue
            if fence:
                stripped = line.strip()
                if stripped.startswith(fence) and not stripped.strip(fence[0]):
                    self._replace(start, base)
                    fence = None
                else:
                    self.runs.append(("block", start, base, None))
                continue
            if not line:
                continue
            opener = FENCE.match(line)
            if opener and (opener[1][0] == "~" or chr(96) not in opener[2]):
                fence = opener[1]
                self._replace(start, base)
                continue
            if RULE.fullmatch(line):
                self._replace(start, end, "━" * 10)
                self.runs.append(("rule", start, end, None))
                continue
            if "|" in line and number+1 < len(lines) and "|" in lines[number+1]:
                sep = lines[number+1]
                columns = cells(sep)
                if (2 <= len(columns) <= 12 and all(DIVIDER.fullmatch(sep[a:b]) for a, b in columns)
                        and len(cells(line)) == len(columns)):
                    table += 1
                    style = f"table{table}"
                    rows = self.tables[style] = []
                    pos = start
                    for j in range(number, len(lines)):
                        row = lines[j]
                        if j-number > 200 or len(row) > 8192:
                            break
                        parts = cells(row)
                        if len(parts) != len(columns):
                            break
                        last = pos+len(row)
                        skip = j+1
                        if j == number+1:
                            self._replace(pos, min(last+1, len(source)))
                        else:
                            rows.append([(pos+a, pos+b) for a, b in parts])
                            row_end = min(last+1, len(source))
                            self.runs.append((style, pos, row_end, None))
                            if j == number:
                                self.runs.append(("header", pos, row_end, None))
                            cursor = 0
                            for k, (a, b) in enumerate(parts):
                                self._replace(pos+cursor, pos+a, "\t" if k else "")
                                self._inline(row[a:b], pos+a, links)
                                cursor = b
                            self._replace(pos+cursor, last)
                        pos = last+1
                    continue
            pos = 0
            quote = QUOTE.match(line)
            if quote:
                pos = quote.end()
                self._replace(start, start+pos, "▏")
                self.runs.append(("quote", start, end, None))
            rest = line[pos:]
            heading = HEADING.match(rest)
            item = ITEM.match(rest)
            if heading:
                prefix = start+pos
                pos += heading.end()
                self._replace(prefix, start+pos)
                self.runs.append(("h"+str(len(heading[1])), start+pos, end, None))
            elif item:
                indent = start+pos+len(item[1])
                pos += item.end()
                self.runs.append(("list", start, end, None))
                if item[3]:
                    done = item[3] != " "
                    self._replace(indent, start+pos, "☑ " if done else "☐ ")
                    self.runs.append(("task", indent, start+pos, None))
                    if done:
                        self.runs.append(("done", start+pos, end, None))
                else:
                    if len(item[2]) == 1:
                        self._replace(indent, start+pos, "•  ")
                    self.runs.append(("marker", indent, start+pos, None))
            self._inline(line[pos:], start+pos, links)



class Markdown:
    """Style the existing Text widget and its transparent peer, retaining native undo."""
    LIVE_LIMIT = 48000

    def __init__(self, island, links):
        self.app, self.body, self.links = island, island.body, links
        self.job = self.layout = None
        self.used = set()
        self.table_tags = set()
        self.active = None
        for event in ("<KeyRelease>", "<ButtonRelease-1>", "<FocusIn>"):
            self.body.bind(event, self.reveal_line, add="+")

    def configure(self):
        b, p, size = self.body, self.app.px, self.app.display.font_size
        font = self.app.font
        mono = ("Consolas", -p(size+1))
        b.tag_configure("md_quote", lmargin1=p(6), lmargin2=p(18), foreground="#b3d4ea",
                        background="#273f53")
        b.tag_configure("md_list", lmargin1=p(4), lmargin2=p(24))
        b.tag_configure("md_marker", foreground="#90ead4")
        b.tag_configure("md_task", foreground="#95f5da", font=("Segoe UI Symbol", -p(size+2)))
        b.tag_configure("md_done", foreground="#9cacc0", overstrike=True)
        b.tag_configure("md_rule", justify="center", foreground="#607b91", font=font(12))
        b.tag_configure("md_header", foreground="#9af4db", background="#244547", font=font(size, True))
        b.tag_configure("md_block", font=mono, background="#121d2d", foreground="#cee4f7",
                        lmargin1=p(10), lmargin2=p(10), spacing1=p(3), spacing3=p(3))
        b.tag_configure("md_bold", font=font(size, True), foreground="#ffffff")
        b.tag_configure("md_italic", font=font(size)+("italic",))
        b.tag_configure("md_both", font=font(size, True)+("italic",))
        b.tag_configure("md_strike", overstrike=True)
        b.tag_configure("md_mark", background="#725927", foreground="#fff2aa")
        b.tag_configure("md_code", font=mono, background="#36445b", foreground="#ffd9aa")
        gap = p(self.app.display.line_gap)
        for level, ratio in enumerate((1.55, 1.35, 1.2, 1.1, 1, 1), 1):
            b.tag_configure(f"md_h{level}", font=font(round(size*ratio), True),
                            foreground="#a5f6e2" if level < 3 else "#e1ebff",
                            spacing1=p(7)+gap//2, spacing3=p(4)+gap//2)
        b.tag_configure("md_source_link", foreground="#95e3df", underline=True)
        b.tag_configure("md_delim", elide=True, foreground="#91afc1")
        b.tag_configure("md_focus", elide=False)
        for name in ("link", "found", "sel"):
            b.tag_raise(name)
        if self.layout and not self.app.editing:
            self._columns()

    def _columns(self):
        doc = self.layout
        if not doc.tables:
            return
        p = self.app.px
        font = Font(root=self.body, font=self.app.font(self.app.display.font_size, True))
        for name, rows in doc.tables.items():
            widths = [p(70)] * len(rows[0])
            for row in rows[:200]:
                for i, (a, b) in enumerate(row):
                    cell = doc.text[doc.offset(a):doc.offset(b)][:80]
                    widths[i] = max(widths[i], font.measure(cell)+p(24))
            tag = "md_"+name
            stops, total = [], 0
            for width in widths[:-1]:
                total += width
                stops.append(total)
            self.body.tag_configure(tag, tabs=tuple(stops), tabstyle="wordprocessor",
                                    lmargin1=p(5), lmargin2=p(5), background="#213145")
            self.body.tag_lower(tag)
            self.table_tags.add(tag)

    def cancel(self):
        if self.job is not None:
            self.app.root.after_cancel(self.job)
            self.job = None

    def clear(self):
        self.cancel()
        for name in self.used:
            self.body.tag_remove(name, "1.0", "end")
        self.used.clear()
        if self.table_tags:
            self.body.tag_delete(*self.table_tags)
            self.table_tags.clear()
        self.body.tag_remove("md_focus", "1.0", "end")
        self.active = None

    def _apply(self, doc, source=None):
        editing = source is not None
        text = source if editing else doc.text
        b = self.body
        tags = defaultdict(list)
        # Use line-local Tk indices, avoiding repeated walks of the full document.
        starts = [0] + [m.end() for m in re.finditer("\n", text)]

        def at(pos):
            line = bisect_right(starts, pos)-1
            if TkVersion >= 9:
                return f"{line+1}.{pos-starts[line]}"
            return f"{line+1}.0+{pos-starts[line]}c"

        targets = {}
        for style, a, z, value in doc.runs:
            if editing:
                if style.startswith("table"):
                    continue
                if style == "link":
                    style = "source_link"
            else:
                a, z = doc.offset(a), doc.offset(z)
            if z <= a:
                continue
            tag = "link" if style == "link" else "md_"+style
            if tag == "link":
                targets[b.index(at(a))] = value
            tags[tag].extend((at(a), at(z)))
        if editing:
            for a, z, replacement in doc.changes:
                # Retain block boundaries, list markers and pipe syntax while typing.
                if not replacement and "\n" not in source[a:z] and "|" not in source[a:z]:
                    tags["md_delim"].extend((at(a), at(z)))
        for tag, indices in tags.items():
            self.used.add(tag)
            for n in range(0, len(indices), 400):
                b.tag_add(tag, *indices[n:n+400])
        if "md_bold" in tags and "md_italic" in tags:
            bold, italic = b.tag_ranges("md_bold"), b.tag_ranges("md_italic")
            i = j = 0
            while i < len(bold) and j < len(italic):
                a = bold[i] if b.compare(bold[i], ">", italic[j]) else italic[j]
                bold_first = b.compare(bold[i+1], "<", italic[j+1])
                z = bold[i+1] if bold_first else italic[j+1]
                if b.compare(a, "<", z):
                    b.tag_add("md_both", a, z)
                    self.used.add("md_both")
                if bold_first:
                    i += 2
                else:
                    j += 2
        if editing:
            self.reveal_line()
        return targets

    def reveal_line(self, event=None):
        if not self.app.editing or "md_delim" not in self.used:
            return
        line = self.body.index("insert").split(".")[0]
        if self.active == line:
            return
        self.active = line
        self.body.tag_remove("md_focus", "1.0", "end")
        self.body.tag_add("md_focus", f"{line}.0", f"{line}.end")
        self.app.refresh_foreground()

    def read(self, source):
        self.clear()
        doc = self.layout = Layout(source, self.links, self.app.display.markdown)
        b = self.body
        b.delete("1.0", "end")
        b.insert("1.0", doc.text)
        b.edit_reset()
        b.edit_modified(False)
        self._columns()
        return self._apply(doc)

    def edit(self, source):
        self.clear()
        b = self.body
        if self.layout.text != source:
            b.delete("1.0", "end")
            b.insert("1.0", source)
            b.edit_reset()
            b.edit_modified(False)
            b.yview_moveto(self.app.note["offset"])
        b.mark_set("insert", "end-1c")
        self.live()

    def schedule(self):
        self.cancel()
        if self.app.display.markdown:
            self.job = self.app.root.after(110, self.live)

    def live(self):
        self.clear()
        if self.app.editing and self.app.display.markdown:
            source = self.body.get("1.0", "end-1c")
            if len(source) <= self.LIVE_LIMIT:
                self._apply(Layout(source, self.links), source)
        self.app.refresh_foreground()
