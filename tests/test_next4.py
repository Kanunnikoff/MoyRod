import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
import trials


class Behavior(unittest.TestCase):
    def test_private(self):
        for task in trials.issue()["tasks"].values():
            self.assertNotIn("key", task)

    def test_missing(self):
        self.assertEqual(trials.assess({"revision": 1, "answers": {}})["passed"], 0)

    def test_case(self):
        answer = {
            "decision": "неясно",
            "support": ["b", "a"],
            "gaps": ["x"],
            "step": "b",
            "reason": "Нужен отсутствующий лист",
        }
        data = {"revision": 1, "answers": {"F01": answer}}
        self.assertEqual(1, trials.assess(data)["passed"])
        answer["support"].append("выдумано")
        self.assertEqual(0, trials.assess(data)["passed"])

    def test_sanity(self):
        for task in trials.SUITE.values():
            dec, src, gaps, step = task["key"]
            self.assertTrue(
                set(src) <= task["facts"].keys()
                and set(gaps) <= task["gaps"].keys()
                and step in task["steps"]
            )
