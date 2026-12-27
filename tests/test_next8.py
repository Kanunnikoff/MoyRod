import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
import international as mod


class Intro(unittest.TestCase):
    def test_pairs(self):
        for a in mod.LANG:
            for b in mod.LANG:
                self.assertIn(mod.LANG[b][-1], mod.card(a, b))
                self.assertEqual(len(mod.LANG[a]), len(mod.LANG["ru"]))

    def test_single(self):
        self.assertNotIn(mod.LANG["de"][0], mod.card("en"))
