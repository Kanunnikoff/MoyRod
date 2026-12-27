import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
sys.path.insert(0, str(SKILL / "scripts"))
import ancestry as a


class Old(unittest.TestCase):
    def setUp(self):
        self.one = {
            "kind": "census",
            "id": "A",
            "ref": "S",
            "year": 1710,
            "place": "Яр",
            "neighbors": ["Сосновы"],
            "members": [{"name": "Иван Петров сын", "age": {"value": 20}}],
        }
        self.two = dict(
            self.one,
            id="B",
            year=1722,
            members=[{"name": "Иванъ Петров", "age": {"value": 32}}],
        )

    def test_names(self):
        r = a.compare(self.one, self.two)
        self.assertEqual(r["anchors"], 1)
        self.assertEqual(r["neighbors"], ["сосновы"])

    def test_twins(self):
        self.two["members"] *= 2
        r = a.compare(self.one, self.two)
        self.assertEqual(r["anchors"], 0)
        self.assertTrue(r["pairs"][0]["ambiguous"])

    def test_uncertain(self):
        self.two["members"][0]["age"]["value"] = 70
        self.assertEqual(a.compare(self.one, self.two)["anchors"], 0)

    def test_era(self):
        self.assertTrue(a.waypoints(1748, 1748))
        self.assertFalse(a.waypoints(1690, 1691))

    def test_rank(self):
        r = a.trace(
            {"records": [dict(self.one, id="C", place="Другой"), self.one, self.two]},
            "B",
            1,
        )
        self.assertEqual(r["earlier"][0]["total"], 2)
        self.assertEqual(r["earlier"][0]["alternatives"][0]["earlier"], "A")
