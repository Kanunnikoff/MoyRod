import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import firststeps as f, tempfile
from unittest.mock import patch
from types import SimpleNamespace


class Lessons(unittest.TestCase):
    def test_course(self):
        tasks = list(f.chapters())
        self.assertEqual(len(tasks), 12)
        with tempfile.TemporaryDirectory() as d, patch("builtins.print"):
            out = Path(d) / "work.json"
            with patch(
                "builtins.input", side_effect=["0"] + [str(x[3]) for x in tasks[1:]]
            ):
                f.course(SimpleNamespace(lesson=None, retry=None, out=out))
            self.assertEqual(json.loads(out.read_text())["repeat"], [1])
            with patch("builtins.input", return_value=str(tasks[0][3])):
                f.course(
                    SimpleNamespace(lesson=None, retry=out, out=Path(d) / "next.json")
                )
            self.assertEqual(
                json.loads((Path(d) / "next.json").read_text())["passed"], 1
            )
