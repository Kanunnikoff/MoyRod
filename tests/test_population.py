"""Независимые учебные выписки. Проверяем и случаи, где вывод делать нельзя."""

import csv
import os
import sqlite3
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from openpyxl import load_workbook
from playwright.sync_api import sync_playwright

SKILL = Path(__file__).resolve().parents[1] / "skills/empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))

import population
import population_export as fmt
import settlement as study
import workspace
from book import read_project, text
from plates import read, write


class Study(unittest.TestCase):
    def setUp(self):
        self.data = read(study.ASSETS / "village.json")
        self.r = study.keyed(self.data["records"])
        self.result = study.analyze(self.data)

    def test_revision_ranges(self):
        self.assertEqual(
            [r["number"] for r in study.GUIDE["revisions"]], list(range(1, 11))
        )
        self.r["D1"].update(year=1748, revision=2)
        study.validate(self.data, {"P3", "P6", "P7"}, text)
        self.r["D1"]["revision"] = 11
        with self.assertRaises(ValueError):
            study.validate(self.data, {"P3", "P6", "P7"}, text)

    def test_previous_requires_older_house(self):
        self.r["D1"]["previous"] = ["D2"]
        with self.assertRaisesRegex(ValueError, "прежний двор"):
            study.validate(self.data, {}, text)

    def test_two_directions(self):
        self.assertEqual(
            [(x["record"], set(x["others"])) for x in self.result["changes"]],
            [("D1", {"D2", "D3"}), ("D4", {"D2", "D3"})],
        )

    def test_number_alone(self):
        a, b = self.r["D2"], self.r["D4"]
        b.update(
            house=a["house"], previous=[], members=[{"name": "Иной", "role": "head"}]
        )
        self.assertEqual(study.houses([a, b]), ([], []))

    def test_negative_notes(self):
        self.assertTrue(study.departure("взята из соседнего села"))
        self.assertFalse(study.departure("не взята из соседнего села"))
        self.assertFalse(study.departure("взята из?"))

    def test_changes(self):
        words = str(self.result["annual"])
        for fragment in (
            "вдовец",
            "Несогласованный возраст",
            "Матфеева",
            "перенумерацию",
        ):
            self.assertIn(fragment, words)

    def test_copy(self):
        x = self.r["I0"]
        later = dict(x, id="Y1", year=x["year"] + 1)
        self.assertIn("копирован", str(study.annual([x, later])))

    def test_ages(self):
        x = self.r["D2"]["members"][0]
        x.update(prior_year=1834, prior_origin="D1", prior_age={"value": 10})
        rows = next(
            item
            for item in study.analyze(self.data)["births"]
            if item["key"] == x["key"]
        )
        self.assertTrue(
            any(
                r.get("prior") and r["origin"] == "D1" and r["to"].startswith("1824")
                for r in rows["observations"]
            )
        )

    def test_distinct_origins(self):
        one = {"record": "A", "origin": "Z", "from": "1850-01-01", "to": "1851-01-01"}
        two = dict(one, record="B", origin="G", **{"from": "1851-01-01"})
        three = dict(one, record="C", **{"from": "1859-01-01", "to": "1860-01-01"})
        x = study.consensus([one, dict(one, record="Copy"), two, three])
        self.assertEqual(x["windows"][0]["support"], 2)
        self.assertEqual(x["windows"][0]["from"], "1851-01-01")
        self.assertEqual(x["outside"], ["C"])

    def test_different_children(self):
        x = self.result["families"][0]
        self.assertEqual(x["repeated"], ["виктор"])
        self.assertEqual(x["gaps"], [[1905, 1910]])
        self.assertEqual([m["deaths"] for m in x["children"]], [["B2"], [], []])

    def test_unnamed_codes(self):
        for m in self.r["B1"]["members"]:
            m.pop("key", None)
        x = study.analyze(self.data)
        self.assertIn("B1", x["pair_leads"][0]["records"])
        self.assertNotIn("B1", x["families"][0]["events"])

    def test_reciprocal(self):
        matches = [r for r in self.result["network"] if r["reciprocal"]]
        self.assertEqual({row["role"] for row in matches}, {"godparent"})
        self.assertEqual(len(matches), 2)

    def test_witness_side(self):
        witness = next(m for m in self.r["B0"]["members"] if m["role"] == "witness")
        witness["side"] = "bride"
        network = study.analyze(self.data)["network"]
        self.assertEqual(
            [x["parent"] for x in network if x["role"] == "witness"], ["AP"]
        )

    def test_parallel_surnames(self):
        x = next(row for row in self.result["surnames"] if row["literal"] == "Ветров")
        self.assertTrue(
            any(
                r["other"] == "Ветлов" and r["here"] == ["33"] and r["there"] == ["41"]
                for r in x["coexists"]
            )
        )

    def test_women(self):
        self.assertTrue(
            any(
                r["from"] == "Верхний Лог" and r["maiden"] is None
                for r in self.result["female"]
            )
        )

    def test_gap(self):
        g = dict(self.data["gaps"][0], years=[1800, 1860], limits=[30, 30])
        self.assertEqual(
            study.gap_options(g)["variants"],
            [{"missing": 1, "windows": [[1830, 1830]]}],
        )
        g["limits"] = [31, 32]
        self.assertFalse(study.gap_options(g)["variants"])

    def test_coverage(self):
        self.data["coverage"][0].pop("scope")
        with self.assertRaises(KeyError):
            study.validate(self.data, {"P3", "P6", "P7"}, text)

    def test_closed(self):
        for table in ("records", "gaps", "coverage"):
            for row in self.data[table]:
                if row["ref"] == "D1":
                    row["include"] = False
        x = study.visible(self.data)
        self.assertNotIn("D1", study.keyed(x["sources"]))
        self.assertNotIn("D1", str(study.analyze(x)["matches"]))


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "tree"
        population.demo(self.root)
        self.file = self.root / study.FILE
        self.data = read(self.file)
        self.book = read_project(self.root)[0]
        self.ids = read(self.root / "selection.json")
        self.dest = self.base / "tables"

    def test_fts_rebuild(self):
        args = Namespace(
            folder=self.root, draft=False, command="search", query=["Ветлов"]
        )
        self.assertTrue(population.run(args))
        self.data["records"][0]["members"][0]["name"] = "Златоуст"
        write(self.file, self.data)
        args.query = ["Злато"]
        self.assertEqual(population.run(args)[0]["record"], "D1")

    def test_export(self):
        fmt.export(self.dest, self.data, self.book)
        self.assertFalse((self.dest / "family.ged").exists())
        self.assertEqual(read(self.dest / study.FILE), self.data)
        self.assertEqual(read(self.dest / "analysis.json"), study.analyze(self.data))
        with (self.dest / "mentions.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual(len(list(csv.DictReader(f))), 35)
        db = sqlite3.connect(self.dest / "population.sqlite3")
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT count(*) FROM mentions").fetchone()[0], 35)
        self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertTrue(fmt.search(self.dest / "population.sqlite3", "Вѣтровъ"))
        x = load_workbook(self.dest / "population.xlsx")
        self.assertEqual(x["mentions"].max_row, 36)
        x.close()
        with self.assertRaises(ValueError):
            fmt.export(self.dest, self.data, self.book)

    def test_literal(self):
        for v in ("=1", " +1", "-1", "@C", "\t1"):
            self.assertEqual(fmt.cell(v), "'" + v)

    def test_ged(self):
        g = fmt.gedcom(self.book, self.ids)
        self.assertEqual(g.count(" INDI\n"), 4)
        for v in [
            "1 HUSB @I2@",
            "1 WIFE @I3@",
            "1 CHIL @I1@",
            "1 FAMC @F1@",
            "1 ASSO @I4@",
            "1 ASSO @I1@",
            "0 TRLR",
        ]:
            self.assertIn(v, g)
        self.assertNotIn(" MARR", g)

    def test_separate_source(self):
        self.book.people["P1"]["evidence"] = {
            "born": {"refs": ["S2"], "category": "record"}
        }
        g = fmt.gedcom(self.book, self.ids)
        self.assertIn("2 DATE 1940\n2 NOTE Основания даты · S2", g)
        self.book.people["P1"]["evidence"]["born"]["category"] = "conflict"
        self.assertNotIn("2 DATE 1940", fmt.gedcom(self.book, self.ids))

    def test_ged_limits(self):
        for ids in (
            dict(self.ids, P2="unspecified"),
            dict(self.ids, P3="HUSB"),
            {"K1": "unspecified"},
        ):
            with self.assertRaises(ValueError):
                fmt.export(self.dest, self.data, self.book, ids)
            self.assertFalse(self.dest.exists())

    def test_verified(self):
        link = next(
            x for x in self.book.d["links"] if x["a"] in self.ids and x["b"] in self.ids
        )
        link["verified"] = False
        with self.assertRaises(ValueError):
            fmt.gedcom(self.book, self.ids)

    def test_import(self):
        old = (self.root / "family.json").read_bytes()
        self.file.unlink()
        workspace.begin(self.root)
        batch = study.ASSETS / "village.json"
        self.assertEqual(population.append(self.root, batch)["records"], 14)
        self.assertEqual(sum(population.append(self.root, batch).values()), 0)
        self.assertFalse(self.file.exists())
        write(
            self.base / "batch.json",
            dict(self.data, records=[dict(self.data["records"][0], year=1833)]),
        )
        with self.assertRaisesRegex(ValueError, "Конфликт"):
            population.append(self.root, self.base / "batch.json")
        self.assertEqual((self.root / "family.json").read_bytes(), old)

    def test_shrink(self):
        workspace.begin(self.root)
        draft = self.root / workspace.DRAFT
        self.data["records"][0]["members"].pop()
        write(draft / study.FILE, self.data)
        with self.assertRaisesRegex(ValueError, "Сократился"):
            workspace.verify_base(self.root, draft)

    def test_symlink(self):
        self.file.unlink()
        self.file.symlink_to(study.ASSETS / "village.json")
        with self.assertRaises(ValueError):
            read_project(self.root)

    def test_hidden(self):
        for key in ("records", "coverage", "gaps"):
            for row in self.data[key]:
                row["include"] = False
        write(self.file, self.data)
        self.assertNotIn('id="village"', read_project(self.root)[0].html())

    def test_browser(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            page = browser.new_page(offline=True)
            page.set_content(self.book.html())
            self.assertEqual(page.locator("#village .vpart").count(), 9)
            page.select_option("#vYear", "1859")
            self.assertEqual(page.locator(".vcard:visible").count(), 2)
            page.locator("[data-neighbor=AP]").first.click(timeout=5000)
            self.assertTrue(page.locator(".vlink.vDim").count())
            page.select_option("#vAccess", "room")
            self.assertTrue(page.locator("[data-access].vDim").count())
            browser.close()
