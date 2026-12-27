import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
from budget import evaluate, EXAMPLE, acceptance


class Spending(unittest.TestCase):
    def setUp(self):
        self.r = {"Q1": {"status": "предложена платная работа"}}

    def test_never_charge(self):
        row = evaluate(EXAMPLE, [], self.r, {"S1": {}})
        self.assertFalse(row["charges_authorized"])
        self.assertEqual(row["reasons"], [])
        for k, v in [
            ("amount", "1201"),
            ("pending", ["Q2"]),
            ("free", ["опись"]),
            ("evidence", []),
        ]:
            self.assertTrue(evaluate({**EXAMPLE, k: v}, [], self.r)["reasons"])

    def test_repeat(self):
        h = [
            dict(
                id="C1",
                requests=["Q1"],
                date="2020-01-01",
                amount="350",
                stage="оценка",
                currency="RUB",
                purpose="Лист",
            )
        ]
        self.assertTrue(evaluate(EXAMPLE, h, self.r)["reasons"])
        self.assertFalse(evaluate(dict(EXAMPLE, bill="C1"), h, self.r)["reasons"])

    def test_delivery(self):
        self.assertEqual(
            len(
                acceptance(["a", "b"], [dict(section="a", outcome="found", scope="1")])
            ),
            2,
        )
        self.assertEqual(
            acceptance(["a"], [dict(section="a", outcome="absent", scope="1-5")]), []
        )

    def test_reject(self):
        with self.assertRaises(ValueError):
            evaluate(dict(EXAMPLE, amount="NaN"))
