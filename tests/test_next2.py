import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
import gazetteer as g


class Archive(unittest.TestCase):
    def test_names(self):
        self.assertGreater(len(list(g.directory())), 80)
        self.assertIn("Грузия", [r["area"] for r in g.search("Тифлис", 1899, "birth")])

    def test_cross_border(self):
        self.assertTrue(
            {"Латвия", "Беларусь"}
            <= {r["area"] for r in g.search("Витебск", 1812, "household")}
        )

    def test_dates(self):
        self.assertIn("ревизии", g.search("Тула", 1811, "household")[0]["check"])
        self.assertIn(
            "похозяйственные", g.search("Тула", 1951, "household")[0]["check"]
        )

    def test_ambiguous(self):
        with self.assertRaises(ValueError):
            g.search("а", 1700, "work")
