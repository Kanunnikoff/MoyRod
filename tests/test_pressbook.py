import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
sys.path.insert(0, str(SKILL / "scripts"))

from io import BytesIO

from pressbook import MM, SIZES, compose, jacket, press
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import DecodedStreamObject, NameObject


class PrintTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dest = Path(t.name) / "result"
        writer = PdfWriter()
        for _ in range(3):
            p = writer.add_blank_page(width=300, height=200)
            stream = DecodedStreamObject()
            stream.set_data(b"0 0 50 20 re f")
            p[NameObject("/Contents")] = stream
        writer.add_annotation(
            page_number=0,
            annotation=Link(rect=(1, 1, 9, 9), url="https://example.org/"),
        )
        data = BytesIO()
        writer.write(data)
        self.report = compose(data.getvalue(), self.dest, (300, 240), 3, 16, 10, 4)
        self.pages = PdfReader(self.dest, strict=True).pages

    def test_size(self):
        self.assertEqual(
            (3, 4, 1), tuple(self.report[k] for k in ("pages", "printed", "added"))
        )
        for p in self.pages:
            self.assertAlmostEqual(float(p.trimbox.width) / MM, 300, places=4)
            self.assertAlmostEqual(float(p.bleedbox.height) / MM, 246, places=4)

    def test_gutter(self):
        def start(p):
            return next(
                float(v[4]) for v, op in p.get_contents().operations if op == b"cm"
            )

        self.assertAlmostEqual(
            (start(self.pages[0]) - start(self.pages[1])) / MM, 6, places=4
        )
        self.assertFalse(self.pages[0].get("/Annots"))

    def test_cover(self):
        h = jacket("<x>", "a & b", "wine", SIZES["album"], 3, 11, "data:,")
        self.assertIn("617mm", h)
        self.assertIn("&lt;x&gt;", h)
        self.assertIn("a &amp; b", h)

    def test_bounds(self):
        with self.assertRaises(ValueError):
            press(self.dest.parent, self.dest.parent / "tmp", spine=-1)
        with self.assertRaises(ValueError):
            press(self.dest.parent, self.dest)
        self.assertEqual(len(self.pages), 4)
