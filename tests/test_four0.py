import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import transfer as t, exchange

DATA = b"""0 HEAD
1 GEDC
2 VERS 7.0
0 @I1@ INDI
1 NAME A
1 FAMS @F@
0 @I2@ INDI
1 NAME B
1 FAMS @F@
0 @I3@ INDI
1 NAME C
1 FAMC @F@
2 PEDI ADOPTED
0 @F@ FAM
1 WIFE @I1@
1 HUSB @I2@
1 CHIL @I3@
1 _TEST OK
0 TRLR
"""


class Roles(unittest.TestCase):
    def test_round(self):
        obj = json.loads(json.dumps(t.review(DATA)["model"]))
        self.assertEqual(t.ged(obj).encode(), DATA)
        self.assertEqual(len(obj["relationships"]), 1)
        self.assertEqual(len(exchange.decode(DATA)[1]), 1)
        self.assertIn("PEDI", str(exchange.decode(DATA)[2]))
        obj["persons"][0]["names"] = []
        with self.assertRaises(ValueError):
            t.ged(obj)

    def test_wrong(self):
        for tag in (b"1 FAMS", b"1 FAMC @X@\n1 FAMS"):
            with self.assertRaises(ValueError):
                t.review(DATA.replace(b"1 FAMC", tag))

    def test_multiple(self):
        for role in (b"2 STAT DISPROVEN", b"1 ADOP\n2 FAMC @F@", b"2 PEDI FOSTER"):
            data = DATA.replace(b"2 PEDI ADOPTED", role)
            self.assertEqual(len(exchange.decode(data)[1]), 1)
            self.assertEqual(t.ged(t.review(data)["model"]).encode(), data)
