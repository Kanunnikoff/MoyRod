import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
sys.path.insert(0, str(SKILL / "scripts"))
import parish
import strategy
from book import read_project


class Queue(unittest.TestCase):
    def setUp(self):
        w = tempfile.TemporaryDirectory()
        self.addCleanup(w.cleanup)
        p = Path(w.name) / "demo"
        parish.demo(p)
        self.book, _ = read_project(p)
        self.q = {
            "person": "P1",
            "question": "Кто свидетель?",
            "options": [
                {
                    "source": "Акт",
                    "access": "free",
                    "type": "direct",
                    "expected": "Имена",
                    "step": "Сверить лист",
                    "minutes": 8,
                    "origin": "Orig",
                }
            ],
        }

    def test_budget(self):
        self.q["options"].append(dict(self.q["options"][0], source="Копия"))
        r = strategy.evaluate(self.book, {"A": self.q}, 16)
        self.assertEqual([x["id"] for x in r["session"]], ["A"])
        self.assertEqual(r["remaining"], 8)

    def test_cycle(self):
        with self.assertRaises(ValueError):
            strategy.evaluate(self.book, {"A": dict(self.q, requires=["A"])})

    def test_dependency(self):
        t = {
            "A": dict(self.q, status="negative", result="Пусто"),
            "B": dict(self.q, requires=["A"]),
        }
        r = strategy.evaluate(self.book, t)
        self.assertTrue(any(x["waiting"] == ["A"] for x in r["deferred"]))
        t["A"]["status"] = "done"
        self.assertIn(
            "B", [x["id"] for x in strategy.evaluate(self.book, t)["session"]]
        )

    def test_paid(self):
        self.q["options"][0]["access"] = "paid"
        r = strategy.evaluate(self.book, {"A": self.q})
        self.assertNotIn("A", [x["id"] for x in r["queue"]])

    def test_template(self):
        r = strategy.evaluate(self.book, strategy.template(self.book))
        self.assertTrue(r["session"])
        self.assertEqual(r["queue"][0]["distance"], 0)
