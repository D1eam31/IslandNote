"""Markdown and Tk regression tests using disposable notes and offscreen windows."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_features as fixtures
from markdown_view import Layout, Markdown
from display_settings import load, limits

app = fixtures.app
SAMPLE = """# 课题进展
> **中文** 和 *斜体*

- [x] 完成
- [ ] 待看 [资料](https://example.org/paper)
1. 计划
---
~~~python
**code** www.example.org
~~~
| 项目 | 完成度 |
| :--- | ---: |
| 基线 | 85% |
| 采集 | 100% |
"""


class DocumentTests(unittest.TestCase):
    def test_blocks_destinations_and_source_offsets(self):
        doc = Layout(SAMPLE, app["links"])
        self.assertIn("课题进展\n▏中文 和 斜体", doc.text)
        self.assertIn("☑ 完成\n☐ 待看 资料\n1. 计划", doc.text)
        self.assertIn("**code** www.example.org\n项目\t完成度\n基线\t85%", doc.text)
        self.assertEqual([url for style, _, _, url in doc.runs if style == "link"],
                         ["https://example.org/paper"])
        for needle, shown in (("paper", "资料"), ("基线", "基线"), ("计划", "计划"),
                              ("**中文**", "中文"), ("资料", "资料")):
            start = SAMPLE.index(needle)
            a, b = doc.match(start, start+len(needle))
            self.assertEqual(doc.text[a:b], shown)
        self.assertEqual(doc.offset(len(SAMPLE)), len(doc.text))

    def test_fallback_and_literals(self):
        for raw in ("**test** "*5000, "笔记"*300000, "不是#标题", "![x](https://a.test)",
                    "[local](file:///path)", "<iframe src='https://example.org'>"):
            doc = Layout(raw, app["links"])
            self.assertEqual(doc.text, raw)
            self.assertFalse(doc.runs)
        self.assertEqual(Layout(SAMPLE, app["links"], False).text, SAMPLE)


class ViewTests(unittest.TestCase):
    setUp = fixtures.DesktopTests.setUp
    expand = fixtures.DesktopTests.expand

    def tearDown(self):
        self.root.update_idletasks()

    def open_note(self, text):
        self.root.clipboard_get.return_value = text
        self.island.quick_capture()
        self.expand()
        return self.island, self.island.body

    def test_edit_live_reveal_undo_and_full_copy(self):
        island, body = self.open_note(SAMPLE)
        self.assertTrue(body.tag_ranges("md_h1"))
        self.assertTrue(body.tag_ranges("md_table1"))
        self.assertTrue(body.tag_ranges("md_task"))
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as copy:
            island.copy()
            copy.assert_called_once_with(SAMPLE)
        island.edit()
        self.assertEqual(body.get("1.0", "end-1c"), SAMPLE)
        def visible(line):
            return body.tk.call(body._w, "get", "-displaychars", f"{line}.0", f"{line}.end")
        self.assertEqual(visible(1), "课题进展")
        body.mark_set("insert", "1.end")
        island.markdown.reveal_line()
        self.assertEqual(visible(1), "# 课题进展")
        self.assertNotIn("**", visible(2))
        body.insert("insert", " edited")
        self.root.update()
        island.markdown.live()
        body.edit_undo()
        self.assertEqual(body.get("1.0", "end-1c"), SAMPLE)
        island.finish()
        self.root.update()
        self.assertEqual(app["load"](self.path)[0][0]["body"], SAMPLE)
        self.assertIsNone(island.markdown.job)

    def test_adjacent_links_after_emoji(self):
        island, body = self.open_note("🙂 [甲](https://a.test)[乙](https://b.test)\n" +
                                      chr(96)+"https://no.test"+chr(96))
        self.assertEqual(len(island.targets), 2)
        with patch("webbrowser.open", return_value=True) as launch:
            for key, target in island.targets.items():
                x, y, *_ = body.bbox(key)
                for event in ("<Motion>", "<Button-1>", "<ButtonRelease-1>"):
                    body.event_generate(event, x=x+1, y=y+1)
                launch.assert_called_with(target)
            self.assertEqual(launch.call_count, 2)
        island.edit()
        self.assertFalse(body.tag_ranges("link"))

    def test_search_moves_to_visible_label_and_source_switch_persists(self):
        island, body = self.open_note(SAMPLE)
        def select(dialog):
            dialog.query_text = "paper"
            dialog.destroy()
            return 0
        with patch.object(app["NoteBrowser"], "show", select):
            island.browse()
        self.assertEqual(body.get(*body.tag_ranges("found")), "资料")
        island.render_markdown.set(False)
        island.toggle_markdown()
        self.assertEqual(body.get("1.0", "end-1c"), SAMPLE)
        self.assertFalse(load(island.settings_path, limits(1280, 720)).markdown)
        island.edit()
        body.insert("end", "extra")
        island.render_markdown.set(True)
        island.toggle_markdown()
        island.finish()
        self.assertEqual(island.note["body"], SAMPLE+"extra")
        self.assertIn("☑", body.get("1.0", "end-1c"))

    def test_peer_scaling_and_large_editor(self):
        island, body = self.open_note(SAMPLE)
        island.preview_display(replace(island.display, transparency=35, font_size=19))
        self.root.update()
        ink = island.foreground
        self.assertIsNotNone(ink)
        self.assertEqual(body.get("1.0", "end-1c"),
                         body.tk.call(ink.peer, "get", "1.0", "end-1c"))
        self.assertTrue(body.tk.call(ink.peer, "tag", "ranges", "md_h1"))
        island.edit()
        body.insert("end", "a"*Markdown.LIVE_LIMIT)
        island.markdown.live()
        self.assertFalse(body.tag_ranges("md_delim"))
        island.finish()
        self.assertTrue(body.tag_ranges("md_h1"))


if __name__ == "__main__":
    unittest.main()
