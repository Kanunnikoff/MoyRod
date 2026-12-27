"""Учебные примеры. Проверяем границы доказательства и сохранность выписок."""

import csv
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path

from playwright.sync_api import sync_playwright

SKILL = Path(__file__).resolve().parents[1] / "skills/empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))

import menology
import parish
import parish_analysis as analysis
import parish_data as schema
import parish_export
import workspace
from book import read_project, text
from plates import read, write
from settlement import keyed


class Calendar(unittest.TestCase):
    def test_paschalion(self):
        days = menology.feasts(1912, "julian", 3)
        self.assertEqual(days["relative"], "1912-04-10")
        self.assertEqual(days["easter"]["original"], "1912-03-25")
        self.assertEqual(days["gregorian"]["Троица"], "1912-05-26")
        for year, day in [(1818, "03-22"), (1943, "04-25"), (2024, "03-31")]:
            self.assertEqual(
                menology.easter(year, "gregorian")["original"], f"{year}-{day}"
            )
        with self.assertRaises(ValueError):
            menology.easter(1500, "gregorian")

    def test_era(self):
        for m, y in ((8, 1700), (9, 1699)):
            self.assertEqual(
                menology.world(7208, m, 1, "september")["original"], f"{y}-0{m}-01"
            )
        self.assertEqual(
            menology.world(7208, 2, 1, "march"),
            menology.world(7209, 2, 1, "ultramarch"),
        )

    def test_latin(self):
        self.assertEqual(
            menology.latin(1895, "7bris.", 12, "gregorian")["original"], "1895-09-12"
        )
        self.assertEqual(
            menology.latin(1900, "Febr", 29, "julian")["gregorian"], "1900-03-13"
        )
        with self.assertRaises(ValueError):
            menology.latin(1900, "Febr", 29, "gregorian")

    def test_lookup(self):
        self.assertTrue(menology.lookup("восприем"))
        self.assertTrue(any("Егор" in r for r in menology.variants("Георгий")))
        self.assertFalse(menology.variants("Несуществующее"))
        self.assertEqual(len(read(schema.ASSETS / "parish-sources.json")), 30)

    def test_saints(self):
        r = {
            "name": "Егор",
            "saint": "Условная память",
            "source": "Пример",
            "style": "julian",
        }
        days = menology.saints(
            "Георгий", 1912, [dict(r, offset=0), dict(r, month=3, day=21)]
        )
        self.assertEqual([d["gregorian"] for d in days], ["1912-04-03", "1912-04-07"])
        with self.assertRaises(ValueError):
            menology.saints("Егор", 1912, [dict(r, offset=0, month=3, day=21)])


class Parish(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name) / "demo"
        parish.demo(cls.root)
        cls.original = read(cls.root / schema.FILE)

    def setUp(self):
        self.book, _ = read_project(self.root)
        self.data = deepcopy(self.original)
        self.entries = keyed(self.data["entries"])
        self.v = self.data["volumes"][0]
        self.birth, self.wedding, self.maiden = self.data["claims"][:3]

    def validate(self):
        schema.validate(self.data, self.book, text)

    def test_all_roles(self):
        rows = analysis.analyze(self.data, self.book)["mentions"]
        self.assertEqual(len(rows), 32)
        self.assertEqual(sum(m["role"] == "clergy" for m in rows), 5)
        self.assertEqual(
            {m.get("side") for m in rows if m["role"] == "witness"},
            {"жениха", "невесты", None},
        )

    def test_coverage(self):
        checks = analysis.analyze(self.data, self.book)["coverage"]
        self.assertEqual([r["missing"] for r in checks], ["4", "5", "9", ""])
        self.v["state"] = "done"
        with self.assertRaises(ValueError):
            self.validate()

    def test_series(self):
        v = {
            "id": "Vol",
            "checks": {"male": {"range": [1, 2]}, "female": {"range": [1, 1]}},
        }
        rows = schema.check_ranges(
            v, [{"series": k, "number": 1} for k in ("male", "male", "female")]
        )
        self.assertEqual(rows[0]["duplicates"], "1")
        self.assertFalse(rows[1]["duplicates"])
        self.assertEqual(rows[0]["missing"], "2")

    def test_loss(self):
        self.data["volumes"][7]["refs"] = ["R2"]
        with self.assertRaises(ValueError):
            self.validate()

    def test_copy(self):
        report = analysis.analyze(self.data, self.book)
        self.assertEqual(report["copies"][0]["differences"][0]["field"], "4/name")
        self.entries["BirthB"]["unit"] = "Other"
        self.assertEqual(
            len(analysis.analyze(self.data, self.book)["possible_copies"]), 1
        )

    def test_independent(self):
        self.birth.update(status="indirect", support=["BirthA", "BirthB"])
        with self.assertRaises(ValueError):
            self.validate()
        self.entries["BirthB"]["unit"] = "Other"
        with self.assertRaises(ValueError):
            self.validate()
        self.wedding.update(
            status="indirect",
            support=["House3", "House4"],
            bounds=self.wedding["bounds"][:2],
        )
        self.birth.update(status="direct", support=["BirthA"])
        self.validate()

    def test_roles(self):
        self.wedding.update(status="direct", support=["Wedding"], bounds=[])
        with self.assertRaises(ValueError):
            self.validate()
        self.wedding.update(support=["Inquiry"])
        with self.assertRaises(ValueError):
            self.validate()

    def test_christening(self):
        self.entries["BirthA"]["dates"].pop("birth")
        self.birth["bounds"] = []
        with self.assertRaises(ValueError):
            self.validate()

    def test_cross_reference(self):
        self.assertFalse(schema.chronology_issues(self.data, self.book))
        self.entries["BirthB"]["dates"]["baptism"] = "1912-04-03"
        issues = schema.chronology_issues(self.data, self.book)
        self.assertTrue(any("E1" in r["issue"] for r in issues))
        self.assertTrue(any("BirthA" in r["issue"] for r in issues))

    def test_sequence(self):
        self.entries["Burial"]["dates"]["burial"] = "1911-07"
        self.assertEqual(
            analysis.analyze(self.data, self.book)["issues"][0]["entry"], "Burial"
        )

    def test_window(self):
        span = schema.window(self.wedding, self.entries)
        self.assertEqual((span["first"], span["last"]), ("1901-01-14", "1902-01-13"))
        self.wedding["bounds"] = self.wedding["bounds"][:2]
        self.wedding["bounds"][0]["relation"] = "before"
        self.wedding["bounds"][1]["relation"] = "after"
        with self.assertRaises(ValueError):
            self.validate()
        self.wedding.update(status="conflict", against=["House4"], support=["House3"])
        self.validate()

    def test_age(self):
        self.wedding.update(
            field="birth",
            bounds=[{"entry": "House3", "field": "date", "relation": "age"}],
        )
        span = schema.window(self.wedding, self.entries)
        self.assertEqual(span["last"], "1876-03-22")

    def test_household(self):
        r = analysis.analyze(self.data, self.book)["changes"][0]
        self.assertEqual(r["houses"], ["23", "27"])
        self.assertEqual(r["people"][0]["changes"]["status"], ["холост", "женат"])
        self.assertEqual(r["people"][1]["state"], "нет в первом")

    def test_witnesses(self):
        links = analysis.network(self.entries.values())
        r = next(
            x
            for x in links
            if x["family"] == "Vet"
            and x["role"] == "godparent"
            and x["identity"] == "actor/Daria"
        )
        self.assertEqual((r["count"], r["families"], r["priority"]), (1, 2, 0.5))
        self.assertIn("Андриановна", r["name"])
        self.assertIn("Ros", r["reciprocal"])

    def test_places(self):
        r = analysis.find_parishes(self.book, self.data, "L1", 1912, "Православие")
        self.assertEqual(len(r["local"]), 1)
        self.assertEqual(r["alternatives"][0]["parish"], "Никольский")
        self.assertFalse(
            analysis.find_parishes(self.book, self.data, "L1", 1912, "Другие")["local"]
        )

    def test_maiden(self):
        people = deepcopy(self.book.people)
        rows = analysis.candidates(self.data, self.book, "P7")
        self.assertTrue(any(r["entry"] == "Inquiry" for r in rows))
        self.assertEqual(self.book.people, people)
        self.maiden["support"] = ["Inquiry"]
        with self.assertRaises(ValueError):
            self.validate()

    def test_hidden(self):
        self.entries["May"]["include"] = False
        view = schema.visible(self.data)
        self.assertNotIn("female", view["volumes"][0]["checks"])
        self.assertIn("female", self.v["checks"])
        self.entries["BirthA"]["include"] = False
        with self.assertRaises(ValueError):
            self.validate()

    def test_preservation(self):
        self.entries["May"]["members"].pop()
        with self.assertRaises(ValueError):
            schema.preserve(self.original, self.data)

    def test_new_project(self):
        d = self.root.parent / "old"
        parish.migration.demo(d)
        book, _ = read_project(d)
        self.assertNotIn('id="parish"', book.html())
        workspace.begin(d)
        f = d / "batch.json"
        c = self.data["communities"][0]
        batch = {"format": 1, "communities": [c]}
        write(f, batch)
        self.assertEqual(parish.append(d, f)["communities"], 1)
        self.assertFalse(sum(parish.append(d, f).values()))
        c["name"] = "Другой"
        write(f, batch)
        with self.assertRaises(ValueError):
            parish.append(d, f)
        self.assertFalse((d / schema.FILE).exists())

    def test_tables(self):
        dest = self.root.parent / "tables"
        result = parish_export.export(dest, self.data, self.book)
        self.assertFalse((dest / "family.ged").exists())
        self.assertEqual(read(dest / "parish.json"), self.data)
        with closing(sqlite3.connect(dest / "parish.sqlite3")) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM mentions").fetchone()[0],
                result["mentions"],
            )
        with (dest / "mentions.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual(len(list(csv.reader(f))), 33)
        with self.assertRaises(ValueError):
            parish_export.export(dest, self.data, self.book)

    def test_selection(self):
        selected = read(self.root / "parish-selection.json")
        ged = parish_export.selected(self.book, self.data, selected)
        self.assertIn("BirthA", ged)
        self.assertNotIn("BirthB", ged)
        self.assertNotIn("Рощина", ged)
        self.entries["BirthA"]["include"] = False
        with self.assertRaises(ValueError):
            parish_export.selected(self.book, self.data, selected)

    def test_offline(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            page = browser.new_page(offline=True)
            page.set_content(self.book.html())
            self.assertFalse(page.evaluate("audit()"))
            block = page.locator("#parish")
            self.assertEqual(block.locator(".par-part").count(), 12)
            block.locator("input").fill("Рощина")
            block.locator("select").select_option("godparent")
            self.assertEqual(block.locator(".p-jump a").count(), 3)
            block.locator("input").fill("Андриановна")
            self.assertEqual(
                block.locator(".p-jump a").get_attribute("href"), "#par-BirthB"
            )
            block.locator("button").click(timeout=3000)
            self.assertEqual(block.locator(".p-jump a").count(), 10)
            browser.close()
