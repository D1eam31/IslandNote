"""Synthetic strings only. No app instance, clipboard, browser, or user files."""
from pathlib import Path
import runpy
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from md_inline import parse_inline

links = runpy.run_path(str(Path(__file__).with_name("IslandNote.pyw")))["links"]


class InlineTests(unittest.TestCase):
    def check(self, raw, displayed):
        spans = parse_inline(raw, links)
        removed = set()
        result = {}
        for kind, start, end, target in spans:
            self.assertTrue(0 <= start < end <= len(raw))
            if kind == "hide":
                self.assertFalse(removed.intersection(range(start, end)))
                removed.update(range(start, end))
            else:
                result.setdefault(kind, []).append(target if target else raw[start:end])
        self.assertEqual("".join(c for i, c in enumerate(raw) if i not in removed), displayed)
        return result

    def test_mixed_formats(self):
        result = self.check("🙂中文**加粗和*斜体***，~~删掉~~ 与 ==重点==，__bold__ _斜体_",
                            "🙂中文加粗和斜体，删掉 与 重点，bold 斜体")
        self.assertEqual(result["bold"], ["加粗和*斜体*", "bold"])
        self.assertEqual(result["italic"], ["斜体", "斜体"])
        self.assertEqual(result["strike"], ["删掉"])
        self.assertEqual(result["mark"], ["重点"])
        self.assertEqual(set(self.check("***abc***", "abc")), {"italic", "bold"})

    def test_code_and_escapes(self):
        result = self.check(r"\*普通\* file_name_id `` `x` **b** www.invalid.org `` `a\b`",
                            r"*普通* file_name_id `x` **b** www.invalid.org a\b")
        self.assertEqual(result, {"code": ["`x` **b** www.invalid.org", r"a\b"]})
        self.assertEqual(self.check("2 * 3 == 6 _", "2 * 3 == 6 _"), {})
        self.assertEqual(self.check("`disk:\\`", "disk:\\"), {"code": ["disk:\\"]})

    def test_links(self):
        result = self.check('前[**文章**](https://a.test/m_(n) "说明")、<www.b.test> **https://c.test**',
                            "前文章、www.b.test https://c.test")
        self.assertEqual(result["link"], ["https://a.test/m_(n)", "https://www.b.test", "https://c.test"])
        self.assertEqual(result["bold"], ["文章", "https://c.test"])
        result = self.check("🙂www.test.com，https://a.test/p_file_name?a=1&b=2。",
                            "🙂www.test.com，https://a.test/p_file_name?a=1&b=2。")
        self.assertEqual(result["link"], ["https://www.test.com", "https://a.test/p_file_name?a=1&b=2"])

    def test_invalid_and_inert(self):
        for text in ("![alt](https://img.test/a.png)", "[x](javascript:alert(1))",
                     "[x](file:///a)", "[x](https://user@a.test/)", "[x](https://a.test:90000)",
                     "[x](javascript:https://a.test)", '<img src="https://img.test">'):
            with self.subTest(text=text):
                self.assertEqual(self.check(text, text), {})

    def test_unmatched_runs(self):
        for text in ("["*40000, "*"*40000, "`"*40000, "[a]("*10000, "x_y_"*9000+"z"):
            self.assertEqual(parse_inline(text, links), [])


if __name__ == "__main__":
    unittest.main()
