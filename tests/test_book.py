"""Регрессионные проверки сборки без доступа к пользовательским данным и сайтам."""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

SKILL = Path(__file__).resolve().parents[1] / "skills" / "empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))
from book import Book, build
from project import start


class Tests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name) / "project"
        start(self.folder, "Я")
        self.data = json.loads(
            (SKILL / "assets/example.json").read_text(encoding="utf-8")
        )
        shutil.copy(SKILL / "assets/note.png", self.folder / "media/note.png")

    def save(self):
        (self.folder / "family.json").write_text(json.dumps(self.data), encoding="utf8")

    def failure(self):
        with self.assertRaises(ValueError):
            Book(self.folder, self.data).html()

    def test_protect_existing_project(self):
        with self.assertRaises(FileExistsError):
            start(self.folder, "Повтор")

    def test_generated_background(self):
        art = self.folder / "art"
        art.mkdir(exist_ok=True)
        shutil.copy(SKILL / "assets/oak.png", art / "tree.png")
        with self.assertRaises(ValueError):
            Book(self.folder, self.data).background()
        self.data["art_origin"] = "generated"
        self.assertTrue(
            Book(self.folder, self.data).background().startswith("data:image/")
        )

    def test_candidate(self):
        self.data["links"][0]["a"] = "K1"
        self.failure()

    def test_unverified(self):
        self.data["links"][0]["verified"] = False
        self.failure()

    def test_missing_evidence(self):
        self.data["people"][0]["facts"][0]["refs"] = ["Absent"]
        self.failure()

    def test_cycle(self):
        self.data["links"].append(
            {
                "a": "P1",
                "b": "P4",
                "kind": "parent",
                "verified": True,
                "method": "direct",
                "reason": "Учебная запись",
                "refs": ["S1"],
            }
        )
        self.failure()

    def test_privacy(self):
        for s in ["test@example.org", "+7 (000) 000-00-00", "https://example.org/"]:
            self.data["people"][0]["name"] = s
            self.failure()

    def test_review(self):
        self.data["media"][0]["cleared"] = False
        self.failure()

    def test_path(self):
        self.data["media"][0]["file"] = "../plan.csv"
        self.failure()

    def test_public_url(self):
        self.data["sources"][0]["url"] = "https://example.org/?token=dummy"
        self.failure()

    def test_full_release(self):
        browser_path = os.environ.get("BROWSER_PATH")
        with wave.open(str(self.folder / "media/example.wav"), "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            w.writeframes(bytes(1600))
        self.data["media"].append(
            {
                "title": "Тишина",
                "file": "example.wav",
                "refs": ["S2"],
                "cleared": True,
                "transcript": "Без речи",
            }
        )
        self.data["entries"][0]["text"] = (
            "<script>1</script> "
            + ("Текст в несколько страниц. " * 500)
            + "Конец документа."
        )
        # Несколько листов боковых ветвей и цепочка на двенадцать поколений.
        for i in range(10):
            k = f"N{i}"
            self.data["people"].append(
                {
                    "id": k,
                    "name": f"Ветвь {i}",
                    "status": "family",
                    "category": "record",
                    "refs": ["S1"],
                }
            )
            self.data["links"].append(
                {
                    "a": k,
                    "b": "P4" if not i else f"N{i - 1}",
                    "kind": "parent",
                    "verified": True,
                    "method": "direct",
                    "reason": "Учебная запись",
                    "refs": ["S1"],
                }
            )
        self.data["people"].append(
            {
                "id": "T1",
                "name": "Сестра",
                "status": "family",
                "category": "record",
                "refs": ["S1"],
            }
        )
        self.data["links"].append(
            {
                "a": "P1",
                "b": "T1",
                "kind": "sibling",
                "verified": True,
                "method": "direct",
                "reason": "Учебная запись",
                "refs": ["S1"],
            }
        )
        self.save()
        build(self.folder, browser_path)
        htm = self.folder / "book.htm"
        pdf = self.folder / "book.pdf"
        html = htm.read_text(encoding="utf8")
        self.assertIn("data:audio/wav;base64,", html)
        self.assertIn("&lt;script&gt;", html)
        doc = PdfReader(io.BytesIO(pdf.read_bytes()))
        self.assertIn("material-2.wav", doc.attachments)
        self.assertEqual(
            doc.attachments["material-2.wav"][0],
            bytes((self.folder / "media/example.wav").read_bytes()),
        )
        self.assertGreaterEqual(len(doc.pages[0]["/Annots"]), 10)
        self.assertIn("Конец документа.", " ".join(p.extract_text() for p in doc.pages))
        self.assertNotIn("Ветрова Нина П. (?)", doc.pages[0].extract_text())
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=browser_path)
            page = browser.new_page(
                offline=True, viewport={"width": 390, "height": 844}
            )
            page.goto(htm.as_uri())
            self.assertEqual(page.evaluate("audit()"), [])
            self.assertEqual(page.locator(".tree").first.locator(".dash").count(), 2)
            self.assertEqual(page.locator(".tree").first.locator(".direct").count(), 6)
            self.assertEqual(page.locator('.card[href="#person-K1"]').count(), 0)
            page.locator("#zoom").click()
            page.locator(".card.root").first.click()
            self.assertTrue(page.url.endswith("#person-P1"))
            page.locator(".spot").nth(2).click()
            self.assertIn("Ветрова", page.locator(".reading.active").inner_text())
            self.assertTrue(
                page.evaluate("""() => {
                const rect=s=>document.querySelector(s).getBoundingClientRect();
                return rect('aside').bottom<=rect('.open-sheet').top &&
                  rect('.viewer').bottom<=rect('.reading.active .jump').top
            }""")
            )
            page.locator(".jump").nth(1).click()
            self.assertEqual(
                page.locator(".spot").nth(1).get_attribute("aria-pressed"), "true"
            )
            page.locator(".controls select").select_option(index=3)
            self.assertEqual(
                page.locator(".plate img").evaluate("node=>node.style.filter"),
                "invert(1)",
            )
            page.locator(".controls input").fill("2")
            self.assertEqual(
                page.locator(".plate").evaluate("node=>node.style.width"), "200%"
            )
            page.locator(".open-sheet").click()
            self.assertTrue(page.locator("dialog").is_visible())
            browser.close()
        before = pdf.read_bytes()
        self.data["links"][0]["verified"] = False
        self.save()
        with self.assertRaises(ValueError):
            build(self.folder, browser_path)
        self.assertEqual(before, pdf.read_bytes())
        for path in (self.folder / "history").glob("*.zip"):
            with ZipFile(path) as z:
                self.assertIsNone(z.testzip())


if __name__ == "__main__":
    unittest.main()
