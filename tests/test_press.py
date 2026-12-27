"""Испытания библиотеки на вымышленных изданиях. Сеть не используется."""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright
from pypdf import PdfWriter

SKILL = Path(__file__).resolve().parents[1] / "skills/empire-ussr-genealogy"
ASSETS = SKILL / "assets"
sys.path.insert(0, str(SKILL / "scripts"))

import press
import press_library as lib
import press_pages as pages
import press_research as studies
from book import Book, read_project
from plates import read, write
from workspace import preserve

ISSUE = {
    "id": "G1",
    "title": "Вестник",
    "year": 1938,
    "number": "1",
    "source": "Полосы 1 и 2",
    "files": ["issue.txt"],
}
NEWSPAPER = "Учительница Н. П. Вѣтро-\nва провела урок.\fВетрона получила грамоту."


class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def file(self, name, body):
        path = self.dir / name
        path.write_text(body, encoding="utf8")
        return path


class Index(Local):
    def setUp(self):
        super().setUp()
        self.src = self.file("issue.txt", NEWSPAPER)
        self.manifest = self.dir / "index.json"
        write(self.manifest, [ISSUE])
        with lib.library(self.dir) as db:
            lib.ingest(db, self.manifest)

    def test_phrase(self):
        with lib.library(self.dir) as db:
            row = lib.search(db, "Н.П. Ветрова")["candidates"][0]
            self.assertEqual((row["position"], row["source"]), (1, ISSUE["source"]))
            self.assertEqual(lib.search(db, "Ветрова")["searched"], 2)
            self.assertEqual(lib.report(db)["years"][0]["reviewed"], 0)

    def test_fuzzy(self):
        with lib.library(self.dir) as db:
            hits = lib.search(db, "Ветрова", 1)["candidates"]
            self.assertEqual(len(hits), 2)
            self.assertEqual(hits[1]["variants"][0]["distance"], 1)
            self.assertEqual(lib.distance("стародубцев", "стародубцсв", 1), 1)
            self.assertTrue(lib.distance("воронов", "ветрова", 1) > 1)

    def test_context(self):
        with lib.library(self.dir) as db:
            hits = lib.search(db, "Ветрова", 1, ["урок"])["candidates"]
            self.assertEqual(hits[0]["clues"], ["урок"])
            self.assertFalse(hits[1]["clues"])

    def test_no_query_syntax(self):
        with lib.library(self.dir) as db:
            for q in ("*", ":", '" "'):
                with self.assertRaises(ValueError):
                    lib.search(db, q)
            self.assertEqual(lib.search(db, 'OR "ветрова" **')["candidates"], [])

    def test_reindex(self):
        with lib.library(self.dir) as db:
            self.assertTrue(lib.ingest(db, self.manifest)[0]["repeat"])
            self.src.write_text("Заменена", encoding="utf8")
            with self.assertRaises(ValueError):
                lib.ingest(db, self.manifest)
            self.assertEqual(lib.page(db, "G1", 2)["literal"], NEWSPAPER.split("\f")[1])

    def test_conflicting_source_rolls_back(self):
        write(
            self.manifest,
            [{**ISSUE, "id": "X1", "number": "7"}, {**ISSUE, "files": ["lost.txt"]}],
        )
        with self.assertRaises(ValueError), lib.library(self.dir) as db:
            lib.ingest(db, self.manifest)
        with lib.library(self.dir) as db:
            self.assertEqual(len(lib.report(db)["issues"]), 1)

    def test_correction(self):
        with lib.library(self.dir) as db:
            lib.search(db, "Ветрова")
            corrected = lib.review(
                db,
                "G1",
                2,
                "сверено",
                "Сравнили со снимком",
                "Ветрова получила грамоту.",
            )
            self.assertIn("Ветрона", corrected["literal"])
            self.assertEqual(len(corrected["edits"]), 1)
            self.assertEqual(lib.report(db)["queue"][0]["pages"], {"G1": [2]})
            results = lib.search(db, "Ветрова")["candidates"]
            # При равной точности совпадения сверенная полоса идёт первой.
            self.assertEqual([row["position"] for row in results], [2, 1])
            layers = {row["position"]: row["variants"][0]["layers"] for row in results}
            self.assertEqual(layers, {1: ["исходный"], 2: ["исправленный"]})
            self.assertEqual(lib.report(db)["queue"], [])
            self.assertEqual(lib.search(db, "Ветрона")["candidates"][0]["position"], 2)
            self.assertEqual(lib.report(db)["years"][0]["matched_pages"], 2)
            lib.review(db, "G1", 1, "сверено", "Вручную")
            self.assertEqual(lib.report(db)["years"][0]["reviewed"], 1)

    def test_later_issues(self):
        with lib.library(self.dir) as db:
            lib.search(db, "Ветрова")
            write(
                self.manifest,
                [
                    {
                        **ISSUE,
                        "id": "G2",
                        "number": "2",
                        "files": [],
                        "missing": "Нет в описи",
                    }
                ],
            )
            lib.ingest(db, self.manifest)
            before = lib.report(db, ["Соколова"])
            self.assertEqual(before["years"][0]["missing"], 1)
            self.assertEqual(before["queue"][0]["term"], "соколова")
            write(self.manifest, [{**ISSUE, "id": "G2", "number": "2", "expected": 4}])
            lib.ingest(db, self.manifest)
            after = lib.report(db)
            self.assertEqual(after["queue"][0]["pages"], {"G2": [1, 2]})
            self.assertEqual(after["issues"][1]["gap"], 2)
            self.assertEqual(after["years"][0]["missing"], 0)

    def test_no_text(self):
        Image.new("RGB", (200, 120), "white").save(self.dir / "scan.png")
        write(
            self.manifest, [{**ISSUE, "id": "G2", "number": "2", "files": ["scan.png"]}]
        )
        with lib.library(self.dir) as db:
            lib.ingest(db, self.manifest)
            self.assertEqual(lib.search(db, "Соколов")["without_text"], 1)
            self.assertEqual(lib.report(db)["queue"][0]["pages"], {"G2": [1]})

    def test_safety(self):
        with lib.library(self.dir) as db:
            for name in ["../issue.txt", "/etc/passwd", "issue.exe"]:
                write(self.manifest, [{**ISSUE, "files": [name]}])
                with self.assertRaises(ValueError):
                    lib.ingest(db, self.manifest)

    def test_leads(self):
        with lib.library(self.dir) as db:
            clue = studies.leads(lib.page(db, "G1", 1))[0]
            self.assertEqual(clue["possible"]["ФИО"], ["Н. П. Вѣтрова"])
            self.assertEqual(clue["last_line"], 2)
            self.assertEqual(clue["fragment"], NEWSPAPER.split("\f")[0])
            self.assertEqual(clue["possible"]["профессия"], ["Учителя"])


class Formats(Local):
    def test_html(self):
        page = self.file(
            "page.html",
            "<head><title>Нет</title></head><script>Нет</script><b>Ветрова</b><img alt='школа'>",
        )
        self.assertEqual(next(pages.extract(page, {}))[1], "Ветрова школа")

    def test_docx(self):
        path = self.dir / "book.docx"
        with ZipFile(path, "w") as z:
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Лавка</w:t></w:r></w:p></w:body></w:document>',
            )
        self.assertEqual(next(pages.extract(path, {}))[1], "Лавка")

    def epub(self, ref="02.xhtml"):
        path = self.dir / "book.epub"
        with ZipFile(path, "w") as z:
            z.writestr(
                "META-INF/container.xml",
                '<container><rootfiles><rootfile full-path="O/item.opf"/></rootfiles></container>',
            )
            z.writestr(
                "O/item.opf",
                f'<package><manifest><item id="a" href="01.xhtml"/><item id="b" href="{ref}"/></manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>',
            )
            z.writestr("O/01.xhtml", "<p>А</p>")
            z.writestr("O/02.xhtml", "<p>Б</p>")
        return path

    def test_epub_order(self):
        self.assertEqual([v for _, v, _ in pages.extract(self.epub(), {})], ["Б", "А"])

    def test_epub_paths(self):
        with self.assertRaises(ValueError):
            list(pages.extract(self.epub("../../out"), {}))

    def test_pdf(self):
        path = self.dir / "news.pdf"
        pdf = PdfWriter()
        pdf.add_blank_page(width=100, height=200)
        pdf.write(path)
        self.assertEqual(list(pages.extract(path, {})), [("1", "", [])])

    def test_multiple_frames(self):
        path = self.dir / "many.tiff"
        Image.new("RGB", (120, 112), "white").save(
            path, save_all=True, append_images=[Image.new("RGB", (120, 92), "white")]
        )
        parts = list(pages.extract(path, {"columns": 2}))
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[1][2][1]["box"], [0.5, 0, 0.5, 1])

    def test_bad_layout(self):
        with self.assertRaises(ValueError):
            pages.newspaper(
                Image.new("RGB", (30, 40)),
                {"layout": {"1": [{"box": [0, 0, 1, 2]}]}},
                1,
                None,
                "rus",
            )

    @unittest.skipUnless(os.getenv("TESSDATA_TEST"), "Нет модели rus")
    def test_columns(self):
        layout = {
            "1": [{"box": [0.03, 0.49, 0.46, 0.4]}, {"box": [0.52, 0.49, 0.45, 0.4]}]
        }
        _, text, blocks = next(
            pages.extract(
                ASSETS / "press-note.png",
                {"layout": layout},
                Path(os.environ["TESSDATA_TEST"]),
            )
        )
        self.assertIn("Ветрова", text)
        self.assertIn("дождь", text)
        self.assertLess(blocks[0]["lines"][0]["original"][0], 0.5)
        self.assertGreater(blocks[1]["lines"][0]["original"][0], 0.5)

    @unittest.skipUnless(
        all(shutil.which(s) for s in ("c44", "ddjvu", "djvused", "djvutxt")),
        "Нет DjVuLibre",
    )
    def test_djvu(self):
        raw = self.dir / "paper.ppm"
        dest = self.dir / "paper.djvu"
        Image.new("RGB", (130, 112), "white").save(raw)
        subprocess.run(["c44", str(raw), str(dest)], check=True)
        self.assertEqual(next(pages.extract(dest, {}))[1], "")
        self.assertGreater(pages.raster(dest, 1).width, 100)
        text = self.file("words.txt", '(page 0 0 130 112 (line 0 1 120 90 "Gazette"))')
        subprocess.run(
            ["djvused", str(dest), "-e", f"select 1; set-txt {text}; save"], check=True
        )
        self.assertIn("Gazette", next(pages.extract(dest, {}))[1])


class Research(unittest.TestCase):
    def test_professions(self):
        self.assertGreaterEqual(len(studies.JOBS), 20)
        self.assertGreaterEqual(len(studies.GUIDES), 12)
        self.assertGreaterEqual(len(studies.LIBRARIES), 30)
        for key in (
            "учитель",
            "машинист",
            "председатель колхоза",
            "мельник",
            "врач",
            "фронтовик",
            "фельдшер",
        ):
            self.assertTrue(studies.jobs(key)[0]["request"])
        for row in studies.JOBS:
            self.assertEqual(len(row), 7)

    def test_titles(self):
        items = read(ASSETS / "editions.json")
        profile = studies.profile(read(ASSETS / "example.json"), "P3")
        r = studies.plan(
            profile,
            {"years": [1938, 1941], "places": ["Речная Слобода"], "job": "учитель"},
            items,
        )
        self.assertEqual(len(r["editions"]), 1)
        self.assertEqual(r["editions"][0]["priority"], 1)
        self.assertEqual(r["editions"][0]["related"][0]["id"], "NewsA")
        self.assertIn("Н. П. Ветрова", r["queries"]["инициалы"])
        self.assertIn("Соколовой", r["queries"]["склонения"])
        self.assertIn("учитель Ветрова", r["queries"]["контекст"])

    def test_missing_title(self):
        with self.assertRaises(ValueError):
            studies.title_plan(read(ASSETS / "editions.json")[:1], [], "", [])

    def test_real_titles(self):
        titles = read(ASSETS / "press-titles.json")
        profile = {
            "name": "Иванова Анна",
            "context": "учительница",
            "born": "1900",
            "died": "1970",
        }
        r = studies.plan(profile, {"years": [1934, 1934]}, titles)
        self.assertEqual([x["edition"]["id"] for x in r["editions"]], ["Teacher2"])
        r = studies.plan(profile, {}, titles)
        self.assertEqual(r["years"], [1900, 1970])
        self.assertEqual(
            studies.named("Учительница Нина Ветрова открыла урок."), ["Нина Ветрова"]
        )

    def test_identity(self):
        r = studies.compare(
            {"born": 1900, "name": "Нина"}, {"name": "Н.", "age": 20, "year": 1938}
        )
        self.assertEqual(r["identity"], "не установлена")
        self.assertEqual(r["comparison"][1]["result"], "только инициал")
        self.assertEqual(r["comparison"][-1]["result"], "расхождение")

    def test_book(self):
        result = press.bibliography(
            {"title": "Летопись школы", "year": 1974, "topic": "Выпуск"}
        )
        self.assertEqual(len(result["catalogues"]), 4)
        self.assertIn("Выпуск", result["draft"])

    def test_observation(self):
        line = (
            "В 1938 году учительница Ветрова Н. П. получила награду. На снимке коллеги."
        )
        result = studies.leads(
            {"literal": line, "position": 3, "source": "Книга", "issue": "A"}
        )[0]
        self.assertTrue(result["review"])
        self.assertEqual(result["possible"]["ФИО"], ["Ветрова Н. П."])
        self.assertTrue(
            {"фотография", "коллеги", "профессия", "награда", "дата"}
            <= result["possible"].keys()
        )


class Edition(Local):
    def setUp(self):
        super().setUp()
        self.folder = self.dir / "study"
        with redirect_stdout(io.StringIO()):
            press.demo(self.folder)
        self.data = read(self.folder / "family.json")
        self.rows = self.data["research"]["press"]

    def test_privacy(self):
        self.rows[0]["cleared"] = False
        with self.assertRaises(ValueError):
            Book(self.folder, self.data).html()

    def test_unknown_source(self):
        self.rows[-1]["refs"] = ["Unknown"]
        with self.assertRaises(ValueError):
            Book(self.folder, self.data)

    def test_continuation(self):
        self.rows[1]["following"] = "R1"
        with self.assertRaises(ValueError):
            Book(self.folder, self.data)

    def test_ownership(self):
        rec = self.rows[5]["history"][1]
        rec.update(role="собственность", basis="Упоминание в газете")
        with self.assertRaises(ValueError):
            Book(self.folder, self.data)
        rec.update(explicit=True, basis="Учебный акт о праве собственности")
        self.assertIn("Учебный акт", Book(self.folder, self.data).html())

    def test_history_preserved(self):
        new = deepcopy(self.data)
        new["research"]["press"].pop()
        with self.assertRaises(ValueError):
            preserve(self.data, new)

    def test_family_terms(self):
        self.assertIn("Ясенева", press.family_terms(self.folder))

    def test_web(self):
        case = self.dir / "book.htm"
        case.write_text(read_project(self.folder)[0].html(), encoding="utf8")
        with sync_playwright() as engine:
            browser = engine.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            page = browser.new_page(offline=True)
            page.goto(case.as_uri())
            self.assertEqual(page.evaluate("audit()"), [])
            page.select_option("#press-topic", "Имущество и хозяйство")
            self.assertEqual(page.locator(".press-row:visible").count(), 1)
            page.emulate_media(media="print")
            self.assertEqual(page.locator(".press-row:visible").count(), 8)
            page.emulate_media(media="screen")
            page.click("#press-clear")
            page.fill("#press-find", "ветрова")
            self.assertTrue(page.locator("#press-R1").is_visible())
            page.set_viewport_size({"width": 390, "height": 820})
            page.locator("#press-R1 img").click()
            self.assertTrue(page.locator("dialog").is_visible())
            page.keyboard.press("Escape")
            page.select_option("#press-who", "P6")
            page.click('.press-ref a[href="#press-R1"]')
            self.assertTrue(page.locator("#press-R1").is_visible())
            self.assertTrue(
                page.evaluate(
                    "document.getElementById('press').scrollWidth <= innerWidth"
                )
            )
            self.assertEqual(page.locator("#press a[href^='https:']").count(), 0)
            browser.close()
