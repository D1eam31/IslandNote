"""Native window lifecycle and fallback tests. The app never reads screen pixels."""
import ctypes as ct
from ctypes import wintypes as wt
import tkinter as tk
import unittest
from unittest.mock import patch

import backdrop


class BackdropTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.geometry("360x250+6000+6000")
        self.root.deiconify()
        self.root.update_idletasks()
        backdrop.u.GetAncestor.argtypes = [wt.HWND, wt.UINT]
        backdrop.u.GetAncestor.restype = wt.HWND
        self.hwnd = backdrop.u.GetAncestor(self.root.winfo_id(), 2)
        self.blur = backdrop.Backdrop()
        self.addCleanup(self.blur.disable)

    def test_zero_and_restricted_environments_never_show_a_layer(self):
        with patch.object(self.blur, "create") as create:
            self.blur.sync(self.hwnd, 0, 36)
            with patch.object(backdrop, "effects_enabled", return_value=False):
                self.blur.sync(self.hwnd, 55, 36)
            create.assert_not_called()
        self.assertFalse(self.blur.visible)
        self.assertIsNone(self.blur.hwnd)

    def test_composition_failure_falls_back_without_repeated_attempts(self):
        with patch.object(backdrop, "effects_enabled", return_value=True), \
                patch.object(backdrop, "accent", return_value=False) as accent:
            layer = backdrop.Backdrop()
            self.addCleanup(layer.disable)
            layer.sync(self.hwnd, 60, 36)
            layer.sync(self.hwnd, 75, 36)
            accent.assert_called_once()
            self.assertTrue(layer.failed)
            self.assertFalse(layer.visible)
            self.assertIsNone(layer.hwnd)

    def test_native_key_strength_tracking_and_disposal(self):
        if not backdrop.effects_enabled() or not backdrop.accent:
            self.skipTest("Composition effects are disabled on this desktop")
        u = backdrop.u
        for amount, width in [(1, 360), (55, 410), (100, 410)]:
            self.root.geometry(f"{width}x250+6000+6000")
            self.root.update_idletasks()
            self.blur.sync(self.hwnd, amount, 36)
            self.assertTrue(self.blur.visible)
            handle = wt.HWND(self.blur.hwnd)
            key, alpha, flags = wt.DWORD(), ct.c_ubyte(), wt.DWORD()
            self.assertTrue(u.GetLayeredWindowAttributes(handle, ct.byref(key), ct.byref(alpha), ct.byref(flags)))
            self.assertEqual((key.value, flags.value), (0xffffff, 3))
            self.assertEqual(alpha.value, (amount*255+50)//100)
            rect = wt.RECT()
            self.assertTrue(u.GetWindowRect(handle, ct.byref(rect)))
            self.assertEqual((rect.left, rect.top, rect.right-rect.left), (6000, 6000, width))
            self.assertEqual(u.GetWindowLongW(handle, -20) & 0x08000020, 0x08000020)
            region = wt.HRGN(backdrop.g.CreateRoundRectRgn(0, 0, 1, 1, 1, 1))
            try:
                self.assertGreater(u.GetWindowRgn(handle, region), 0)
                self.assertFalse(backdrop.g.PtInRegion(region, 0, 0))
                self.assertTrue(backdrop.g.PtInRegion(region, width-4, 80))
            finally:
                backdrop.g.DeleteObject(region)
        self.blur.sync(self.hwnd, 0, 36)
        self.assertFalse(u.IsWindowVisible(handle))
        self.blur.disable()
        self.assertFalse(u.IsWindow(handle))
