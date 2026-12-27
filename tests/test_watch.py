import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
sys.path.insert(0, str(SKILL / "scripts"))
import watch


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.f = self.base / "index.csv"

    def run_local(self, data):
        self.f.write_text("id,title,images\n" + data, encoding="utf8")
        return watch.check(self.base, "local", "уезд", file=self.f)

    def test_change(self):
        self.assertTrue(self.run_local("1,Уезд,нет\n2,Уезд,нет")["baseline"])
        res = self.run_local("1,Уезд,да\n3,Уезд,нет")
        self.assertEqual(res["new"][0]["id"], "3")
        self.assertEqual(res["changed"][0]["before"]["images"], "нет")
        self.assertEqual(res["outside"], ["2"])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            self.run_local("1,уезд,да\n1,Уезд,нет")
        self.assertFalse(list(self.base.glob("*.json")))

    def test_review(self):
        r = watch.check(self.base, "ia", "метрика", loader=lambda url: self.fail())
        self.assertFalse(r["saved"])
        self.assertIn("archive.org/", r["preview"][0])

    def test_offline(self):
        def bad(url):
            raise OSError("Отказ")

        with self.assertRaises(OSError):
            watch.check(self.base, "loc", "Kursk", online=True, loader=bad)
        self.assertFalse(list(self.base.glob("*.json")))

    def test_catalogues(self):
        items, total = watch.normalize(
            "ia",
            {
                "response": {
                    "numFound": 2,
                    "docs": [{"identifier": "book", "title": "Имя"}],
                }
            },
        )
        self.assertEqual(total, 2)
        self.assertTrue(items[0]["url"].endswith("/book"))
        row = {"id": "X", "title": "A", "digitized": True}
        r = watch.check(
            self.base,
            "loc",
            "Kursk",
            online=True,
            loader=lambda u: {"pagination": {"of": 100}, "results": [row]},
        )
        self.assertTrue(r["partial"])
        self.assertTrue(r["first_page"][0]["digital"])
        with self.assertRaises(ValueError):
            watch.check(self.base, "loc", "Different", online=True)
