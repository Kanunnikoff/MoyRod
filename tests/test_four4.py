import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import tempfile, proofdesk, parish
from PIL import Image


class Proof(unittest.TestCase):
    def test_material(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "project"
            parish.demo(root)
            book, _ = proofdesk.read_project(root)
            ref = book.d["links"][0]["refs"][0]
            (root / "media").mkdir(exist_ok=True)
            path = root / "media" / "page.png"
            Image.new("RGB", (60, 40), "red").save(path)
            book.d["media"] = [
                dict(
                    file="page.png",
                    title="Пример",
                    transcript="Текст",
                    refs=[ref],
                    cleared=True,
                )
            ]
            notes = [dict(source=ref, side="против", quote="</script>")]
            first = proofdesk.packet(book, annotations=notes)
            self.assertEqual(len(first["images"]), 1)
            self.assertEqual(len(first["cards"][0]["materials"]), 2)
            self.assertNotIn('"</script>"', proofdesk.render(first))
            Image.new("RGB", (60, 40), "green").save(path)
            self.assertNotEqual(
                first["cards"][0]["key"],
                proofdesk.packet(book, annotations=notes)["cards"][0]["key"],
            )
            book.d["media"][0]["cleared"] = False
            self.assertFalse(proofdesk.packet(book)["images"])
