"""Only synthetic notes and offscreen, fully transparent Tk windows."""
from copy import deepcopy
from pathlib import Path
import sys
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from note_browser import NoteBrowser, search_notes, snippet


def note(title="", body=""):
    return {"title": title, "body": body, "offset": .625}


class SearchTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
