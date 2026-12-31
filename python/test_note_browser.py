"""Only synthetic notes and offscreen, fully transparent Tk windows."""
from copy import deepcopy
from pathlib import Path
import sys
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from note_browser import LabelEditor, NoteBrowser, reorder, search_notes, snippet
from backup import classified


def note(title="", body=""):
    return {"title": title, "body": body, "offset": .625}


class SearchTests(unittest.TestCase):
    def test_labels_exact_filters_and_keyword(self):
        notes = [classified(note("one", "body"), "  Work ", "Paper， paper、待办；2026;，"),
                 classified(note("two", "body"), "Homework", "paperwork"),
                 note("three", "body"), classified(note("four"), "", "Paper")]
        def found(*args):
            return [m[0] for m in search_notes(notes, *args) if m is not None]
        self.assertEqual(notes[0]["tags"], ["Paper", "待办", "2026"])
        self.assertEqual(found("body", "work", "PAPER"), [0])
        self.assertEqual(found("work"), [0, 1])
        self.assertEqual(found("待办"), [0])
        self.assertEqual(found("", "", None), [2, 3])
        self.assertEqual(found("", None, ""), [2])
        self.assertEqual(found("", None, "paper"), [0, 3])
        self.assertEqual(found("three", "Work"), [])
        self.assertEqual(classified(notes[0], "", ""), note("one", "body"))

    def test_duplicate_notes_keep_identity_and_order(self):
        notes = [note("same", "same") for _ in range(5)]
        notes[0]["pinned"] = notes[1]["pinned"] = True
        for current in range(5):
            for source in range(5):
                for dest in range(5):
                    result, active, moved = reorder(notes, current, source, dest)
                    self.assertIs(result[active], notes[current])
                    self.assertIs(result[moved], notes[source])
                    self.assertEqual(moved, dest if (source < 2) == (dest < 2) else source)
        result, active, moved = reorder(notes, 1, 4)
        self.assertEqual((active, moved), (2, 0))
        self.assertIs(result[active], notes[1])
        self.assertNotIn("pinned", notes[4])
        result, active, moved = reorder(result, 1, 1)
        self.assertEqual((active, moved), (2, 2))
        self.assertFalse(result[active]["pinned"])
        self.assertIs(result[1], notes[1])

    def test_literal_matching_and_original_positions(self):
        notes = [note("标题 [x]"), note("unrelated", "🙂正文\n[X]"), note("X")]
        self.assertEqual(list(filter(None, search_notes(notes, "[X]"))),
                         [(0, 3, -1), (1, -1, 4)])
        self.assertEqual(list(filter(None, search_notes(notes, "正文"))), [(1, -1, 1)])

    def test_long_note_and_block_boundary(self):
        body = "文" * 65534 + "aBcD中文" + "后" * 300000
        stream = search_notes([note(body=body)], "ABCD中文")
        self.assertEqual(list(filter(None, stream)), [(0, -1, 65534)])
        part = snippet(body, 65534, "")
        self.assertIn("aBcD中文", part)
        self.assertLess(len(part), 150)
        self.assertEqual(snippet(" \n ", -1, "无标题"), "无标题")


class PickerTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.root.attributes("-alpha", 0)
        self.root.geometry("480x380+28000+28000")
        self.root.deiconify()
        self.root.update()
        self.errors = []
        self.root.report_callback_exception = lambda kind, exc, tb: self.errors.append(exc)
        self.notes = [note(f"标题 {n}", f"正文 {n}") for n in range(2000)]
        self.notes[21]["body"] = "abc " * 50000 + "目标 A"
        self.notes[103]["title"] = "目标 B"
        self.original = deepcopy(self.notes)

    def make_dialog(self, scale=1, area=(-28000, -28000, -26000, -26000)):
        def px(n):
            return round(scale*n)
        def font(n, bold=False):
            return ("Microsoft YaHei UI", -px(n), "bold" if bold else "normal")
        d = NoteBrowser(self.root, self.notes, 991, px, font, area)
        d.attributes("-alpha", 0)
        return d

    def tearDown(self):
        self.assertEqual(self.notes, self.original)
        if self.errors:
            raise self.errors[0]

    def test_modal_keyboard_and_geometry(self):
        d = self.make_dialog(scale=1.5)

        def choose():
            self.assertIs(d.grab_current(), d)
            self.assertIs(d.focus_get(), d.entry)
            self.assertTrue(-28000 <= d.winfo_rootx() <= -26000-d.winfo_width())
            self.assertTrue(-28000 <= d.winfo_rooty() <= -26000-d.winfo_height())
            self.assertLessEqual(d.first, d.current)
            self.assertLess(d.current, d.first + d.rows)
            self.assertLess(len(d.listing.find_all()), 60)
            d.entry.insert(0, "  目标  ")
            while d.job is not None:
                self.root.update()
            self.assertEqual([m[0] for m in d.matches], [21, 103])
            rows = [d.listing.itemcget(i, "text") for i in d.listing.find_all()
                    if d.listing.type(i) == "text"]
            self.assertTrue(any("目标 A" in line for line in rows))
            d.entry.event_generate("<Down>")
            d.entry.event_generate("<Return>")

        d.after(40, choose)
        d.after(1500, d.destroy)
        self.assertEqual(d.show(), 103)
        self.assertEqual(d.query_text, "目标")

    def test_empty_clear_wheel_click(self):
        d = self.make_dialog(area=(26000, 26000, 26720, 26500))
        d.deiconify()
        self.root.update()
        d.query.set("没有匹配")
        while d.job is not None:
            self.root.update()
        self.assertFalse(d.matches)
        self.assertIn("未找到", d.listing.itemcget("all", "text"))
        d._accept()
        self.assertTrue(d.winfo_exists())
        d.clear.invoke()
        self.assertEqual(d.query_text, "")
        self.assertEqual(d.selected, 991)
        edge = d.listing.winfo_width()-3
        d.listing.event_generate("<Button-1>", x=edge, y=40)
        d.listing.event_generate("<B1-Motion>", x=edge, y=1)
        d.listing.event_generate("<ButtonRelease-1>", x=edge, y=1)
        self.assertEqual(d.first, 0)
        self.assertIsNone(d.result)
        first = d.first
        d.listing.event_generate("<MouseWheel>", delta=-120)
        self.assertGreater(d.first, first)
        target = d.first+1
        d.listing.event_generate("<Button-1>", x=60, y=d.row_height+20)
        self.assertEqual(d.result, target)

    def test_replacing_in_progress_query_and_escape(self):
        d = self.make_dialog()

        def cancel():
            d.query.set("正文")
            d.query.set("不存在")
            d.query.set("目标 B")
            while d.job is not None:
                self.root.update()
            self.assertEqual(d.matches, [(103, 0, -1)])
            d.entry.event_generate("<Escape>")

        d.after(40, cancel)
        d.after(1500, d.destroy)
        self.assertIsNone(d.show())
        self.assertEqual(d.query_text, "目标 B")
        self.assertFalse(d.winfo_exists())

    def test_pin_search_drag_and_cancel(self):
        d = self.make_dialog(scale=1.5)
        d.deiconify()
        self.root.update()
        c, h = d.listing, d.row_height
        def pin(row):
            c.event_generate("<Button-1>", x=c.winfo_width()-d.px(45), y=h*row+h//2)
            c.event_generate("<ButtonRelease-1>", x=c.winfo_width()-d.px(45), y=h*row+h//2)
        def drag(start, end):
            c.event_generate("<Button-1>", x=d.px(20), y=h*start+h//2)
            c.event_generate("<B1-Motion>", x=d.px(20), y=h*end+h//2)
            c.event_generate("<ButtonRelease-1>", x=d.px(20), y=h*end+h//2)
        d.query.set("目标")
        while d.job is not None:
            self.root.update()
        drag(1, 0)
        self.assertIs(d.notes, self.notes)
        pin(1)
        while d.job is not None:
            self.root.update()
        self.assertEqual(d.notes[0]["title"], "目标 B")
        self.assertEqual(d.matches[0][0], 0)
        self.assertTrue(d.notes[0]["pinned"])
        d.clear.invoke()
        self.assertEqual(d.first, 0)
        pin(2)
        drag(1, 0)
        self.assertEqual(d.notes[0]["title"], "目标 B")
        before = d.notes
        drag(0, 4)
        self.assertIs(d.notes, before)
        drag(4, 2)
        self.assertIs(d.notes[2], before[4])
        pin(0)
        self.assertEqual(d.notes[1]["title"], "目标 B")
        self.assertFalse(d.notes[1]["pinned"])
        self.assertIs(d.notes[d.current], self.notes[991])
        c.event_generate("<Button-1>", x=20, y=h+8)
        c.event_generate("<B1-Motion>", x=20, y=h*d.rows-5)
        self.assertIsNotNone(d.scroll_job)
        before = d.notes
        d._escape(None)
        self.assertIsNone(d.scroll_job)
        self.assertIs(d.notes, before)
        self.assertIsNone(d.result)
        d.destroy()

    def test_io_error_does_not_change_order(self):
        d = self.make_dialog()
        def fail(notes, current):
            raise OSError()
        d.save_order = fail
        d._pin()
        self.assertIs(d.notes, self.notes)
        self.assertEqual(d.current, 991)
        self.assertIn("未保存", d.footer.cget("text"))
        d.destroy()

    def test_label_editor_and_filtered_selection(self):
        d = self.make_dialog()
        d.deiconify()
        self.root.update()
        def fill():
            editor = next(w for w in d.winfo_children() if isinstance(w, LabelEditor))
            editor.group.set("研究")
            editor.tags.set("文献，重要、文献")
            editor._toggle("重要")
            editor._toggle("进度")
            editor._save()
        d.after(40, fill)
        fallback = d.after(1500, lambda: [w.destroy() for w in d.winfo_children()
                                         if isinstance(w, LabelEditor)])
        d.listing.event_generate("<Button-1>", x=d.listing.winfo_width()-107, y=35)
        d.after_cancel(fallback)
        self.assertEqual(d.categories, ["研究"])
        self.assertEqual(d.labels, ["文献", "进度"])
        d.category_pick.options.invoke(2)
        d.tag_pick.options.invoke(3)
        d.query.set("正文")
        while d.job is not None:
            self.root.update()
        self.assertEqual([m[0] for m in d.matches], [988])
        d._nudge(1)
        self.assertEqual(d.notes[988]["title"], "标题 988")
        d._pin()
        while d.job is not None:
            self.root.update()
        self.assertEqual(d.matches[0][0], 0)
        self.assertEqual(d.notes[0]["tags"], ["文献", "进度"])
        d.reset.invoke()
        self.assertFalse(d.filtered)
        d._choose("category", "研究")
        d._accept()
        self.assertEqual(d.result, 0)


if __name__ == "__main__":
    unittest.main()
