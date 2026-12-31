"""Exercise real Tk drag bindings without moving the desktop pointer or loading user data."""
from dataclasses import replace
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import display_settings as display

app = runpy.run_path(str(Path(__file__).with_name("IslandNote.pyw")))
Island = app["Island"]


class GeometryTests(unittest.TestCase):
    def test_nearest_edge_preserves_grab_offset_and_other_settings(self):
        area, size = (30, 40, 1430, 940), (400, 300)
        prefs = display.Display(position=37, width=400, height=300, font_size=21, transparency=43)
        for point, edge, position, origin in (
                ((360, 52), "top", 25, (280, 40)),
                ((860, 960), "bottom", 75, (780, 640)),
                ((32, 210), "left", 25, (30, 190)),
                ((1427, 510), "right", 75, (1030, 490)),
                ((29, 41), "left", 0, (30, 40)),
                ((1410, 940), "bottom", 100, (1030, 640))):
            with self.subTest(edge=edge, point=point):
                docked = prefs.docked(area, size, point, (80, 20))
                self.assertEqual(docked, replace(prefs, edge=edge, position=position))
                self.assertEqual(docked.origin(area, size), origin)
        # A panel filling the work area has no remaining travel.
        full = prefs.docked(area, (1400, 900), (30, 400), (20, 20))
        self.assertEqual(full.origin(area, (1400, 900)), (30, 40))

    def test_legacy_and_invalid_edge_keep_existing_preferences(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            bounds = display.limits(1360, 740)
            for extra in ({}, {"edge": "invalid"}, {"edge": ["right"]}, {"edge": None}):
                path.write_text(json.dumps(dict(position=72, line_gap=12, **extra)))
                self.assertEqual(display.load(path, bounds), display.Display(position=72, line_gap=12))


class DockingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "notes.json"
        app["save"](self.path, [{"title": "demo", "body": "sample", "offset": 0}], 0)
        self.original = self.path.read_bytes()
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.errors = []
        self.root.report_callback_exception = lambda kind, exc, tb: self.errors.append(exc)
        # Simulate a work area offset from the screen origin. Retain the requested
        # position for hit testing but map every actual window outside the desktop.
        scale = max(1, self.root.winfo_fpixels("1i") / 96)
        self.area = (20, 30, 20 + round(1600*scale), 30 + round(900*scale))
        self.cursor = (0, 0)
        self.origin = (0, 0)
        geometry = self.root.geometry

        def offscreen(spec):
            size, x, y = spec.split("+")
            self.origin = int(x), int(y)
            return geometry(size + "+5000+5000")

        self.root.geometry = offscreen
        self.root.winfo_rootx = lambda: self.origin[0]
        self.root.winfo_rooty = lambda: self.origin[1]
        self.root.winfo_pointerxy = lambda: self.cursor
        self.screens = {"main": (self.area, self.area)}
        area = patch.dict(Island.work_area.__globals__, monitors=lambda root: dict(self.screens))
        area.start()
        self.addCleanup(area.stop)

    def start(self, edge, transparency=0):
        display.Display(edge=edge, dwell_ms=200, leave_ms=50, font_size=18, transparency=transparency).save(
            self.path.with_name("settings.json"))
        self.island = Island(self.root, self.path)
        self.pump(90)

    def pump(self, ms):
        done = tk.BooleanVar(self.root)
        self.root.after(ms, lambda: done.set(True))
        self.root.wait_variable(done)
        # Windows can dispatch the timer before queued Tk layout and layer updates.
        self.root.update_idletasks()
        if self.errors:
            raise self.errors[0]

    def event(self, widget, sequence, point):
        self.cursor = point
        widget.event_generate(sequence, rootx=point[0], rooty=point[1], x=3, y=3)

    def drag(self, widget, point, edge):
        island = self.island
        start = self.origin[0] + island.px(35), self.origin[1] + island.px(22)
        self.event(widget, "<ButtonPress-1>", start)
        self.event(widget, "<B1-Motion>", point)
        self.pump(100)
        self.assertTrue(island.open)
        self.event(widget, "<ButtonRelease-1>", point)
        self.pump(80)
        self.assertEqual(island.display.edge, edge)
        self.assertFalse(island.editing)
        self.assertEqual(island.display.font_size, 18)
        self.assertEqual(display.load(island.settings_path, island.size_limits()), island.display)
        self.assertEqual(self.origin, island.display.origin(self.area, (island.width, island.height)))
        self.cursor = (0, 0)
        self.pump(340)
        self.assertEqual(island.phase, "hidden")
        if island.display.transparency:
            self.assertFalse(island.foreground.winfo_ismapped())
        self.assertEqual(self.path.read_bytes(), self.original)

    def check_side(self):
        island = self.island
        self.assertFalse(island.backdrop.visible)
        self.assertTrue(self.root.winfo_ismapped())
        size = island.px(4), island.px(64)
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()), size)
        self.assertEqual(self.origin, island.display.origin(self.area, size))
        self.assertFalse(island.card.winfo_ismapped())
        flags = app["user32"].GetWindowLongW(island.hwnd, app["GWL_EXSTYLE"])
        self.assertEqual(flags & app["PREVIEW_FLAGS"], app["PREVIEW_FLAGS"])
        left, _, right, _ = self.area
        x, sign = (left, 1) if island.display.edge == "left" else (right-1, -1)
        y = self.origin[1] + size[1] // 2
        self.cursor = x + sign * island.px(6), y
        self.assertFalse(island.at_edge())
        self.cursor = x, self.origin[1] - 1
        self.assertFalse(island.at_edge())
        self.cursor = x, y
        self.pump(138)
        self.assertEqual(island.phase, "preview")
        self.assertFalse(island.backdrop.visible)
        self.cursor = (0, 0)
        self.pump(120)
        self.assertEqual(island.phase, "hidden")
        self.cursor = x, y
        # The dwell timer is checked above. Wait for the native windows to map
        # instead of assuming they are ready in a single fixed time slice.
        for _ in range(40):
            self.pump(20)
            if island.card.winfo_ismapped() and island.anim_job is None:
                break
        self.assertTrue(island.open and island.card.winfo_ismapped())
        if island.backdrop.visible:
            self.assertEqual(island.backdrop.size[:2], (island.width, island.height))
            self.assertTrue(island.foreground.winfo_ismapped())
        if island.display.transparency:
            self.assertTrue(island.foreground.winfo_ismapped())
        flags = app["user32"].GetWindowLongW(island.hwnd, app["GWL_EXSTYLE"])
        self.assertEqual(flags & app["PREVIEW_FLAGS"], 0)

    def test_drag_both_handles_and_hide_above_taskbar(self):
        self.start("top", transparency=45)
        left, top, right, bottom = self.area
        center = (left+right)//2
        self.cursor = center, top
        self.pump(540)
        island = self.island
        self.assertTrue(island.open)
        self.drag(island.handle, (left, (top+bottom)//2), "left")
        self.check_side()
        self.drag(island.heading, (right-1, (top+bottom)//2), "right")
        self.check_side()
        self.drag(island.handle, (center, bottom-1), "bottom")
        self.assertFalse(self.root.winfo_ismapped())
        x, _ = island.display.origin(self.area, island.small)
        self.cursor = x + island.small[0]//2, bottom
        self.assertFalse(island.at_edge())
        self.cursor = self.cursor[0], bottom-1
        self.pump(540)
        self.assertTrue(island.open)
        self.assertEqual(self.origin[1] + self.root.winfo_height(), bottom)

    def test_restored_side_and_click_to_rename(self):
        self.start("right")
        self.check_side()
        title = self.island.heading
        point = self.origin[0] + 90, self.origin[1] + 20
        self.event(title, "<ButtonPress-1>", point)
        self.event(title, "<ButtonRelease-1>", point)
        self.pump(70)
        self.assertTrue(self.island.editing and self.island.entry.winfo_ismapped())
        self.assertEqual(self.island.display.edge, "right")

    def test_drag_to_portrait_monitor_unplug_and_return(self):
        main = self.area
        portrait = (-1400, -220, -520, 1230)
        self.screens["portrait"] = ((-1400, -220, -520, 1280), portrait)
        self.start("top", transparency=38)
        self.cursor = (main[0]+main[2])//2, main[1]
        self.pump(540)
        island = self.island
        self.area = portrait
        self.drag(island.handle, (-1398, 510), "left")
        self.assertEqual(island.display.monitor, "portrait")
        saved = island.settings_path.read_bytes()
        origin = self.origin
        other = self.screens.pop("portrait")
        island.next_area_check = 0
        self.pump(110)
        self.assertEqual(island.area, main)
        self.assertEqual(island.settings_path.read_bytes(), saved)
        self.screens["portrait"] = other
        island.next_area_check = 0
        self.pump(110)
        self.assertEqual(self.origin, origin)
        self.check_side()
        self.assertEqual(island.foreground.winfo_geometry(), self.root.winfo_geometry())
        island.next_screen()
        self.assertEqual(island.area, main)
        self.assertEqual(island.display.edge, "left")
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_start_with_negative_origin_and_taskbar(self):
        work = (-1024, -300, -64, 900)
        self.screens["secondary"] = ((-1024, -300, -64, 960), work)
        self.assertEqual(app["monitor_at"](self.screens, -120, 945), "secondary")
        settings = display.Display(monitor="secondary", edge="bottom", position=65, dwell_ms=100)
        settings.save(self.path.with_name("settings.json"))
        island = Island(self.root, self.path)
        self.assertEqual(island.area, work)
        x, y = settings.origin(work, island.small)
        self.cursor = x+5, work[3]-1
        self.pump(440)
        self.assertTrue(island.open)
        self.assertEqual(self.origin, settings.origin(work, (island.width, island.height)))
        self.assertEqual(self.origin[1]+island.height, work[3])
        self.assertEqual(island.display, settings)

    def test_work_area_change_cancel_and_failed_save(self):
        self.start("left")
        island = self.island
        left, top, right, bottom = self.area
        self.area = left, top, right, bottom-100
        self.screens["main"] = self.area, self.area
        island.next_area_check = 0
        self.pump(100)
        self.check_side()
        island.pin()
        initial, origin = island.settings_path.read_bytes(), self.origin
        target = (right-1, top+150)
        for widget in (island.handle, island.heading):
            point = (origin[0]+45, origin[1]+20)
            self.event(widget, "<ButtonPress-1>", point)
            self.event(widget, "<B1-Motion>", target)
            self.pump(70)
            self.assertNotEqual(self.origin, origin)
            self.assertEqual(island.settings_path.read_bytes(), initial)
            if widget is island.handle:
                island.escape()
            with patch.object(display.Display, "save", side_effect=OSError) as save:
                self.event(widget, "<ButtonRelease-1>", target)
                if widget is island.handle:
                    save.assert_not_called()
                else:
                    save.assert_called_once()
            self.pump(100)
            self.assertEqual(self.origin, origin)
            self.assertTrue(island.pinned and island.open)
            self.assertEqual(island.display.edge, "left")
            self.assertEqual(island.settings_path.read_bytes(), initial)
        island.center()
        self.pump(90)
        self.assertEqual((island.display.edge, island.display.position), ("top", 50))
        self.assertEqual(self.origin[1], top)
        self.assertEqual(self.path.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()
