import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
sys.path.insert(0, str(SKILL / "scripts"))
import exchange as e
import parish
import project
import workspace
from book import read_project
from population_export import gedcom

RAW = """0 HEAD
1 GEDC
2 VERS 5.5.1
0 @I1@ INDI
1 NAME Ира /Ветрова/
1 BIRT
2 DATE 19 JUN 1940
0 @I2@ INDI
1 NAME Ян /Ветров/
1 BIRT
2 DATE ABT 1910
0 @F1@ FAM
1 HUSB @I2@
1 CHIL @I1@
0 TRLR
""".encode()


class Exchange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "family"
        project.start(self.p, "Ветрова Ира")
        self.f = self.p.parent / "from.ged"
        self.f.write_bytes(RAW)
        self.c = {"map": {"I1": "P1", "I2": "new"}}

    def test_legacy(self):
        a, b, w = e.decode(RAW.decode().encode("cp1251"), "cp1251")
        self.assertEqual(a["I1"]["born"], "1940-06-19")
        self.assertNotIn("born", a["I2"])
        self.assertEqual(b, [["I2", "I1", "parent"]])
        self.assertTrue(w)

    def test_cycle_and_duplicates(self):
        for bad in (
            RAW.replace(b"I2", b"I1"),
            RAW.replace(b"1 NAME", b"5 NAME"),
            RAW.replace(b"@I1@\n0 TRLR", b"@I9@\n0 TRLR"),
        ):
            with self.assertRaises(ValueError):
                e.decode(bad)

    def test_safe_merge(self):
        before = (self.p / "family.json").read_bytes()
        preview = e.run(self.p, self.f, self.c, "utf-8-sig", None)
        self.assertEqual(preview["matches"]["I1"][0]["id"], "P1")
        workspace.begin(self.p)
        with self.assertRaises(ValueError):
            e.run(self.p, self.f, self.c, "utf-8-sig", "stale")
        e.run(self.p, self.f, self.c, "utf-8-sig", preview["preview"])
        b, _ = read_project(self.p, True)
        self.assertEqual(len(b.people), 2)
        self.assertEqual(b.order, ["P1"])
        self.assertEqual(e.merge(b.d, RAW, self.c)[0], b.d)
        self.assertEqual((self.p / "family.json").read_bytes(), before)
        self.assertEqual(next((self.p / "originals").glob("*.ged")).read_bytes(), RAW)

    def test_proof(self):
        base = e.read(self.p / "family.json")
        self.c["proofs"] = [
            {
                "edge": ["I2", "I1", "parent"],
                "method": "direct",
                "refs": ["S1"],
                "reason": "Пример",
            }
        ]
        with self.assertRaises(ValueError):
            e.merge(base, RAW, self.c)
        base["sources"][0]["kind"] = "record"
        base["people"][0]["category"] = "record"
        data, _ = e.merge(base, RAW, self.c)
        self.assertEqual(len(e.Book(self.p, data).order), 2)

    def test_roundtrip(self):
        d = self.p.parent / "demo"
        parish.demo(d)
        b, _ = read_project(d)
        raw = gedcom(b, e.read(d / "selection.json")).encode()
        a, r, _ = e.decode(raw)
        self.assertEqual(len(a), 4)
        self.assertIn(["I3", "I1", "parent"], r)
        path = d / "data.ged"
        path.write_bytes(raw)
        self.assertFalse(e.run(d, path, {}, "utf-8-sig", None)["changed"])
