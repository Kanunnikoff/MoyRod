import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import gazetteer as g


class Places(unittest.TestCase):
    def test_date(self):
        for term, year, first in [
            ("Витебск", 1800, "Белорусская"),
            ("Витебск", 1943, "Витебская область"),
            ("Пселец", 1877, "Обоянский"),
            ("Ленинград", 1916, "Петроград"),
        ]:
            self.assertTrue(g.search(term, year, "birth")[0]["area"].startswith(first))

    def test_collision(self):
        sites = [
            dict(
                id=i,
                name="Образцово",
                history=[{"name": "Бор", "from": 1900, "to": 1912}],
            )
            for i in ("A", "B")
        ]
        self.assertEqual(
            [
                r["place"]
                for r in g.search("Бор", 1901, "birth", sites)
                if r["rank"] == 6
            ],
            ["A", "B"],
        )
        self.assertFalse(
            any(r["rank"] == 6 for r in g.search("Бор", 1921, "birth", sites))
        )
