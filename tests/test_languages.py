import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
sys.path.insert(0, str(SKILL / "scripts"))
import languages as l


class Language(unittest.TestCase):
    def test_all(self):
        self.assertEqual(len(l.LEX), 14)
        for code in l.LEX:
            x = l.search("Лесной Иван", "Город", "рождение", code)
            self.assertTrue(x["queries"])
            self.assertIn("Лесной Иван", x["forms"])

    def test_diacritics(self):
        self.assertTrue(l.gloss("corka", "pl")[0]["check"])
        self.assertFalse(l.gloss("córka", "pl")[0]["check"])

    def test_changes(self):
        r = l.compare(
            [
                {
                    "literal": "filius 18",
                    "translation": "сын 19",
                    "language": "la",
                    "reviewed": True,
                }
            ]
        )[0]
        self.assertTrue(r["check"])
        self.assertEqual(r["glosses"]["la"][0]["meanings"], ["сын"])

    def test_ambiguous(self):
        a = l.compare([{"literal": "geb. 1820", "language": "de"}])
        self.assertTrue(a[0]["glosses"]["de"][0]["check"])

    def test_escape(self):
        h = l.sheet(l.compare([{"literal": "<x>", "translation": "<script>"}]))
        self.assertNotIn("<script>", h)
