"""Synthetic input only. No global keys or clipboard access required."""
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
app = runpy.run_path(str(Path(__file__).with_name("IslandNote.pyw")))
Island, desktop = app["Island"], app["desktop"]


class MotionTests(unittest.TestCase):
    def test_crossing_and_lingering(self):
        intent = desktop.HoverIntent()
        for i in range(12):
            self.assertFalse(intent.sample((i*22, 0), i*.02, 1, 1 < i < 10))
        self.assertFalse(intent.sample((0, 0), .24, 1, True))
        self.assertFalse(intent.sample((2, 1), .29, 1, True))
        self.assertTrue(intent.sample((2, 1), .32, 1, True))
        self.assertFalse(intent.sample((2, 10), .34, 1, False))

    def test_secondary_screen_and_maximized(self):
        screen = (-1600, -100, 0, 800)
        self.assertTrue(desktop.covers_screen(screen, screen, False, False))
        for rect in [(0, 0, 1920, 1080), (-1600, -100, 0, 760)]:
            self.assertFalse(desktop.covers_screen(rect, screen, False, False))
        self.assertFalse(desktop.covers_screen(screen, screen, True, True))

    def test_limited_overshoot(self):
        values = [desktop.spring(i/100) for i in range(101)]
        self.assertEqual((values[0], values[-1]), (0, 1))
        self.assertTrue(1 < max(values) < 1.038)


class DesktopTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "notes.json"
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        geometry = self.root.geometry
        self.root.geometry = lambda spec: geometry(spec.split("+")[0]+"+5000+5000")
        self.root.clipboard_get = Mock(return_value="sample\r\nlink")
        self.island = Island(self.root, self.path)
        self.island.cancel("pointer_job")
        self.island.notify_capture = Mock()
        self.island.inside = lambda: True
        self.island.at_edge = lambda: False

    def expand(self):
        island = self.island
        island.phase = "preview"
        island.draw(0)
        island.show_passive()
        with patch.object(desktop, "animations_enabled", return_value=False), \
                patch.object(desktop, "fullscreen", return_value=False), \
                patch.object(desktop, "mouse_pressed", return_value=False):
            island.expand()
        self.root.update()
        self.assertEqual(island.progress, 1)
        self.assertIsNone(island.anim_job)

    def test_capture_during_edit_and_failed_save(self):
        island = self.island
        self.root.clipboard_get.assert_not_called()
        island.quick_capture()
        self.assertEqual(island.note["body"], "sample\nlink")
        self.assertEqual(len(island.notes), 1)
        self.expand()
        island.edit()
        island.body.insert("end", " draft")
        self.root.clipboard_get.return_value = "other"
        island.quick_capture()
        saved, selected = app["load"](self.path)
        self.assertTrue(island.editing)
        self.assertEqual(selected, 0)
        self.assertEqual([n["body"] for n in saved], ["sample\nlink draft", "other"])
        with patch.dict(Island.quick_capture.__globals__, save=Mock(side_effect=OSError)):
            island.quick_capture()
        self.root.clipboard_get.return_value = "  "
        island.quick_capture()
        self.assertEqual(island.notes, saved)
        self.assertEqual(app["load"](self.path), (saved, selected))

    def test_reorder_preserves_editor_and_persists_on_close(self):
        island = self.island
        for text in ("one", "two", "three", "four"):
            self.root.clipboard_get.return_value = text
            island.quick_capture()
        self.expand()
        island.edit()
        island.body.insert("end", " draft")
        browser = app["NoteBrowser"]
        def arrange(dialog):
            dialog.selected = 1
            dialog._pin()
            dialog.selected = 3
            dialog._nudge(-1)
            dialog.destroy()
        with patch.object(browser, "show", arrange):
            island.browse()
        self.assertTrue(island.editing)
        self.assertEqual(island.body.get("1.0", "end-1c"), "four draft")
        self.assertEqual(island.index.cget("text"), "3 / 4")
        saved, selected = app["load"](self.path)
        self.assertEqual(selected, 2)
        self.assertEqual([item["body"] for item in saved], ["two", "one", "four draft", "three"])
        self.assertTrue(saved[0]["pinned"])
        version = island.save_version(force=True)
        island.quick_capture()
        self.assertEqual(app["backup"].restore(self.path, island.history, version), (saved, selected))
        self.assertEqual(app["load"](self.path), (saved, selected))

    def test_classify_current_during_edit_and_backup(self):
        island = self.island
        island.quick_capture()
        self.expand()
        island.edit()
        island.body.insert("end", " draft")
        def label(editor):
            editor.group.set("项目")
            editor.tags.set("A、B，a")
            editor._save()
        with patch.object(app["LabelEditor"], "show", label):
            island.browse(labels=True)
        self.assertTrue(island.editing)
        notes, selected = app["load"](self.path)
        self.assertEqual(notes[selected]["tags"], ["A", "B"])
        self.assertEqual(notes[selected]["category"], "项目")
        self.assertTrue(notes[selected]["body"].endswith(" draft"))
        backup = island.save_version(force=True)
        island.quick_capture()
        self.assertNotIn("tags", island.notes[-1])
        self.assertEqual(app["backup"].restore(self.path, island.history, backup), (notes, selected))

    def test_search_scroll_and_highlight(self):
        island = self.island
        self.root.clipboard_get.return_value = "line\n"*150 + "Last Match"
        island.quick_capture()
        self.root.clipboard_get.return_value = "different"
        island.quick_capture()
        self.expand()
        browser = app["NoteBrowser"]
        show = browser.show

        def select(dialog):
            dialog.geometry("+5000+5000")
            dialog.query.set("last match")
            dialog.after(50, dialog._accept)
            fallback = self.root.after(800, dialog.destroy)
            try:
                return show(dialog)
            finally:
                self.root.after_cancel(fallback)

        with patch.object(browser, "show", select):
            island.browse()
        self.root.update()
        self.assertEqual(island.i, 0)
        self.assertEqual(island.body.get(*island.body.tag_ranges("found")), "Last Match")
        self.assertGreater(island.body.yview()[0], .5)
        self.assertFalse(island.busy)

    def test_avoid_and_restore_side_hint(self):
        island = self.island
        island.display = app["replace"](island.display, edge="right")
        self.expand()
        island.pinned = True
        with patch.object(desktop, "fullscreen", return_value=True):
            self.assertFalse(island.check_fullscreen(1, True))
            island.pinned = False
            self.assertTrue(island.check_fullscreen(2, True))
            self.assertEqual(self.root.state(), "withdrawn")
        island.at_edge = lambda: True
        with patch.object(desktop, "fullscreen", return_value=False):
            self.assertFalse(island.check_fullscreen(3, True))
        self.root.update()
        self.assertTrue(self.root.winfo_ismapped())
        self.assertTrue(island.wait_for_exit)

    def test_conflict_keeps_old_binding(self):
        island = self.island
        old = island.capture_key = Mock(registered=True)
        old.name = "Alt+V"
        with patch.object(desktop, "CaptureKey", return_value=Mock(registered=False)):
            island.set_capture_key("Ctrl+Alt+V")
        old.close.assert_not_called()
        self.assertEqual(island.key_choice.get(), old.name)
        island.set_capture_key("off")
        old.close.assert_called_once()
        self.assertIsNone(island.capture_key)
        self.root.clipboard_get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
