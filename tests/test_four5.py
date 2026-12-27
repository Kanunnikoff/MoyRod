import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import trials as t, tempfile


class Exam(unittest.TestCase):
    def test_archive(self):
        with tempfile.TemporaryDirectory() as dst:
            out = Path(dst) / "blind"
            t.archive(out)
            for code in t.SUITE:
                self.assertNotIn(
                    "key", json.loads((out / code / "question.json").read_text())
                )
                self.assertTrue(list((out / code).glob("*.txt")))
            with self.assertRaises(FileExistsError):
                t.archive(out)

    def test_reasons(self):
        key, task = next(iter(t.SUITE.items()))
        row = dict(zip(t.KEYS, task["key"]))
        a = dict(revision=2, answers={key: row})
        row["quotes"] = {k: task["facts"][k] for k in row["support"]}
        row["reason"] = "x"
        self.assertIn("reason", t.assess(a)["errors"][key])
        row["reason"] = "Лист за июль недоступен"
        self.assertEqual(t.assess(a)["passed"], 1)
        row["quotes"][row["support"][0]] = "Поддельная выписка"
        self.assertIn("quotes", t.assess(a)["errors"][key])
