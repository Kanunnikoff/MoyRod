import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import trials, tempfile


class Lines(unittest.TestCase):
    def test_lines(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "exam"
            trials.archive(root)
            self.assertGreater(len((root / "START.txt").read_text().splitlines()), 1)
            for f in root.glob("*/*.txt"):
                self.assertEqual(
                    f.read_text().strip(), trials.SUITE[f.parent.name]["facts"][f.stem]
                )
