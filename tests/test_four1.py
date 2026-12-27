import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

from lookup import scan


class Variants(unittest.TestCase):
    def test_boundaries(self):
        data = "Ивановский\nИвановъ\nИвановой\nИван0в".encode()
        for mode, expected in [
            ("exact", ["exact"]),
            ("forms", ["exact", "form"]),
            ("ocr", ["exact", "form", "ocr"]),
        ]:
            self.assertEqual(
                [x["match"] for x in scan(data, ".txt", ["Иванов"], mode=mode)["hits"]],
                expected,
            )

    def test_context(self):
        raw = "Тула\nОбразцовского".encode()
        hits = scan(raw, ".txt", ["Образцовская"], "Тула", window=1)["hits"]
        self.assertEqual(hits[0]["span"], [1, 2])
        self.assertTrue(hits[0]["context_only"])
        with self.assertRaises(ValueError):
            scan(raw, ".csv", ["Образцовская"], window=1)
