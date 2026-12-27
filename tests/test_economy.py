"""Сведения об имуществе не создают права, родство или социальную категорию."""

import csv
import os
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from playwright.sync_api import sync_playwright

SKILL = Path(__file__).resolve().parents[1] / "skills/empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))

import economy
import old_measures as units
import property_history as history
import workspace
from book import read_project, text
from plates import read, write
from settlement import keyed


class Measures(unittest.TestCase):
    def test_length_area(self):
        def result(u):
            return Decimal(units.measure(1, u, 1900)["result"])

        self.assertEqual(result("верста"), Decimal("1066.8"))
        self.assertEqual(result("сажень"), result("аршин") * 3)
        self.assertEqual(result("сажень"), result("вершок") * 48)
        self.assertEqual(result("десятина"), result("квадратная сажень") * 2400)
        self.assertEqual(result("квадратная сажень"), result("сажень") ** 2)

    def test_mass_volume(self):
        def result(u):
            return Decimal(units.measure("1,5", u, 1900)["result"])

        self.assertEqual(result("пуд"), result("фунт") * 40)
        self.assertEqual(result("фунт"), result("золотник") * 96)
        self.assertEqual(result("четверть"), result("четверик") * 8)
        self.assertEqual(result("четверть"), result("гарнец") * 64)
        self.assertEqual(result("ведро"), Decimal("18.4485"))

    def test_era(self):
        with self.assertRaises(ValueError):
            units.measure(1, "верста", 1721)
        self.assertTrue(units.measure(1, "верста", 1721, custom=True)["manual"])

    def test_ambiguous(self):
        for v in ("1/3", "-4", "NaN", None, True, "3-4", 1.5):
            with self.subTest(v=v), self.assertRaises(ValueError):
                units.measure(v, "шт", 1910)

    def test_nominal(self):
        for u, n in [
            ("алтын", "3"),
            ("рубль", "100"),
            ("копейка", "1"),
            ("деньга", "0.5"),
            ("полушка", "0.25"),
        ]:
            self.assertEqual(units.measure(1, u, 1800, "серебро")["result"], n)

    def test_currency(self):
        for args in [
            ("алтын", 1920, "советский рубль"),
            ("рубль", 1840, "кредитные билеты"),
            ("рубль", 1910, None),
            ("рубль", 1899, "ассигнации"),
            ("копейка", 1600, "серебро"),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                units.measure(1, *args)

    def test_comparison(self):
        a = {
            "place": "L1",
            "year": 1810,
            "scale": "Май",
            "system": "серебро",
            "unit": "рубль",
            "amount": 1,
        }
        b = dict(a, unit="копейка", amount=20)
        self.assertEqual(units.compare(a, b), "5")
        for changes in (
            {"year": 1811},
            {"place": "L2"},
            {"system": "ассигнации"},
            {"scale": "Июнь"},
            {"amount": 0},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                units.compare(a, b | changes)


class Economy(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.root = self.base / "project"
        economy.demo(self.root)
        self.file = self.root / history.FILE
        self.data = read(self.file)
        self.book = read_project(self.root)[0]
        self.events = keyed(self.data["events"])
        self.survey = self.data["surveys"][0]

    def validate(self):
        history.validate(self.data, self.book, text)

    def report(self):
        self.validate()
        return history.analyze(self.data, self.book)

    def test_no_change(self):
        family = (self.root / "family.json").read_bytes()
        x = self.report()
        self.assertEqual(x["kin"][0]["name"], "Нина")
        self.assertEqual([r["recipient"] for r in x["transfers"]], ["P3"])
        self.assertEqual(x["transfers"][0]["share"], "½ дома")
        self.assertEqual(family, (self.root / "family.json").read_bytes())

    def test_will(self):
        self.events["A3"]["action"] = "завещание"
        self.assertEqual(self.report()["transfers"], [])

    def test_intention(self):
        self.events["A3"]["stage"] = "решение"
        self.assertFalse(self.report()["transfers"])

    def test_after_birth(self):
        self.events["A3"]["year"] = 1900
        self.assertFalse(self.report()["transfers"])
        self.assertTrue(any(r["event"] == "A3" for r in self.report()["issues"]))

    def test_impossible_transfers(self):
        row = self.events["A3"]
        for year, giver, recipient in [
            (1908, "P3", "P7"),
            (1995, "P7", "P3"),
            (1998, "P3", "P7"),
        ]:
            row.update(year=year, person=giver, recipient=recipient)
            result = self.report()
            self.assertNotIn("A3", [v["event"] for v in result["owners"]])
            self.assertFalse(result["transfers"])
            self.assertIn("A3", [v["event"] for v in result["issues"]])
            self.assertIn("A3", [v["event"] for v in result["timeline"]])

    def test_posthumous_inheritance(self):
        self.events["A3"].update(
            year=1998, person="P3", recipient="P9", action="наследование"
        )
        r = self.report()
        self.assertNotIn("A3", [v["event"] for v in r["owners"]])
        self.assertEqual(r["transfers"][0]["recipient"], "P9")

    def test_assignment(self):
        path = self.base / "local.txt"
        path.write_text("Мукомольня. Липовый Лог")
        self.assertTrue(list(economy.lookup(path, "mill", "Липовый Лог")))
        self.assertEqual(
            list(history.relation_clues("Дочь Нина, по мужу Соколова.")),
            [("Дочь", "Нина")],
        )

    def test_not_an_owner(self):
        self.assertEqual({r["object"] for r in self.report()["owners"]}, {"House"})
        self.events["A4"].update(role="владелец", basis="Только плата")
        with self.assertRaises(ValueError):
            self.validate()

    def test_evidence(self):
        self.events["A2"]["refs"] = ["S4"]
        with self.assertRaises(ValueError):
            self.validate()

    def test_phantom_owner(self):
        self.events["A2"].pop("person")
        self.events["A2"].pop("role")
        with self.assertRaises(ValueError):
            self.validate()

    def test_succession(self):
        self.assertEqual(
            next(t for t in self.report()["timeline"] if t["event"] == "A11")[
                "successor"
            ],
            "Keys",
        )
        self.events["A11"]["successor"] = "Union"
        with self.assertRaises(ValueError):
            self.validate()

    def test_match_not_merge(self):
        m = self.report()["matches"][0]
        self.assertEqual((m["a"], m["b"]), ("Mill", "MillB"))
        self.assertIn("место", m["same"])
        self.assertIn("двигатель", m["different"])
        keyed(self.data["objects"])["MillB"]["place"] = "L2"
        self.assertFalse(self.report()["matches"])

    def test_conflicts(self):
        self.data["events"].append(dict(self.events["A2"], id="Extra", person="P6"))
        self.assertTrue(any(x["event"] == "Extra" for x in self.report()["issues"]))

    def test_closed(self):
        self.data["events"].append(
            dict(
                self.events["A7"],
                id="Stop",
                year=1909,
                stage="исполнение",
                action="закрытие",
            )
        )
        self.assertTrue(any(x["event"] == "A6" for x in self.report()["issues"]))

    def test_estate(self):
        self.assertEqual(len(self.report()["rank_changes"]), 1)
        self.data["ranks"][0]["explicit"] = False
        with self.assertRaises(ValueError):
            self.validate()

    def test_label_requires_attribution(self):
        rank = self.data["ranks"][0]
        rank["literal"] = "середняк"
        with self.assertRaises(ValueError):
            self.validate()
        rank["authority"] = "Составитель учебной ведомости"
        self.validate()
        write(self.file, self.data)
        self.assertIn(rank["authority"], read_project(self.root)[0].html())
        rank.update(category="lead", verify="Найти документ")
        with self.assertRaises(ValueError):
            self.validate()

    def test_statistics(self):
        cols = {r["metric"]: r for r in self.report()["comparisons"]}
        self.assertEqual(cols["Лошади"]["n"], 5)
        self.assertEqual(cols["Коровы"]["n"], 4)
        self.assertEqual(cols["Земля"]["median"], "6")
        self.assertEqual(cols["Земля"]["lower"], 4)
        self.assertEqual(cols["Земля"]["peers"], "5.5")
        self.assertEqual(cols["Коровы"]["total"], 6)

    def test_unknown(self):
        for row in self.survey["rows"]:
            row["values"]["Коровы"] = None
        x = next(v for v in self.report()["comparisons"] if v["metric"] == "Коровы")
        self.assertEqual(x["n"], 0)
        self.assertIsNone(x["median"])
        self.assertIsNone(x["lower"])

    def test_bad_sample(self):
        self.survey["rows"][0]["values"]["Лошадь"] = 3
        with self.assertRaises(ValueError):
            self.validate()

    def test_duplicate(self):
        self.survey["rows"].append(self.survey["rows"][0])
        with self.assertRaises(ValueError):
            self.validate()

    def test_hypothesis(self):
        self.events["A12"].pop("verify")
        with self.assertRaises(ValueError):
            self.validate()

    def test_contact(self):
        self.events["A3"]["text"] = "example@example.org"
        with self.assertRaises(ValueError):
            self.validate()

    def test_restricted(self):
        keyed(self.data["objects"])["Keys"]["include"] = False
        keyed(self.data["objects"])["House"]["include"] = False
        self.data["prices"][1]["include"] = False
        write(self.file, self.data)
        book = read_project(self.root)[0]
        report = history.analyze(book.economy, book)
        self.assertFalse(report["equivalents"])
        self.assertFalse(report["owners"])
        self.assertFalse(report["kin"])
        self.assertNotIn("Дом под липами", book.html())
        self.assertNotIn('href="#asset-Keys"', book.html())

    def test_legacy(self):
        self.file.unlink()
        rendered = read_project(self.root)[0].html()
        self.assertNotIn('id="economy"', rendered)
        self.assertIn("Мельница на косе", rendered)

    def test_inventory(self):
        path = self.base / "local.txt"
        path.write_text(
            "Ведомости о мельницах села Липовый Лог\nРеестр лавок другой волости\nДело об отводе воды\n"
        )
        matches = list(economy.lookup(path, "mill", "Липовый Лог"))
        self.assertEqual(len(matches), 1)
        self.assertIn("mill", matches[0]["hits"])
        self.assertTrue(matches[0]["review"])

    def test_letters(self):
        for topic in history.GUIDE:
            msg = economy.draft_letter(topic, "Учебный запрос")
            self.assertIn("Учебный запрос", msg["text"])
            self.assertIn("стоимость", msg["text"])
            self.assertIn(history.GUIDE[topic]["ask"], msg["text"])

    def test_export(self):
        dest = self.base / "export"
        counts = economy.export(dest, self.data, self.book)
        self.assertEqual(counts["farms"], 5)
        self.assertEqual(read(dest / history.FILE), self.data)
        self.assertEqual(read(dest / "analysis.json"), self.report())
        db = sqlite3.connect(dest / "economy.sqlite3")
        self.addCleanup(db.close)
        self.assertEqual(
            db.execute("SELECT count(*) FROM events where asset='Mill'").fetchone()[0],
            1,
        )
        x = load_workbook(dest / "economy.xlsx")
        self.assertEqual(x["events"].max_row, 13)
        x.close()
        with (dest / "events.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual(len(list(csv.DictReader(f))), 12)
        with self.assertRaises(ValueError):
            economy.export(dest, self.data, self.book)

    def test_import(self):
        batch = self.base / "batch.json"
        self.file.rename(batch)
        workspace.begin(self.root)
        self.assertEqual(economy.append(self.root, batch)["events"], 12)
        self.assertEqual(sum(economy.append(self.root, batch).values()), 0)
        self.assertFalse(self.file.exists())
        self.events["A1"]["year"] = 1914
        write(batch, self.data)
        with self.assertRaises(ValueError):
            economy.append(self.root, batch)
        self.assertEqual(
            read(self.root / workspace.DRAFT / history.FILE)["events"][0]["year"], 1910
        )

    def test_snapshot(self):
        backup = workspace.begin(self.root)
        self.survey["rows"].pop()
        draft = self.root / workspace.DRAFT
        write(draft / history.FILE, self.data)
        with self.assertRaises(ValueError):
            workspace.verify_base(self.root, draft)
        restored = self.base / "restored"
        workspace.restore(backup, restored)
        self.assertEqual(read(restored / history.FILE), read(self.file))

    def test_link(self):
        self.file.unlink()
        self.file.symlink_to(history.ASSETS / "estate-example.json")
        with self.assertRaises(ValueError):
            read_project(self.root)

    def test_interactive(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            page = browser.new_page(offline=True)
            page.set_content(self.book.html())
            self.assertEqual(page.locator("#economy .estate-part").count(), 10)
            self.assertFalse(page.evaluate("audit()"))
            page.select_option("#holder", "P6")
            self.assertTrue(page.locator("#asset-Mill.selected").count())
            self.assertTrue(page.locator("#asset-House.dimmed").count())
            page.select_option("#holder", "")
            self.assertFalse(page.locator("#economy .dimmed").count())
            browser.close()
