import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import mission as m


class Browse(unittest.TestCase):
    def test_repeat(self):
        r = {"config": {"names": ["Тестов"]}, "scans": []}
        self.assertTrue(m.record_batch(r, "fs", 2, 1, ["Тестову"], "film"))
        self.assertFalse(m.record_batch(r, "fs", 2, 2, ["Тестову"], "film"))
        self.assertEqual(r["scans"][0]["hits"][0]["match"], "form")
        self.assertTrue(m.record_batch(r, "fs", 2, 2, ["А.Тестов"], "film"))
        self.assertEqual([x["page"] for x in r["scans"]], [1, 2])

    def test_adapters(self):
        class Tab:
            def locator(self, s):
                self.q = s
                return self

            def all_inner_texts(self):
                return ["Тестов"] if "tr," in self.q else []

        for code in m.lookup.SITES:
            self.assertEqual(m.visible_rows(Tab(), code), ["Тестов"])
