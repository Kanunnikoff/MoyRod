import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
sys.path.insert(0, str(SKILL / "scripts"))
import collaborate as c
import project
import workspace
from book import read_project


class Family(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)
        self.p = self.d / "family"
        project.start(self.p, "Учебный корень")
        self.invite = c.invite(self.p, "P1", "Где стояла школа?", self.d / "one", "A")
        self.b, _ = read_project(self.p)
        self.r = c.answer(self.invite, "У реки", "Моя память", True)

    def test_numeric(self):
        c.text(c.readable("12345678901234567890"))
        with self.assertRaises(ValueError):
            c.text("123456789012")

    def test_minimal(self):
        self.assertEqual(set(self.invite), {"token", "question"})
        self.assertNotIn("корень", (self.d / "one").read_text())

    def test_no_consent(self):
        self.r["book"] = False
        with self.assertRaises(ValueError):
            c.collect(
                self.p,
                self.b,
                [self.r],
                {"C" + c.readable(c.digest(self.r)[:20]): "include"},
            )

    def test_two(self):
        other = c.invite(self.p, "P1", self.invite["question"], self.d / "second", "B")
        data, review = c.collect(
            self.p,
            self.b,
            [self.r, c.answer(other, "У леса", "Рассказ", True), self.r],
            {},
        )
        self.assertEqual(len(review["responses"]), 2)
        self.assertTrue(all(r["different"] for r in review["responses"].values()))
        self.assertEqual(data, self.b.d)

    def test_wrong_question(self):
        with self.assertRaises(ValueError):
            c.collect(self.p, self.b, [dict(self.r, question="Другая тема")], {})

    def test_repeat(self):
        f = self.d / "reply"
        c.create(f, self.r)
        workspace.begin(self.p)
        d = {"C" + c.readable(c.digest(self.r)[:20]): "include"}
        token = c.review(self.p, [f], d, None)["preview"]
        c.review(self.p, [f], d, token)
        b, _ = read_project(self.p, True)
        self.assertEqual(len(b.people["P1"]["facts"]), 1)
        self.assertEqual(c.collect(self.p, b, [self.r], d)[0], b.d)
        self.assertEqual(self.b.d["links"], b.d["links"])
