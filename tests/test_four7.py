import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import matches as m
from copy import deepcopy


class Genetics(unittest.TestCase):
    def test_profiles(self):
        data = deepcopy(m.EXAMPLE)
        data["people"][0].update(profiles=["P1", "P2"], slots=[2, 3])
        data["pairs"][0].update(a="P1", metrics=[[14, 200]])
        row = m.compare(data)
        self.assertEqual(row["metrics"][0]["largest_cm"], 14)
        self.assertEqual(row["coverage"]["M1"][1]["missing"], 1)
        self.assertEqual(row["untested"], 2)
        data["pairs"].append(dict(a="P2", b="M2"))
        with self.assertRaises(ValueError):
            m.compare(data)

    def test_invalid(self):
        for vals in ([[80, 200]], [[3, 0]], [[float("nan"), 1]]):
            data = deepcopy(m.EXAMPLE)
            data["pairs"][0]["metrics"] = vals
            with self.assertRaises(ValueError):
                m.compare(data)
