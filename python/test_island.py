"""Run with python -B test_island.py on Windows. No clipboard or browser changes."""
from pathlib import Path
from tempfile import TemporaryDirectory
import runpy
import os
import sys
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
app = runpy.run_path(str(Path(__file__).with_name("IslandNote.pyw")))
Island, links = app["Island"], app["links"]
load, save = app["load"], app["save"]


class NoteTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows file lock")
    def test_startup(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, LOCALAPPDATA=directory):
            def session(root):
                self.assertTrue((Path(directory) / "IslandNote-Python" / "instance.lock").exists())
                root.update_idletasks()
                root.destroy()

            with patch.object(tk.Tk, "mainloop", session), patch("tkinter.messagebox.showerror") as error:
                app["main"](Path(directory))
                error.assert_not_called()

    def test_portable_startup_and_recovery(self):
        with TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "IslandNote.portable").touch()
            data, history = app["directories"](home)
            self.assertEqual((data, history), (home / "data", home / "backup"))
            path = data / "notes.json"
            save(path, [{"title": "测试", "body": "便签内容"}], 0)
            original = path.read_bytes()
            def session(root):
                root.update_idletasks()
                self.assertTrue((data / "instance.lock").exists())
                self.assertEqual(app["backup"].versions(history)[0].read_bytes(), original)
                root.destroy()
            with patch.object(tk.Tk, "mainloop", session), patch("tkinter.messagebox.showerror") as error:
                app["main"](home)
                error.assert_not_called()
            path.write_bytes(b"{")
            with patch("tkinter.messagebox.askyesno", return_value=False):
                self.assertFalse(app["check_data"](path, history))
                self.assertEqual(path.read_bytes(), b"{")
            with patch("tkinter.messagebox.askyesno", return_value=True):
                self.assertTrue(app["check_data"](path, history))
                self.assertEqual(path.read_bytes(), original)
                self.assertTrue(list(history.glob("damaged-*.json")))

    def test_urls(self):
        sample = "微信：https://mp.weixin.qq.com/s?a=1&b=x%20y#ok。\n（www.test.com）[链接](https://a.com/b_(c))"
        self.assertEqual([v for _, _, v in links(sample)], [
            "https://mp.weixin.qq.com/s?a=1&b=x%20y#ok", "https://www.test.com", "https://a.com/b_(c)"])
        self.assertFalse(list(links("javascript:bad file:///www.x.com ftp://www.y.com http://a@b.com http://x:xx")))

    def test_storage(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "notes.json"
            notes, selected = load(path)
            notes[0]["body"] = "很长的中文\n🙂\t" * 20000
            save(path, notes, selected)
            self.assertEqual(load(path), (notes, selected))
            path.write_text("{}", encoding="utf-8")
            self.assertRaises(ValueError, load, path)
            self.assertEqual(path.read_text(encoding="utf-8"), "{}")

    def test_window(self):
        with TemporaryDirectory() as directory:
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            root.report_callback_exception = lambda t, exc, tb: self.fail(str(exc))
            path = Path(directory) / "notes.json"
            island = Island(root, path)
            with patch("winreg.CreateKeyEx"), patch("winreg.SetValueEx") as enable, \
                    patch("winreg.DeleteValue") as disable:
                island.startup.set(True)
                island.set_startup()
                self.assertIn("pythonw.exe", enable.call_args.args[-1])
                self.assertIn("IslandNote.pyw", enable.call_args.args[-1])
                island.startup.set(False)
                island.set_startup()
                disable.assert_called_once()
            root.geometry("+5000+5000")
            root.deiconify()

            def pump(ms):
                end = tk.BooleanVar(root)
                root.after(ms, lambda: end.set(True))
                root.wait_variable(end)

            # Keep the live widget off the desktop during animation.
            original = root.geometry
            root.geometry = lambda size: original(size.split("+", 1)[0] + "+5000+5000")
            island.inside = lambda: True
            island.enter()
            pump(350)
            self.assertTrue(island.open)
            self.assertTrue(island.card.winfo_ismapped())
            text = "🙂 查阅 https://example.org/。\r\nwww.test.com\n" + "长文内容。\n" * 300
            with patch.object(root, "clipboard_get", return_value=text):
                island.paste()
            pump(350)
            root.update_idletasks()
            self.assertEqual(island.body.get(*island.body.tag_ranges("link")[:2]), "https://example.org/")
            self.assertEqual(len(island.targets), 2)
            start = next(iter(island.targets))
            x, y, *_ = island.body.bbox(start)
            with patch("webbrowser.open", return_value=True) as launch:
                island.body.event_generate("<Motion>", x=x+1, y=y+1)
                island.body.event_generate("<Button-1>", x=x+1, y=y+1)
                island.body.event_generate("<ButtonRelease-1>", x=x+1, y=y+1)
                launch.assert_called_once_with("https://example.org/")
            island.body.yview_moveto(.55)
            pump(60)
            island.new()
            island.title.set("便签标题")
            island.body.insert("end", "第二段内容")
            pump(470)
            self.assertEqual(load(path)[0][1]["body"], "第二段内容")
            island.finish()
            island.step(-1)
            pump(60)
            self.assertGreater(island.body.yview()[0], .45)
            self.assertEqual(island.note["body"], text.replace("\r\n", "\n"))
            island.pin()
            island.inside = lambda: False
            island.leave()
            pump(420)
            self.assertTrue(island.open)
            island.pin()
            pump(620)
            self.assertFalse(island.open)
            self.assertEqual(load(path)[1], 0)
            self.assertEqual(load(path)[0][1]["title"], "便签标题")
            island.manual_backup()
            versions = app["backup"].versions
            first = versions(island.history)[0]
            self.assertEqual(first.read_bytes(), path.read_bytes())
            with patch("tkinter.messagebox.askyesno", return_value=True):
                island.delete()
                self.assertEqual(len(load(path)[0]), 1)
                self.assertEqual(versions(island.history)[0].read_bytes(), first.read_bytes())
                with patch("tkinter.filedialog.askopenfilename", return_value=str(first)):
                    island.restore_version()
                self.assertEqual(len(island.notes), 2)
                self.assertEqual(path.read_bytes(), first.read_bytes())
                self.assertEqual(len(load(versions(island.history)[0])[0]), 1)


if __name__ == "__main__":
    unittest.main()
