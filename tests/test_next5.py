import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
from matches import compare, EXAMPLE
from copy import deepcopy


class Matches(unittest.TestCase):
    def test_three(self):
        result = compare(EXAMPLE)
        self.assertEqual(result["overlaps"][0]["candidate_intervals"], [[2, 10, 28]])
        self.assertEqual(len(result["groups"]), 2)

    def test_missing_pair(self):
        row = deepcopy(EXAMPLE)
        row["pairs"].pop(2)
        self.assertEqual(compare(row)["overlaps"], [])

    def test_consent(self):
        for update in ({"consent": False}, {"email": "X"}, {"id": "M2"}):
            row = deepcopy(EXAMPLE)
            row["people"][0].update(update)
            with self.assertRaises(ValueError):
                compare(row)

    def test_bad(self):
        row = deepcopy(EXAMPLE)
        row["pairs"][0]["segments"] = [[23, 0, 5]]
        with self.assertRaises(ValueError):
            compare(row)
