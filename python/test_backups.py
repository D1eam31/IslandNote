"""Exercise snapshot and restore using only disposable example files."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup


class BackupTests(unittest.TestCase):
    when = datetime(2023, 12, 31, 23, 59, 59, 123456)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "data" / "notes.json"
        self.data.parent.mkdir()
        self.folder = self.root / "backup"

    def write(self, body):
        notes = [{"title": "示例", "body": "第一条", "offset": 0.0},
                 {"title": "资料", "body": body, "offset": 0.375}]
        raw = json.dumps({"notes": notes, "selected": 1}, ensure_ascii=False).encode()
        self.data.write_bytes(raw)
        return raw

    def versions(self):
        return sorted(p for p in self.folder.glob("*.json")
                      if re.fullmatch(r"notes-\d{8}-\d{6}-\d{6}\.json", p.name))

    def test_mixed_pins_preserve_selection_and_legacy_offsets(self):
        raw = json.loads(self.write("正文"))
        raw["notes"].extend([dict(raw["notes"][0], pinned=True),
                             dict(raw["notes"][1], pinned=True)])
        notes, selected = backup.decode(json.dumps(raw).encode())
        self.assertEqual(selected, 3)
        self.assertEqual(notes[3]["offset"], .375)
        self.assertEqual(notes, raw["notes"][2:] + raw["notes"][:2])

    def test_missing_and_invalid_data_never_become_backups(self):
        self.assertIsNone(backup.snapshot(self.data, self.folder))
        for raw in (b"{", b"null", b'{"notes":[]}', b'{"notes":[{"title":"a","body":3}]}'):
            with self.subTest(raw=raw):
                self.data.write_bytes(raw)
                with self.assertRaises(ValueError):
                    backup.snapshot(self.data, self.folder, force=True)
                self.assertEqual(self.data.read_bytes(), raw)
                self.assertFalse(self.versions())

    def test_hour_boundary_deduplication_and_manual_snapshot(self):
        raw = self.write("跨年🙂\nhttps://example.org/?a=1&b=2")
        first = backup.snapshot(self.data, self.folder, now=self.when)
        self.assertEqual(first, self.folder / "notes-20231231-235959-123456.json")
        self.assertEqual(first.read_bytes(), raw)
        changed = self.write("已修改")
        self.assertIsNone(backup.snapshot(self.data, self.folder,
                                          now=self.when + timedelta(milliseconds=400)))
        # A new clock hour begins a second later, rather than 60 minutes later.
        midnight = self.when + timedelta(seconds=1)
        second = backup.snapshot(self.data, self.folder, now=midnight)
        self.assertEqual(second.read_bytes(), changed)
        manual = backup.snapshot(self.data, self.folder, force=True,
                                 now=midnight + timedelta(seconds=1))
        self.assertEqual(manual.read_bytes(), changed)
        self.assertIsNone(backup.snapshot(self.data, self.folder,
                                          now=midnight + timedelta(hours=1)))
        self.assertEqual(self.versions(), [first, second, manual])
        self.assertEqual(first.read_bytes(), raw)

    def test_retention_and_restore_oldest_at_capacity(self):
        self.folder.mkdir()
        unrelated = [self.folder / name for name in ("notes.json", "notes-manual.json",
                                                    "notes-20000101-000000-000001.json.bak")]
        for path in unrelated:
            path.write_bytes(b"keep")
        history = []
        for n in range(63):
            self.write(str(n))
            history.append(backup.snapshot(self.data, self.folder,
                                           now=self.when + timedelta(hours=n)))
        self.assertEqual(self.versions(), history[-60:])
        oldest = history[-60]
        old = oldest.read_bytes()
        current = self.write("恢复之前")
        # Saving the current data may rotate the chosen version out of the folder.
        backup.restore(self.data, self.folder, oldest)
        self.assertEqual(self.data.read_bytes(), old)
        self.assertEqual(len(self.versions()), 60)
        self.assertIn(current, [p.read_bytes() for p in self.versions()])
        for path in unrelated:
            self.assertEqual(path.read_bytes(), b"keep")

    def test_untrusted_or_invalid_source_never_overwrites_data(self):
        current = self.write("原始内容")
        self.folder.mkdir()
        name = "notes-20230101-100000-123000.json"
        for source, raw in ((self.root / name, current), (self.folder / "other.json", current),
                            (self.folder / name, b"{"), (self.folder / name, b'{"notes":[]}')):
            with self.subTest(source=source, raw=raw):
                source.write_bytes(raw)
                with self.assertRaises(ValueError):
                    backup.restore(self.data, self.folder, source)
                self.assertEqual(self.data.read_bytes(), current)

    def test_restore_preserves_corrupt_data_and_handles_missing_file(self):
        original = self.write("可恢复内容")
        source = backup.snapshot(self.data, self.folder)
        corrupted = b'{"notes":['
        self.data.write_bytes(corrupted)
        backup.restore(self.data, self.folder, source)
        self.assertEqual(self.data.read_bytes(), original)
        self.assertTrue(any(p.read_bytes() == corrupted for p in self.root.rglob("*")
                            if p.is_file() and p != self.data))
        self.data.unlink()
        backup.restore(self.data, self.folder, source)
        self.assertEqual(self.data.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
