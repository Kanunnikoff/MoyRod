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

    def test_room_and_paid_are_deferred_even_with_time_to_spare(self):
        for access in ("room", "paid"):
            with self.subTest(access=access):
                self.q["options"][0]["access"] = access
                r = strategy.evaluate(self.book, {"A": self.q}, 600)
                for key in ("queue", "session"):
                    self.assertNotIn("A", [x["id"] for x in r[key]])
                deferred = [x for x in r["deferred"] if x["id"] == "A"]
                self.assertEqual([x["access"] for x in deferred], [access])

    def test_only_verified_remote_copy_reopens_case(self):
        case = next(
            h
            for h in self.book.study.raw["holdings"]
            if "Браки" in h["kinds"] and 1911 in h["years"]
        )
        copy = {"images": "yes", "access": "free", "opened": False}
        case.update(access="room", copies=[copy])

        def choices():
            return [
                option["access"]
                for q in strategy.template(self.book).values()
                for option in q["options"]
                if option["expected"] == case["title"]
            ]

        self.assertEqual(choices(), ["room"])
        copy["opened"] = True
        self.assertEqual(choices(), ["free"])
        copy["access"] = "account"
        self.assertEqual(choices(), ["account"])
        case.update(access="free", images="yes", opened=True)
        self.assertEqual(choices(), ["free"])

    def test_waiting_for_reply_keeps_other_free_questions_open(self):
        pending = dict(self.q, status="waiting", result="Ждём ответ архива")
        r = strategy.evaluate(self.book, {"A": pending, "B": self.q})
        queue = {x["id"] for x in r["queue"]}
        self.assertNotIn("A", queue)
        self.assertIn("B", queue)

    def test_template(self):
        r = strategy.evaluate(self.book, strategy.template(self.book))
        self.assertTrue(r["session"])
        self.assertEqual(r["queue"][0]["distance"], 0)
