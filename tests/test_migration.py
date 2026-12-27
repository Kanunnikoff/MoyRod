"""Личные отметки, неопределённость, разлука и границы передачи данных."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from playwright.sync_api import expect, sync_playwright

SKILL = Path(__file__).resolve().parents[1] / "skills/empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))

import borders
import geo_export
import geography
import journeys
import migration
import workspace
from book import read_project, text
from plates import read, write


class Search(unittest.TestCase):
    def test_languages(self):
        self.assertEqual(set(borders.WORDS), set(borders.RULES))
        self.assertGreaterEqual(len(borders.RULES), 13)
        for lang in borders.RULES:
            request = borders.letter(lang, "X-1925")
            self.assertIn("X-1925", request["text"])
            self.assertIn(borders.WORDS[lang]["request"], request["text"])
            variants = borders.forms("Ветрова Нина Павловна", lang, ["Донская Нина"])
            for pair in ("Нина Ветрова", "Нина П. Ветрова", "Донская Нина", "Ветров"):
                self.assertIn(borders.variant(pair, lang), variants)
            q = borders.queries("Ветрова Нина", lang, "canada", "Port", "1928")
            self.assertTrue(any("Port 1928" in x for x in q["queries"]))
            self.assertTrue(any("Form 30A" in x for x in q["queries"]))

    def test_directory(self):
        self.assertGreaterEqual(len(borders.SOURCES), 35)
        for src in borders.SOURCES.values():
            self.assertTrue(src["url"].startswith("https://"))
            self.assertTrue(
                all(
                    src[k]
                    for k in (
                        "title",
                        "region",
                        "access",
                        "years",
                        "terms",
                        "languages",
                    )
                )
            )

    def test_reverse(self):
        self.assertIn("Ветрова", borders.reverse("Wetrowa", "de"))
        self.assertIn("Ветрова", borders.reverse("Vetrova", "en"))
        self.assertLessEqual(len(borders.reverse("sch" * 70, "de")), 16)
        with self.assertRaises(ValueError):
            borders.reverse("Анна", "ru")

    def test_compare(self):
        a = {
            "name": "Ветрова Нина Павловна",
            "aliases": ["Соколова Нина"],
            "born": "1912",
            "place": "Липовый Лог",
            "relatives": ["Павел"],
        }
        b = {
            "name": "Nina Sokolova",
            "born": "1912-04",
            "place": "Lipovyy Log",
            "relatives": ["Pavel"],
        }
        result = borders.compare_records(a, b, "en")["fields"]
        for k in ("name", "born", "place", "relatives"):
            self.assertEqual(result[k], "есть пересечение")
        self.assertEqual(result["died"], "нет данных")
        b.update(born="1913", name="Nina Belova")
        for k in ("name", "born"):
            self.assertIn(
                "расхождение", borders.compare_records(a, b, "en")["fields"][k]
            )


class Journey(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "demo"
        migration.demo(self.root)
        self.book, _ = read_project(self.root)
        self.data = self.book.journal
        self.marks = self.data["marks"]
        self.moves = self.data["moves"]
        self.file = self.root / journeys.FILE

    def validate(self):
        journeys.validate(self.data, self.book, text)

    def report(self):
        return journeys.analyze(self.data, self.book)

    def test_time(self):
        report = self.report()
        gap = next(x for x in report["intervals"] if x["a"] == "T6")
        self.assertEqual((gap["from"], gap["to"]), ("1941-07-01", "1941-08-31"))
        self.assertEqual(gap["independent"], 1)
        self.assertEqual(gap["km"], 44.62)
        self.assertEqual(report["last"]["P3"], ["event/E4"])
        self.assertNotIn("P8", report["last"])
        self.assertTrue(report["gaps"][0]["recheck"])
        self.assertTrue(report["signals"])

    def test_calendars(self):
        self.marks[0].update(date="1913-12-25", calendar="julian", dual="1914-01-07")
        self.validate()
        self.assertEqual(self.report()["moves"][0]["from"], "1914-01-07")
        self.marks[0]["dual"] = "1914-01-08"
        with self.assertRaises(ValueError):
            self.validate()

    def test_overlap(self):
        a = dict(self.marks[2], id="A", date="1929-05-03", place="L1")
        b = dict(a, id="B", place="L2")
        self.marks.extend([a, b])
        self.validate()
        report = self.report()
        self.assertTrue(any("один день" in i["reason"] for i in report["issues"]))
        self.assertFalse(
            any(i["a"] == "A" and i["b"] == "B" for i in report["intervals"])
        )
        self.assertEqual(set(report["last"]["P2"]), {"T3", "A", "B"})

    def test_person(self):
        for k, v in [
            ("person", "P1"),
            ("presence", False),
            ("date", "1912"),
            ("date", "1913"),
            ("place", "L4"),
            ("role", "registered"),
        ]:
            with self.subTest(field=k, value=v):
                original = self.marks[1].copy()
                self.marks[1][k] = v
                with self.assertRaises(ValueError):
                    self.validate()
                self.marks[1] = original

    def test_hypothesis(self):
        self.moves[6].update(category="record")
        with self.assertRaises(ValueError):
            self.validate()
        self.moves[6].update(category="lead")
        del self.moves[6]["verify"]
        with self.assertRaises(ValueError):
            self.validate()

    def test_family_lists(self):
        result = journeys.compare(self.report(), "Выезд", "Прибытие")
        self.assertEqual(result["both"], ["P1", "P3"])
        self.assertEqual(result["only_first"], ["P8"])
        self.assertFalse(result["only_second"])
        self.assertNotIn("P8", [x["person"] for x in self.report()["intervals"]])

    def test_candidates(self):
        rows = journeys.missing(self.report(), self.book, 1970)
        self.assertEqual({x["person"] for x in rows}, {"P1", "P2", "P3"})
        self.assertEqual(len(rows), 3)
        self.assertFalse(journeys.missing(self.report(), self.book, 2020))
        self.assertTrue(all(len(r["options"]) >= 2 for r in rows))

    def test_toponym(self):
        place = geography.candidates(self.book.study.places, 1910, ["Малые Липы"])[0]
        self.assertEqual(place["place"], "L1")
        self.assertIn("Малые Липы", place["matched"])

    def test_private(self):
        self.marks[0]["include"] = False
        with self.assertRaises(ValueError):
            self.validate()
        self.moves[0]["include"] = False
        self.validate()
        html = self.book.html()
        self.assertNotIn(self.marks[0]["text"], html)
        self.assertNotIn(self.moves[0]["text"], html)

    def test_gap_crosscheck(self):
        self.assertFalse(any("1938–1956" in row for row in self.book.study.notes["P3"]))
        for k in journeys.TABLES:
            for row in self.data.get(k, []):
                row["include"] = False
        write(self.file, self.data)
        book, _ = read_project(self.root)
        self.assertTrue(any("1938–1956" in row for row in book.study.notes["P3"]))

    def test_external_mark(self):
        with self.assertRaisesRegex(ValueError, "marks"):
            geo_export.review(self.data, self.book, ["event/E4"])

    def test_no_unknown_death(self):
        self.book.people["P3"]["died"] = "неизвестно"
        with self.assertRaises(ValueError):
            self.validate()
        with self.assertRaises(ValueError):
            geo_export.review(self.data, self.book, ["event/E4"])

    def test_contact(self):
        self.marks[0]["text"] = "person@example.org"
        with self.assertRaises(ValueError):
            self.validate()

    def test_death(self):
        for pid in ("P4", "K1"):
            record = dict(self.marks[1], id="X", person=pid)
            self.marks.append(record)
            with self.assertRaises(ValueError):
                self.validate()
            record["include"] = False
            self.validate()
            record["release"] = True
            with self.assertRaises(ValueError):
                self.validate()
            self.marks.pop()

    def test_maps(self):
        card = {
            "id": "Plan",
            "file": "note.png",
            "year": 1912,
            "rights": "Учебный рисунок",
            "text": "Учебный план",
            "category": "record",
            "locator": "Приложение",
            "refs": ["J1"],
            "include": True,
        }
        self.data["maps"] = [card]
        self.validate()
        self.assertIn('class="road-plate" src="data:image/jpeg', self.book.html())
        for path in ("../note.png", "https://invalid.example/a.jpg", "missing.png"):
            card["file"] = path
            with self.assertRaises(ValueError):
                self.validate()

    def test_export(self):
        review = geo_export.review(self.data, self.book, ["T6", "T8", "T10"])
        dest = self.base / "geo"
        geo_export.export(review, dest)
        features = read(dest / "atlas.geojson")["features"]
        self.assertEqual(len(features), 5)
        self.assertEqual(features[0]["geometry"]["coordinates"], [42.56, 55.22])
        self.assertEqual(len(ET.parse(dest / "atlas.gpx").findall("{*}rte")), 2)
        self.assertEqual(
            len(ET.parse(dest / "atlas.kml").findall(".//{*}Placemark")), 5
        )
        for path in dest.iterdir():
            content = path.read_text()
            for x in ("Ветрова", "J3", "T10", "1941", "Липовый"):
                self.assertNotIn(x, content)
        with self.assertRaises(ValueError):
            geo_export.export(review, dest)
        self.moves[3].pop("release")
        self.assertEqual(
            len(geo_export.review(self.data, self.book, ["T6", "T8"])["lines"]), 0
        )

    def test_no_partial(self):
        dest = self.base / "geo"
        review = geo_export.review(self.data, self.book, ["T6", "T11"])
        self.assertIn("T11", review["blocked"])
        with self.assertRaises(ValueError):
            geo_export.export(review, dest)
        self.assertFalse(dest.exists())

    def test_import(self):
        backup = workspace.begin(self.root)
        batch = self.base / "part.json"
        row = dict(self.marks[0], id="New")
        write(batch, {"format": 1, "marks": [row]})
        self.assertEqual(migration.append(self.root, batch)["marks"], 1)
        self.assertEqual(migration.append(self.root, batch)["marks"], 0)
        row["text"] = "Другая строка"
        write(batch, {"format": 1, "marks": [dict(row, id="Other"), row]})
        with self.assertRaises(ValueError):
            migration.append(self.root, batch)
        draft = self.root / workspace.DRAFT
        self.assertEqual(len(read(draft / journeys.FILE)["marks"]), 16)
        self.marks.pop()
        write(draft / journeys.FILE, self.data)
        with self.assertRaises(ValueError):
            workspace.verify_base(self.root, draft)
        restored = self.base / "copy"
        workspace.restore(backup, restored)
        self.assertEqual(read(restored / journeys.FILE), read(self.file))

    def test_optional(self):
        self.file.unlink()
        book, _ = read_project(self.root)
        self.assertNotIn('id="roads"', book.html())
        self.assertTrue(journeys.analyze({}, book)["intervals"])

    def test_offline(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            page = browser.new_page(offline=True)
            page.set_content(self.book.html())
            self.assertEqual(page.locator("#roads .road-part").count(), 12)
            self.assertFalse(page.evaluate("audit()"))

            def count():
                return page.locator("#roads [data-path]:not(.road-faded)").count()

            self.assertEqual(count(), 9)
            for name, value, n in [
                ("person", "P3", 3),
                ("gen", "0", 4),
                ("cause", "forced", 2),
                ("kind", "abroad", 1),
                ("status", "other", 3),
                ("branch", "P1 P3 P6 P7", 5),
            ]:
                page.select_option(f'#roads select[name="{name}"]', value)
                self.assertEqual(count(), n)
                page.select_option(f'#roads select[name="{name}"]', "")
            page.locator("#roads input").evaluate(
                "(el)=>{el.value=1920;el.dispatchEvent(new Event('input',{bubbles:true}))}"
            )
            self.assertEqual(count(), 1)
            page.click("#roads button")
            expect(page.locator("#roads [data-path]:not(.road-faded)")).to_have_count(9)
            browser.close()
