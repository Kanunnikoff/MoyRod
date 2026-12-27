"""Вымышленные дела. Никаких обращений к внешним архивам."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from playwright.sync_api import sync_playwright

SKILL = Path(__file__).resolve().parents[1] / "skills" / "empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))
from book import Book
from captivity import variants
from fates import LABELS, TERMS
from units import key
from workspace import preserve


class FateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        (self.path / "media").mkdir()
        shutil.copy(SKILL / "assets/note.png", self.path / "media")
        self.data = json.loads((SKILL / "assets/example.json").read_bytes())
        self.raw = self.data["research"]
        self.rows = self.raw["fates"]
        self.by_id = {r["id"]: r for r in self.rows}
        self.theories = self.raw["theories"]

    def book(self):
        return Book(self.path, self.data)

    def test_all_kinds(self):
        for code in LABELS:
            self.rows.append(
                {
                    "id": "kind_" + code,
                    "kind": code,
                    "text": "Учебная запись",
                    "person": "P4",
                    "refs": ["S1"],
                    "category": "context" if code == "unit" else "record",
                }
            )
        html = self.book().html()
        for code in LABELS:
            self.assertIn('id="trace-kind_' + code + '"', html)
        self.assertEqual(self.book().fates.last["P4"], [])

    def test_no_mutation(self):
        before = deepcopy(self.data)
        b = self.book()
        self.assertEqual(b.html(), b.html())
        self.assertEqual(self.data, before)
        self.assertNotIn("K1", b.order)
        self.assertEqual(b.fates.last["P2"], ["A4"])
        self.assertEqual(b.fates.last["K1"], ["C2"])
        self.assertIn("более поздний", str(b.audit.warnings))

    def test_last_trace_overlapping(self):
        self.by_id["A4"].pop("previous")
        self.by_id["A4"]["at"] = "1941–1942"
        self.assertCountEqual(self.book().fates.last["P2"], ["A1", "A4"])
        del self.by_id["A4"]["at"]
        self.assertEqual(self.book().fates.last["P2"], ["A1"])

    def test_not_a_witness(self):
        for k in ("A2", "A5", "B4", "C1", "C3"):
            self.by_id[k]["present"] = True
            with self.assertRaises(ValueError):
                self.book()
            del self.by_id[k]["present"]

    def test_posthumous(self):
        self.by_id["A6"]["at"] = "1984"
        self.assertIn("посмертность", str(self.book().audit.warnings))
        self.by_id["A6"]["fields"]["posthumous"] = "да"
        self.assertNotIn("посмертность", str(self.book().audit.warnings))
        self.assertEqual(self.book().fates.last["P2"], ["A4"])

    def test_recorded_is_not_at(self):
        self.by_id["C1"]["recorded"] = "1940"
        self.assertIn("раньше события", str(self.book().audit.warnings))
        self.by_id["C1"]["recorded"] = "1941-02-29"
        with self.assertRaises(ValueError):
            self.book()

    def test_double_location_and_lifetime(self):
        self.by_id["A4"].pop("previous")
        self.by_id["A4"]["at"] = self.by_id["A1"]["at"]
        self.assertIn("км по прямой", str(self.book().audit.warnings))
        self.by_id["A4"]["at"] = "1984"
        self.assertIn("за пределами жизни", str(self.book().audit.warnings))

    def test_different_routes(self):
        for k in ("A2", "B3", "A4"):
            self.by_id["A4"]["previous"] = k
            with self.assertRaises(ValueError):
                self.book()

    def test_undated_assignment(self):
        self.by_id["A1"].pop("match")
        self.by_id["A4"].pop("previous")
        del self.by_id["A1"]["at"]
        self.assertEqual(len(self.book().fates.terms["A1"]), 2)
        self.by_id["A1"]["match"] = "U2"
        with self.assertRaises(ValueError):
            self.book()

    def test_renumbering_and_date(self):
        a = self.by_id["A1"]
        self.raw["formations"][1]["previous"] = "U1"
        a["fields"]["mail"] = "№ 000А"
        self.assertEqual(self.book().fates.terms["A1"][0]["id"], "U1")
        a["match"] = "U2"
        with self.assertRaises(ValueError):
            self.book()
        a.pop("match")
        a["fields"]["mail"] = "000A"
        self.assertFalse(self.book().fates.terms.get("A1"))

    def test_pause_awards_keeps_tracing(self):
        self.rows.append(
            {
                "id": "Loss",
                "kind": "missing",
                "person": "P2",
                "text": "Анкета",
                "category": "record",
                "refs": ["S1"],
            }
        )
        self.by_id["A6"]["kind"] = "notice"
        self.theories.append(
            {**self.theories[1], "id": "TA", "scope": "awards", "person": "P2"}
        )
        steps = " ".join(self.book().fates.recommendations["P2"])
        self.assertIn("подворный", steps)
        self.assertNotIn("награждении", steps)
        self.theories[-1]["scope"] = "invalid"
        with self.assertRaises(ValueError):
            self.book()

    def test_no_source(self):
        self.by_id["A1"]["refs"] = ["S4"]
        with self.assertRaises(ValueError):
            self.book()

    def test_paused_and_unsupported(self):
        report = self.book().fates.report(self.book())["K1"]
        self.assertEqual(report["next"], [self.theories[0]["next"]])
        self.assertEqual(report["paused"], [self.theories[1]["title"]])
        self.theories[0]["state"] = "confirmed"
        with self.assertRaises(ValueError):
            self.book()
        self.by_id["C3"]["kind"] = "return"
        self.assertEqual(self.book().fates.recommendations["K1"], [])

    def test_property_and_prosecution(self):
        self.assertIn("не доказывает", str(self.book().fates.recommendations["P6"]))
        self.by_id["B1"]["kind"] = "charge"
        self.assertIn("пересмотре", str(self.book().fates.recommendations["P6"]))
        self.assertIn("по материалам следствия", self.book().html())

    def test_theory_ownership(self):
        self.theories[0]["for"] = ["A1"]
        with self.assertRaises(ValueError):
            self.book()

    def test_repeated_source(self):
        self.data["sources"].append(
            {
                "id": "Copy",
                "kind": "copy",
                "origin": "D3",
                "title": "Повтор",
                "locator": "Указатель",
            }
        )
        self.by_id["A1"]["refs"].append("Copy")
        pairs = self.book().fates.compare
        self.assertTrue(any("D3" in c["common"] for c in pairs))

    def test_camp_numbers_scoped_and_private(self):
        self.by_id["A1"]["compare"] = ["C2"]
        for i, k in enumerate(("A1", "C2")):
            self.by_id[k]["fields"].update(number="TestCode7", camp="Camp" + str(i))
        b = self.book()
        pair = next(p for p in b.fates.compare if p["a"] == "A1" and p["b"] == "C2")
        self.assertIn("number", pair["unknown"])
        self.assertNotIn("TestCode7", b.html())
        self.assertNotIn("K1", b.order)

    def test_variants(self):
        self.assertIn("1911-03-04", variants(["Ветрова"], "1911-04-03"))
        self.assertIn("wetrowa", variants(["Ветрова"], "1911-04-13"))
        self.assertIn("перемещённое", TERMS[key("D.P.")])

    def test_reburial_before_grave(self):
        self.by_id["B5"]["at"] = "1949"
        self.assertIn("перенос раньше", str(self.book().audit.warnings))

    def test_private_fields_and_escape(self):
        self.by_id["A1"]["fields"]["rank"] = "<script>danger</script>"
        self.assertNotIn("<script>danger", self.book().html())
        self.theories[0]["reason"] = "test@example.org"
        with self.assertRaises(ValueError):
            self.book()

    def test_illustration(self):
        self.by_id["A4"]["media"] = 0
        with self.assertRaises(ValueError):
            self.book()
        self.by_id["A4"]["refs"].extend(self.data["media"][0]["refs"])
        self.assertIn("Изображение и расшифровка", self.book().html())

    def test_preserve(self):
        for kind in ("theories", "fates", "formations"):
            updated = deepcopy(self.data)
            updated["research"][kind].pop()
            with self.assertRaises(ValueError):
                preserve(self.data, updated)

    def test_controls(self):
        self.by_id["A5"]["media"] = 0
        self.by_id["A5"]["refs"].extend(self.data["media"][0]["refs"])
        file = self.path / "test.htm"
        file.write_text(self.book().html())
        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            for width in (390, 1100):
                page = browser.new_page(
                    offline=True, viewport={"width": width, "height": 780}
                )
                page.set_default_timeout(3500)
                page.goto(file.as_uri() + "#memorial")
                self.assertFalse(page.evaluate("audit()"))
                self.assertEqual(
                    page.locator("#trace-A5 .trace-picture img").count(), 1
                )
                self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
                page.select_option("#fate-scope", "unit")
                self.assertEqual(page.locator("#memorial .trace:not(.off)").count(), 2)
                self.assertEqual(page.locator(".fate-journey:not(.off)").count(), 1)
                self.assertEqual(
                    page.locator("#geography .journey:not(.off)").count(), 2
                )
                page.select_option("#fate-proof", "record")
                self.assertEqual(page.locator("#memorial .trace:not(.off)").count(), 0)
                page.click("#fate-controls button")
                page.select_option("#fate-person", "K1")
                page.select_option("#fate-period", "Послевоенные годы")
                page.select_option("#fate-layer", "Розыск")
                self.assertEqual(page.locator("#memorial .trace:not(.off)").count(), 1)
                page.emulate_media(media="print")
                self.assertEqual(
                    page.locator("#memorial .trace:visible").count(), len(self.rows)
                )
                page.emulate_media(media="screen")
                page.locator('#dossier-K1 a[href="#trace-C2"]').click()
                self.assertTrue(page.locator("#trace-C2").is_visible())
                page.close()
            browser.close()
