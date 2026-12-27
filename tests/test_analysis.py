"""Сценарии с заведомо разными людьми, похожими записями и неполными документами."""

import json
import os
import shutil
import sys
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

SKILL = Path(__file__).resolve().parents[1] / "skills" / "empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))
from book import Book
from chronology import Span
from dating import birth_window, period
from names import Names, fold
from workspace import preserve


class Dates(unittest.TestCase):
    def test_change_in_calendar_offset(self):
        for before, after in [
            ("1699-03-01", "1699-03-11"),
            ("1700-03-01", "1700-03-12"),
            ("1800-03-01", "1800-03-13"),
            ("1900-02-29", "1900-03-13"),
            ("1918-01-31", "1918-02-13"),
            ("2000-03-01", "2000-03-14"),
        ]:
            row = {"date": before, "calendar": "julian", "dual": after}
            with self.subTest(before=before):
                self.assertEqual(period(row).first, date.fromisoformat(after))
                self.assertEqual(row["date"], before)

    def test_no_invented_calendar(self):
        for row in [
            {"date": "1900-02-29"},
            {"date": "1900-02-01", "dual": "1900-02-01"},
            {"date": "1912-00"},
            {"date": "1912", "dual": "1912-04-03"},
            {"date": "1911", "calendar": "unknown"},
        ]:
            with self.assertRaises(ValueError):
                period(row)

    def test_complete_age(self):
        self.assertEqual(
            birth_window({"date": "01.07.1859"}, {"value": 27}),
            Span(date(1831, 7, 2), date(1832, 7, 1)),
        )
        self.assertEqual(
            birth_window({"date": "1859"}, {"value": 27}),
            Span(date(1831, 1, 2), date(1832, 12, 31)),
        )

    def test_newborn(self):
        row = {"date": "1900-03-01", "calendar": "julian"}
        self.assertEqual(
            birth_window(row, {"value": 1, "unit": "days"}),
            Span(date(1900, 3, 13), date(1900, 3, 13)),
        )
        self.assertEqual(
            birth_window({"date": "2000-03-31"}, {"value": 1, "unit": "months"}),
            Span(date(2000, 2, 1), date(2000, 2, 29)),
        )
        self.assertEqual(
            birth_window({"date": "1912-04-21"}, {"value": 2, "unit": "weeks"}),
            Span(date(1912, 4, 1), date(1912, 4, 7)),
        )

    def test_approximate_age(self):
        with self.assertRaises(ValueError):
            birth_window({"date": "1859"}, {"value": 27, "approximate": True})
        self.assertEqual(
            birth_window({"date": "1859"}, {"value": 27, "tolerance": 2}),
            Span(date(1829, 1, 2), date(1834, 12, 31)),
        )


class StudyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        (self.path / "media").mkdir()
        shutil.copy(SKILL / "assets/note.png", self.path / "media/note.png")
        self.d = json.loads((SKILL / "assets/example.json").read_text(encoding="utf8"))
        self.r = self.d["research"]

    def book(self):
        return Book(self.path, self.d)

    def person(self, key, name, **extra):
        self.d["people"].append(
            {
                "id": key,
                "status": "family",
                "name": name,
                "refs": ["S1"],
                "category": "record",
                **extra,
            }
        )

    def relation(self, a, b, kind):
        self.d["links"].append(
            {
                "a": a,
                "b": b,
                "kind": kind,
                "verified": True,
                "method": "direct",
                "refs": ["S1"],
                "reason": "Учебная запись.",
            }
        )

    def test_homonyms_in_same_village(self):
        self.d["people"][-1]["name"] = "Ветрова Нина Павловна"
        original = deepcopy(self.d)
        b = self.book()
        self.assertTrue(any("место" in m for m in b.study.pairs[0]["matches"]))
        self.assertNotIn("K1", b.order)
        self.assertNotIn('class="card" href="#person-K1"', b.html())
        self.assertEqual(self.d, original)

    def test_repeat_name_after_death(self):
        for pid, year in [("G1", "1935"), ("G2", "1938")]:
            self.person(pid, "Соколов Иван Антонович", born=year, died=year)
            self.relation("P2", pid, "parent")
        b = self.book()
        pair = next(r for r in b.study.pairs if r["a"] == "G1")
        self.assertIn("рождение", pair["issues"])
        self.assertTrue(any("родители" in item for item in pair["matches"]))
        self.assertIn("G2", b.order)

    def test_remarriage_and_half_siblings(self):
        self.person("W", "Речная Мария Ивановна")
        self.person("C", "Соколов Ян Антонович")
        for wife in ["P3", "W"]:
            self.relation("P2", wife, "partner")
        self.relation("P2", "C", "parent")
        self.relation("W", "C", "parent")
        self.relation("P1", "C", "sibling")
        b = self.book()
        self.assertEqual(set(b.parents["C"]), {"P2", "W"})
        self.assertNotIn("W", b.parents["P1"])

    def test_adoption_and_stepfather(self):
        self.person("A", "Лесной Борис Иванович")
        self.relation("A", "P3", "partner")
        self.relation("A", "P9", "adoption")
        b = self.book()
        self.assertNotIn("A", b.parents["P1"])
        self.assertNotIn("A", b.parents["P9"])
        self.assertNotIn("A", b.study.traits["P9"]["родители"])

    def test_related_spouses_share_ancestor(self):
        self.person("Z", "Орлов Пётр Глебович")
        self.relation("P2", "P3", "partner")
        self.relation("Z", "P4", "parent")
        self.relation("Z", "P7", "parent")
        b = self.book()
        self.assertEqual(b.order.count("Z"), 1)
        self.assertEqual(b.html().count('id="person-Z"'), 1)

    def test_patronymic_conflict_and_changed_surname(self):
        self.person("Z", "Соколова Нина Алексеевна")
        self.relation("P3", "Z", "sibling")
        pair = next(
            p for p in self.book().study.pairs if p["a"] == "P3" and p["b"] == "Z"
        )
        self.assertIn("отчество", pair["issues"])

    def test_dictionary_keeps_ambiguous_forms_separate(self):
        names = Names(
            {
                "X": {"name": "Лесной Александр"},
                "Y": {"name": "Лесной Александра"},
                "Z": {"name": "Лесной Саша"},
            },
            [],
            [],
        )
        self.assertEqual(names.pairs([]), [("X", "Z"), ("Y", "Z")])
        self.assertEqual(fold("Вѣтровъ"), "ветров")
        self.assertEqual(fold("Илія"), "илия")

    def test_transliteration_and_different_surnames(self):
        names = Names(
            {
                "A": {"name": "Ветровъ Никола"},
                "B": {"name": "Vetrov Nikolai"},
                "C": {"name": "Ветлов Николай"},
            },
            [],
            [],
        )
        self.assertEqual(names.pairs([]), [("A", "B")])
        self.assertIn(("A", "C"), names.pairs([["C", "A"]]))

    def test_repeated_participant(self):
        book = self.book()
        self.assertEqual(len(book.study.network["P3"]["P2"]), 2)
        self.assertFalse(book.study.traits["P3"]["супруги"])
        self.assertIn("P2", book.study.life)

    def test_current_and_historical_name(self):
        html = self.book().html()
        for term in [
            "Малые Липы",
            "Липовый Лог",
            "Липовский",
            "Лесная",
            "Учебный архив округа",
            "Исчезнувший хутор",
        ]:
            self.assertIn(term, html)

    def test_intersecting_age_estimates(self):
        study = self.book().study
        self.assertEqual(study.birth("P3"), Span(date(1912, 1, 1), date(1912, 6, 30)))
        self.assertIsNone(study.birth("P6"))
        self.assertIn("не пересекаются", study.notes["P6"][0])

    def test_changed_household(self):
        html = self.book().html()
        for phrase in [
            "Изменился номер",
            "Без записи",
            "Другое написание",
            "Возраст расходится",
        ]:
            self.assertIn(phrase, html)
        self.assertNotIn("умерла в 1921", html)

    def test_parallel_events_and_absence(self):
        self.r["events"][1]["date"] = "1938-09-01"
        notes = " ".join(self.book().study.notes["P3"])
        self.assertIn("разных местах", notes)
        self.assertIn("Пробел", notes)
        self.r["events"][1]["presence"] = False
        self.assertNotIn("разных местах", " ".join(self.book().study.notes["P3"]))

    def test_missing_link_and_priorities(self):
        self.d["links"] = [r for r in self.d["links"] if r["a"] != "P3"]
        self.relation("P2", "P3", "partner")
        tasks = self.book().study.tasks
        self.assertTrue(
            any(r["person"] == "P1" and "родител" in r["text"] for r in tasks)
        )
        self.assertGreater(tasks[0]["rank"], tasks[-1]["rank"])
        self.assertEqual(tasks[0]["priority"], "Очень высокий")

    def test_coverage_states_and_loss(self):
        self.assertEqual(
            {state for state, _ in self.book().study.matrix["L1"].values()},
            {"read", "partial", "lost", "blocked", "unknown"},
        )
        self.r["survey"][3]["refs"] = ["S4"]
        with self.assertRaisesRegex(ValueError, "Утрата"):
            self.book()

    def test_subset_is_not_complete(self):
        self.r["survey"][0]["full_scope"] = False
        with self.assertRaisesRegex(ValueError, "Полнота"):
            self.book()

    def test_invalid_geography(self):
        for value in [91, True, float("nan")]:
            self.r["places"][0]["lat"] = value
            with self.assertRaisesRegex(ValueError, "координаты"):
                self.book()

    def test_privacy(self):
        self.r["places"][0]["aliases"] = ["test@example.org"]
        with self.assertRaisesRegex(ValueError, "контакты"):
            self.book()

    def test_compatible_upgrade(self):
        before = deepcopy(self.d)
        before.pop("research")
        before["schema"] = "1.1"
        preserve(before, self.d)
        with self.assertRaises(ValueError):
            preserve(self.d, before)
        book = Book(self.path, before)
        self.assertNotIn('id="survey"', book.html())

    def test_interactive_links(self):
        path = self.path / "sample.htm"
        path.write_text(self.book().html(), encoding="utf8")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            page = browser.new_page(
                offline=True, viewport={"width": 390, "height": 844}
            )
            page.goto(path.as_uri())
            self.assertEqual(page.evaluate("audit()"), [])
            page.select_option("#places-filter", "P3")
            self.assertEqual(page.locator(".atlas a.muted").count(), 1)
            page.locator(".atlas a").first.click()
            self.assertTrue(page.url.endswith("#place-L1"))
            page.locator(".fan rect").first.click()
            self.assertIn("#contact-", page.url)
            self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
            browser.close()

    def test_project_surname_variants(self):
        self.d["people"][-1]["name"] = "Ветлова Нина П."
        self.r["spellings"].pop()
        self.assertFalse(self.book().study.pairs)
        self.r["surnames"] = [["Ветлова", "Ветрова"]]
        self.assertIn("фамилия · вариант", self.book().study.pairs[0]["matches"])
        self.assertNotIn("K1", self.book().order)

    def test_missing_generation_does_not_add_edge(self):
        self.person("Older", "Соколов Иван Павлович", born="1810")
        self.d["people"][-1].update(
            status="candidate", question="Кто связывает две записи?"
        )
        self.r["compare"] = [["P4", "Older"]]
        b = self.book()
        self.assertNotIn("Older", b.order)
        self.assertEqual(b.parents["P4"], [])
        self.assertTrue(
            any(t["person"] == "P4" and "родител" in t["text"] for t in b.study.tasks)
        )

    def test_new_project_no_empty_chapters(self):
        self.d.update(
            research={},
            people=self.d["people"][:1],
            links=[],
            log=[],
            hypotheses=[],
            coverage=[],
            entries=[],
            media=[],
        )
        html = self.book().html()
        for topic in [
            "geography",
            "households",
            "matches",
            "names",
            "survey",
            "ages",
            "neighbors",
        ]:
            self.assertNotIn(f'id="{topic}"', html)

    def test_no_double_count_for_one_series(self):
        self.r["survey"].append({**self.r["survey"][0], "year": 1940})
        with self.assertRaisesRegex(ValueError, "отдельные серии"):
            self.book()

    def test_research_anchors(self):
        html = self.book().html()
        for code in (
            "timeline",
            "geography",
            "households",
            "ages",
            "names",
            "neighbors",
            "matches",
            "tasks",
            "survey",
        ):
            self.assertEqual(html.count(f'id="{code}"'), 1)
            self.assertIn(f'href="#{code}"', html)

    def test_household_new_member(self):
        self.r["households"][-1]["members"].append(
            {"person": "P2", "name": "Антон", "role": "Работник"}
        )
        self.assertIn("Впервые в этой паре", self.book().html())
