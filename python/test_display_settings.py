"""Use disposable settings and a real, offscreen Tk window. No mouse or keyboard automation."""
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import time
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import display_settings as display

Island = runpy.run_path(str(Path(__file__).with_name("IslandNote.pyw")))["Island"]


class PreferencesTests(unittest.TestCase):
    def test_data_bounds_and_invalid_settings(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            bounds = display.limits(1024, 640)
            for raw in (None, b"[]", b"{", b'{"position":true, "width":"bad"}'):
                if raw is not None:
                    path.write_bytes(raw)
                self.assertEqual(display.load(path, bounds), display.Display())
            path.write_text('{"position":102,"width":1600,"height":2,"dwell_ms":9999}')
            self.assertEqual(display.load(path, bounds), display.Display(100, 1024, 250, 2000))
            self.assertEqual(display.load(path, display.limits(300, 200)).width, 300)
            prefs = display.Display(23, 500, 300, 700)
            prefs.save(path)
            self.assertEqual(display.load(path, bounds), prefs)
            self.assertEqual(set(json.loads(path.read_text())), {"position", "width", "height", "dwell_ms"})

    def test_relative_anchor_keeps_capsule_inside_panel(self):
        for position in range(101):
            prefs = display.Display(position)
            small = prefs.left(1667, 168)
            large = prefs.left(1667, 900)
            self.assertLessEqual(0, large)
            self.assertLessEqual(large, small)
            self.assertLessEqual(small+168, large+900)
            self.assertLessEqual(large+900, 1667)

    def test_real_dialog_and_dwell(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.json"
            path.write_text('{"notes":[{"title":"demo","body":"sample text"}]}')
            original = path.read_bytes()
            root = tk.Tk()
            self.addCleanup(root.destroy)
            errors = []
            root.report_callback_exception = lambda kind, exc, tb: errors.append(exc)
            island = Island(root, path)
            geometry = root.geometry
            root.geometry = lambda size: geometry(size.split("+", 1)[0] + "+5000+5000")
            cursor = [root.winfo_screenwidth()//2, 1]
            root.winfo_pointerxy = lambda: tuple(cursor)
            root.winfo_rootx = lambda: island.display.left(root.winfo_screenwidth(), root.winfo_width())
            root.winfo_rooty = lambda: 0

            def pump(ms):
                done = tk.BooleanVar(root)
                root.after(ms, lambda: done.set(True))
                root.wait_variable(done)
                if errors:
                    raise errors[0]

            def use_dialog(action):
                visited = []
                show = display.SettingsDialog.show
                def show_offscreen(dialog):
                    dialog.geometry("+5000+5000")
                    def interact():
                        visited.append(True)
                        try:
                            self.assertTrue(dialog.winfo_ismapped())
                            self.assertTrue(island.busy)
                            action(dialog)
                        finally:
                            if dialog.winfo_exists():
                                dialog.cancel()
                    dialog.after(80, interact)
                    show(dialog)
                with patch.object(display.SettingsDialog, "show", show_offscreen):
                    island.popup.invoke("显示设置…")
                    pump(210)
                self.assertEqual(visited, [True])
                self.assertFalse(island.busy)

            pump(650)
            self.assertTrue(island.open)
            defaults = island.display
            def cancel(dialog):
                dialog.controls["position"].set(0)
                dialog.controls["height"].set(280)
                dialog.update_idletasks()
                self.assertEqual(island.display.position, 0)
                self.assertEqual(root.winfo_height(), island.px(280))
                dialog.cancel()

            use_dialog(cancel)
            self.assertEqual(island.display, defaults)
            self.assertFalse(island.settings_path.exists())

            def save(dialog):
                self.assertGreater(dialog.controls["position"].track.winfo_width(), 20)
                dialog.controls["position"].set(100)
                dialog.controls["width"].text.set("445")
                dialog.controls["height"].text.set("310")
                dialog.controls["dwell_ms"].text.set("0.85")
                dialog.accept()

            use_dialog(save)
            expected = display.Display(100, 445, 310, 850)
            self.assertEqual(island.display, expected)
            self.assertEqual(display.load(island.settings_path, island.size_limits()), expected)
            self.assertEqual(root.winfo_width(), island.px(445))
            self.assertEqual(root.winfo_height(), island.px(310))
            island.collapse(True)
            pump(240)
            self.assertFalse(island.at_top())
            cursor[0] = root.winfo_screenwidth()-1
            self.assertTrue(island.at_top())
            start = time.monotonic()
            pump(600)
            self.assertEqual(island.phase, "preview")
            while not island.card.winfo_ismapped() and time.monotonic() - start < 1.5:
                pump(15)
            self.assertTrue(island.open)
            self.assertGreaterEqual(time.monotonic() - start, .85)

            def reset(dialog):
                dialog.defaults()
                self.assertEqual(island.display, defaults)
                dialog.accept()

            use_dialog(reset)
            self.assertEqual(display.load(island.settings_path, island.size_limits()), defaults)
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse(errors)


if __name__ == "__main__":
    unittest.main()
