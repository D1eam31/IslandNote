"""Use disposable settings and a real, offscreen Tk window. No mouse or keyboard automation."""
import ctypes
from ctypes import wintypes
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

app = runpy.run_path(str(Path(__file__).with_name("IslandNote.pyw")))
Island = app["Island"]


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
            path.write_text('{"font_size":99,"line_gap":-1,"transparency":995,"leave_ms":-1}')
            self.assertEqual(display.load(path, bounds), display.Display(
                font_size=32, line_gap=0, transparency=85, leave_ms=0))
            path.write_text('{"font_size":false,"line_gap":null,"transparency":[],"leave_ms":"1"}')
            self.assertEqual(display.load(path, bounds), display.Display())
            for raw, expected in ((-1, 0), (True, 55), (None, 55), (187, 100), (71, 71)):
                path.write_text(json.dumps({"blur": raw}))
                self.assertEqual(display.load(path, bounds).blur, expected)
            for raw, expected in ((False, False), (True, True), (0, True), ("off", True)):
                path.write_text(json.dumps({"markdown": raw}))
                self.assertIs(display.load(path, bounds).markdown, expected)
            prefs = display.Display(23, 500, 300, 700, 18, 0, 55, 0, blur=0, markdown=False)
            prefs.save(path)
            self.assertEqual(display.load(path, bounds), prefs)
            self.assertEqual(set(json.loads(path.read_text())), {
                "position", "width", "height", "dwell_ms", "font_size", "line_gap",
                "transparency", "leave_ms", "edge", "monitor", "blur", "hotkey", "markdown"})

    def test_relative_anchor_keeps_capsule_inside_panel(self):
        for position in range(101):
            prefs = display.Display(position)
            small, _ = prefs.origin((0, 0, 1667, 900), (168, 34))
            large, _ = prefs.origin((0, 0, 1667, 900), (900, 600))
            self.assertLessEqual(0, large)
            self.assertLessEqual(large, small)
            self.assertLessEqual(small+168, large+900)
            self.assertLessEqual(large+900, 1667)

    def test_transparent_reader_and_editor(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            prefs = display.Display(dwell_ms=100, font_size=22, line_gap=13, transparency=70, leave_ms=0)
            prefs.save(folder / "settings.json")
            path = folder / "notes.json"
            text = "https://example.org/\n" + ("自动换行的长文。" * 18 + "\n") * 120
            app["save"](path, [{"title": "test", "body": text, "offset": 0}], 0)
            root = tk.Tk()
            self.addCleanup(root.destroy)
            errors = []
            root.report_callback_exception = lambda kind, exc, tb: errors.append(exc)
            island = Island(root, path)
            geometry = root.geometry
            root.geometry = lambda size: geometry(size.split("+", 1)[0] + "+5000+5000")
            island.inside = island.at_edge = lambda: True

            def pump(ms):
                done = tk.BooleanVar(root)
                root.after(ms, lambda: done.set(True))
                root.wait_variable(done)
                root.update_idletasks()  # Tk may process timers before pending geometry changes.
                if errors:
                    raise errors[0]

            pump(500)
            ink, body = island.foreground, island.body
            self.assertTrue(island.open and ink.winfo_ismapped())
            self.assertTrue(ink.thumb.winfo_ismapped())
            self.assertAlmostEqual(root.attributes("-alpha"), .30 * (.72 if island.backdrop.visible else 1), delta=.01)
            self.assertEqual(ink.attributes("-alpha"), 1)
            flags = app["user32"].GetWindowLongW(ink.hwnd, app["GWL_EXSTYLE"])
            self.assertEqual(flags & app["PREVIEW_FLAGS"], app["PREVIEW_FLAGS"])
            self.assertNotEqual(app["user32"].GetForegroundWindow(), ink.hwnd)
            self.assertNotEqual(app["user32"].GetForegroundWindow(), island.hwnd)
            self.assertEqual(root.tk.call(ink.peer, "get", "1.0", "end-1c"), text)
            x, y, *_ = body.bbox("1.0")
            with patch("webbrowser.open", return_value=True) as launch:
                for event in ("<Motion>", "<Button-1>", "<ButtonRelease-1>"):
                    body.event_generate(event, x=x+1, y=y+1)
                launch.assert_called_once_with("https://example.org/")
            body.yview_moveto(.55)
            body.yview_scroll(13, "pixels")
            pump(110)
            first = body.index("@0,0")
            self.assertTrue(body.compare(first, ">", "1.0"))
            self.assertEqual(root.tk.call(ink.peer, "dlineinfo", first), body.dlineinfo(first))
            body.tag_add("sel", first, first+"+3c")
            pump(60)
            self.assertEqual(str(root.tk.call(ink.peer, "index", "sel.first")), first)
            island.edit(heading=True)
            pump(60)
            self.assertTrue(ink.title_ink.winfo_ismapped())
            self.assertEqual(ink.title_ink.get(), "test")
            island.edit()
            body.insert("end", "more")
            pump(80)
            # Win32 ownership keeps the transparent layer above the focused editor.
            get_window = app["user32"]["GetWindow"]
            get_window.argtypes = [wintypes.HWND, ctypes.c_uint]
            get_window.restype = wintypes.HWND
            self.assertEqual(get_window(ink.hwnd, 4), island.hwnd)  # GW_OWNER
            self.assertEqual(root.tk.call(ink.peer, "get", "end-5c", "end-1c"), "more")
            body.edit_undo()
            self.assertEqual(body.get("1.0", "end-1c"), text)
            island.inside = island.at_edge = lambda: False
            island.leave()
            pump(250)
            self.assertEqual(island.phase, "hidden")
            self.assertFalse(ink.winfo_ismapped())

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
            def origin():
                return island.display.origin(island.area, (root.winfo_width(), root.winfo_height()))
            root.winfo_rootx = lambda: origin()[0]
            root.winfo_rooty = lambda: origin()[1]

            def pump(ms):
                done = tk.BooleanVar(root)
                root.after(ms, lambda: done.set(True))
                root.wait_variable(done)
                root.update_idletasks()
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
                            dialog.update_idletasks()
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

            pump(790)
            self.assertTrue(island.open)
            defaults = island.display
            native = island.backdrop.visible
            self.assertEqual(defaults.blur, 55)
            def cancel(dialog):
                dialog.edge_buttons["left"].invoke()
                self.assertEqual(island.display.edge, "left")
                dialog.controls["position"].set(0)
                dialog.controls["height"].set(280)
                dialog.tabs[1].invoke()
                dialog.controls["font_size"].set(32)
                dialog.controls["line_gap"].set(21)
                dialog.controls["transparency"].set(85)
                dialog.controls["blur"].set(0)
                self.assertFalse(island.backdrop.visible)
                dialog.update_idletasks()
                self.assertTrue(dialog.controls["font_size"].track.winfo_ismapped())
                self.assertAlmostEqual(root.attributes("-alpha"), .15, delta=.01)
                self.assertEqual(int(island.body.cget("spacing2")), island.px(21))
                self.assertTrue(island.foreground.winfo_ismapped())
                self.assertEqual(island.display.position, 0)
                self.assertEqual(root.winfo_height(), island.px(280))
                dialog.cancel()

            use_dialog(cancel)
            self.assertEqual(island.display, defaults)
            self.assertEqual(island.backdrop.visible, native)
            self.assertAlmostEqual(root.attributes("-alpha"), .72 if native else 1, delta=.01)
            self.assertEqual(bool(island.foreground.winfo_ismapped()), native)
            self.assertFalse(island.settings_path.exists())

            def save(dialog):
                self.assertGreater(dialog.controls["position"].track.winfo_width(), 20)
                dialog.controls["position"].set(100)
                dialog.controls["width"].text.set("445")
                dialog.controls["height"].text.set("310")
                dialog.controls["dwell_ms"].text.set("0.85")
                dialog.controls["leave_ms"].text.set("0.65")
                dialog.tabs[1].invoke()
                dialog.controls["font_size"].text.set("19")
                dialog.controls["line_gap"].text.set("9")
                dialog.controls["transparency"].text.set("55")
                dialog.controls["blur"].text.set("81")
                dialog.accept()

            use_dialog(save)
            expected = display.Display(100, 445, 310, 850, 19, 9, 55, 650, blur=81)
            self.assertEqual(island.display, expected)
            self.assertEqual(display.load(island.settings_path, island.size_limits()), expected)
            self.assertEqual(root.winfo_width(), island.px(445))
            self.assertEqual(root.winfo_height(), island.px(310))
            island.collapse(True)
            pump(240)
            self.assertFalse(island.at_edge())
            cursor[0] = root.winfo_screenwidth()-1
            self.assertTrue(island.at_edge())
            start = time.monotonic()
            pump(600)
            self.assertEqual(island.phase, "preview")
            self.assertFalse(island.backdrop.visible)
            while (not island.card.winfo_ismapped() or island.anim_job) and time.monotonic() - start < 1.5:
                pump(15)
            self.assertTrue(island.open)
            self.assertIsNone(island.anim_job)
            self.assertGreaterEqual(time.monotonic() - start, .85)
            pump(40)
            self.assertTrue(island.foreground.winfo_ismapped())
            self.assertEqual(island.foreground.winfo_geometry(), root.winfo_geometry())
            self.assertAlmostEqual(root.attributes("-alpha"), .45 * (.72 if native else 1), delta=.01)
            if native:
                self.assertEqual(island.backdrop.strength, 81)
                self.assertEqual(island.backdrop.size[:2], (root.winfo_width(), root.winfo_height()))
            self.assertEqual(int(island.body.cget("spacing1")) + int(island.body.cget("spacing3")),
                             island.px(9))
            self.assertEqual(root.tk.call("font", "actual", island.body.cget("font"), "-size"),
                             root.tk.call("font", "actual", island.font(19), "-size"))
            cursor[1] = 2000
            pump(430)
            self.assertTrue(island.open)
            cursor[1] = 1
            pump(320)
            self.assertTrue(island.open)
            island.pin()
            cursor[1] = 2000
            pump(710)
            self.assertTrue(island.open)
            island.pin()
            pump(945)
            self.assertFalse(island.open)
            self.assertFalse(island.foreground.winfo_ismapped())
            self.assertFalse(island.backdrop.visible)
            cursor[1] = 1
            pump(1230)
            self.assertTrue(island.open)

            def reset(dialog):
                self.assertEqual(dialog.edge.get(), "right")
                dialog.defaults()
                self.assertEqual(island.display, defaults)
                dialog.accept()

            def side(dialog):
                dialog.edge_buttons["right"].invoke()
                dialog.accept()

            use_dialog(side)
            self.assertEqual(display.load(island.settings_path, island.size_limits()).edge, "right")
            use_dialog(reset)
            self.assertEqual(display.load(island.settings_path, island.size_limits()), defaults)
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse(errors)


if __name__ == "__main__":
    unittest.main()
