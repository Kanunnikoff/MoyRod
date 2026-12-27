import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
from transfer import review, ged, validate
from exchange import decode
import json

SAMPLE = """0 HEAD
1 GEDC
2 VERS 5.5.1
0 @P@ INDI
1 NAME Учебный
1 BIRT
2 DATE 10 MAY 1895
2 PLAC Примерово
2 SOUR @S@
3 PAGE Лист 25
1 _EXTRA Перепроверить
0 @S@ SOUR
1 TITL Книга
0 TRLR
""".encode()


class Exchange(unittest.TestCase):
    def test_citation(self):
        row = review(SAMPLE)
        self.assertIn("_EXTRA", str(row["original"]))
        x = review(json.dumps(row["model"]).encode())["model"]
        out = ged(x)
        for s in ("Примерово", "Лист 25", "Книга", "10 MAY 1895"):
            self.assertIn(s, out)
        self.assertEqual(review(out.encode())["warnings"], [])
        self.assertIn("Лист 25", str(decode(SAMPLE)[0]))

    def test_dangling(self):
        self.assertTrue(
            review(SAMPLE.replace(b"2 SOUR @S@", b"2 SOUR @X@"))["warnings"]
        )

    def test_parents(self):
        raw = SAMPLE.replace(
            b"0 TRLR",
            b"0 @B@ INDI\n1 NAME B\n0 @F@ FAM\n1 WIFE @P@\n1 CHIL @B@\n0 TRLR",
        )
        obj = review(raw)["model"]
        self.assertEqual(1, len(review(ged(obj).encode())["model"]["relationships"]))
        obj["persons"].append(obj["persons"][0])
        with self.assertRaises(ValueError):
            validate(obj)
