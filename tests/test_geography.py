"""Проверки на вымышленных данных. Поиск не обращается к архивам и почте."""

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

SKILL = Path(__file__).resolve().parents[1] / "skills/empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))
from book import Book, read_project
from geography import candidates, communities, distance, history, names, neighbors
from holdings import archives, guide
from inventories import extract, match, rows
from planner import investigate
from register import COLUMNS


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "media").mkdir()
        shutil.copy(SKILL / "assets/note.png", self.root / "media")
        self.d = json.loads((SKILL / "assets/example.json").read_text(encoding="utf8"))
        self.r = self.d["research"]
        self.target = self.r["targets"][0]
        self.first = self.r["places"][0]

    def study(self):
        return Book(self.root, self.d).study

    def test_years_and_unknown(self):
        self.assertEqual(names(self.first, 1917)[0], "Малые Липы")
        self.assertFalse(history(self.first, 1918))
        self.assertEqual(history(self.first, 1931)[0]["name"], "Липовый Лог")
        self.first["history"].append(
            dict(self.first["history"][0], district="Другой уезд")
        )
        self.assertEqual(len(history(self.first, 1910)), 2)

    def test_community(self):
        self.assertEqual(len(communities(self.r, self.first, 1910, "Православие")), 1)
        self.assertFalse(communities(self.r, self.first, 1910, "Иудаизм"))
        self.assertFalse(communities(self.r, self.first, 1932))
        self.r["parishes"][0]["places"].append("BAD")
        with self.assertRaises(ValueError):
            self.study()

    def test_road_before_proximity(self):
        self.r["places"][1].update(lat=55.221, lon=42.561)
        self.assertEqual(neighbors(self.study(), "L1", 1938)[0]["place"], "L4")
        self.assertEqual(neighbors(self.study(), "L1", 1911)[0]["place"], "L2")
        self.assertIsNone(distance({}, self.first))
        self.assertAlmostEqual(
            distance({"lat": 0, "lon": 179.5}, {"lat": 0, "lon": -179.5}),
            111.2,
            delta=0.1,
        )

    def test_unknown_hamlet(self):
        ranked = candidates(
            self.study().places, 1938, ["переправой", "начальная школа"], ["Слобода"]
        )
        self.assertEqual(ranked[0]["place"], "L4")
        self.assertEqual(len(ranked[0]["matched"]), 2)
        self.assertIn("S4", ranked[0]["refs"])
        self.assertTrue(ranked[-1]["against"])
        self.assertNotIn(
            "начальная школа",
            candidates(self.study().places, 1920, ["начальная школа"])[0]["matched"],
        )

    def test_rank_and_filters(self):
        selected = archives(self.study(), "L2", 1911, "Браки")
        self.assertEqual([r["id"] for r in selected], ["A1", "A2"])
        self.r["repositories"][0]["faith"] = "Ислам"
        self.assertEqual(
            len(archives(self.study(), "L2", 1911, "Браки", "Православие")), 1
        )
        self.assertFalse(archives(self.study(), "L2", 1918, "Браки"))

    def test_search_aliases_and_no_person(self):
        result = investigate(self.study(), dict(self.target, kind="Рождения"))
        q = result["queries"]["copies"]
        self.assertEqual(len(q), 10)
        for items in q.values():
            self.assertIn("Ф. 9, оп. 1, д. 3", " ".join(items))
            self.assertNotIn("Ветров", " ".join(items))
        self.assertEqual(result["state"], "available")
        self.assertEqual(investigate(self.study(), self.target)["state"], "listed")

    def test_separate_faith(self):
        self.r["holdings"][0]["faith"] = "Православие"
        q = dict(self.target, kind="Рождения", faith="Ислам")
        result = investigate(self.study(), q)
        self.assertFalse(result["cases"])
        self.assertEqual(result["state"], "unknown")
        self.r["holdings"].append(
            dict(self.r["holdings"][0], case="55", faith="Ислам", opened=False)
        )
        self.assertEqual(investigate(self.study(), q)["state"], "listed")

    def test_new_copy_against_reading(self):
        self.r["holdings"][1].update(places=["L1"], years=[1912], kinds=["Рождения"])
        self.assertEqual(self.study().matrix["L1"][1912, "Рождения"][0], "read")

    def test_year_coverage_not_interpolated(self):
        h = self.r["holdings"][0]
        h.update(years=[1909, 1911], opened=False)
        m = self.study().matrix["L2"]
        self.assertNotIn((1910, "Рождения"), m)
        self.assertEqual(m[1911, "Рождения"][0], "listed")
        h["copies"] = [
            {
                "images": "yes",
                "opened": True,
                "access": "free",
                "name": "Снимки",
                "refs": ["S11"],
            }
        ]
        self.assertEqual(self.study().matrix["L2"][1911, "Рождения"][0], "available")
        h["copies"][0]["images"] = "unknown"
        with self.assertRaises(ValueError):
            self.study()

    def test_contradiction_not_erased(self):
        self.r["holdings"][1].update(places=["L1"], years=[1913])
        state, row = self.study().matrix["L1"][1913, "Браки"]
        self.assertEqual(state, "disputed")
        self.assertEqual(set(row["refs"]), {"S10", "S11"})

    def test_reviewed_scope(self):
        self.target.update(place="L1", year=1912, kind="Рождения")

        def tasks():
            return [
                r for r in self.study().tasks if r["text"].endswith("1912 · Рождения")
            ]

        self.assertFalse(tasks())
        self.target.update(unresolved=True)
        self.assertEqual(len(tasks()), 1)
        self.target["status"] = "paused"
        self.assertFalse(tasks())

    def test_new_event_and_deduplication(self):
        self.r["events"][0]["search"] = {"kind": "Браки", "year": 1911}
        other = dict(self.target, place="L1", person="P3")
        del other["faith"]
        self.r["targets"].append(other)
        self.assertEqual(
            len(
                [
                    t
                    for t in self.study().tasks
                    if t["text"] == "Липовый Лог · 1911 · Браки"
                ]
            ),
            1,
        )
        self.r["targets"][-1]["status"] = "done"
        self.assertFalse(
            any(t["text"] == "Липовый Лог · 1911 · Браки" for t in self.study().tasks)
        )

    def test_private_registry(self):
        self.target.update(free_checked=True, requests=["Q1"])
        (self.root / "family.json").write_text(json.dumps(self.d), encoding="utf8")
        (self.root / "history").mkdir()
        with (self.root / "requests.csv").open("w", encoding="utf8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerow(
                {
                    "request_id": "Q1",
                    "institution": "Частный архив",
                    "status": "Ожидаем ответ",
                    "event_type": "Отправка",
                    "event_id": "E1",
                    "question": "Скрытый вопрос",
                    "thread_ref": "private-abc",
                }
            )
        book, notes = read_project(self.root)
        self.assertIn("Не повторять отправку", notes)
        self.assertNotIn("Предложить проект обращения", notes)
        for token in ("Скрытый вопрос", "private-abc"):
            self.assertNotIn(token, book.html())

    def test_eras(self):
        self.assertEqual(
            len(
                {
                    guide(y, "Смерти")["era"]
                    for y in (1620, 1799, 1835, 1901, 1920, 1945, 1960)
                }
            ),
            7,
        )
        self.assertIn("гильдейские", guide(1890, "Работа", "купцы")["estate"])
        self.assertGreater(len(guide(1900, "Браки")["alternatives"]), 1)

    def test_privacy_and_proofs(self):
        before = deepcopy(self.r)
        self.r["places"][0]["details"][0]["text"] = "data@example.org"
        with self.assertRaises(ValueError):
            self.study()
        self.d["research"] = before
        before["routes"][0]["refs"] = ["S4"]
        with self.assertRaises(ValueError):
            self.study()

    def test_offline_filters(self):
        file = self.root / "test.htm"
        file.write_text(self.study().book.html(), encoding="utf8")
        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            page = browser.new_page(
                offline=True, viewport={"width": 390, "height": 844}
            )
            page.set_default_timeout(4000)
            page.goto(file.as_uri() + "#geography")
            page.locator("#map-year").fill("1912")
            self.assertIn("Малые Липы", page.locator(".keys a").first.inner_text())
            self.assertEqual(page.locator(".journey:not(.off)").count(), 0)
            page.select_option("#map-kind", label="Крещение")
            page.select_option("#map-branch", label="Материнская")
            page.select_option("#map-name", label="Ветрова")
            self.assertEqual(page.locator("#map-list a").count(), 1)
            page.select_option("#places-filter", "P5")
            self.assertEqual(page.locator("#map-list a").count(), 0)
            page.locator("#map-reset").click()
            self.assertEqual(page.locator(".journey:not(.off)").count(), 2)
            self.assertEqual(page.locator(".journey.possible").count(), 1)
            self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
            self.assertFalse(page.evaluate("audit()"))
            browser.close()


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.header = [
            "Фонд",
            "Опись",
            "№ дела",
            "Заголовок дела",
            "Годы",
            "Листов",
            "Оцифровка",
        ]
        self.row = [
            "Р-82",
            "4",
            "11а",
            "Книга Троицкой церкви села Бѣлое",
            "1882–1885",
            "64",
            "Да",
        ]

    def parsed(self, path):
        data = list(extract(rows(path)))
        self.assertEqual(data[0]["case"], "11а")
        self.assertEqual(data[0]["pages"], "64")
        self.assertEqual(data[0]["institutions"], "Троицкой церкви")
        self.assertEqual(data[0]["places"], "Бѣлое")
        self.assertEqual(data[0]["years"], [1882, 1885])
        self.assertEqual(match(data[0], "Белое"), "совпадение")
        self.assertEqual(match(data[0], "Билое"), "проверить написание")
        self.assertIsNone(match(data[0], "11б"))
        self.assertEqual(data[0]["raw"], self.row)
        return data

    def test_csv_dialects(self):
        for sep in ",;\t":
            path = self.folder / "test.csv"
            with path.open("w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f, delimiter=sep).writerows([self.header, self.row])
            self.parsed(path)

    def test_html(self):
        file = self.folder / "list.htm"
        file.write_text(
            "<table>"
            + "".join(
                "<tr>" + "".join("<td>" + v + "</td>" for v in row) + "</tr>"
                for row in (self.header, self.row)
            )
            + "</table>",
            encoding="utf8",
        )
        self.parsed(file)

    @unittest.skipUnless(find_spec("openpyxl"), "Требуется openpyxl")
    def test_spreadsheet(self):
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.append(self.header)
        sheet.append(self.row)
        file = self.folder / "items.xlsx"
        book.save(file)
        self.parsed(file)

    @unittest.skipUnless(find_spec("defusedxml"), "Требуется defusedxml")
    def test_document(self):
        file = self.folder / "items.docx"
        with ZipFile(file, "w") as z:
            table = "".join(
                "<w:tr>"
                + "".join(
                    "<w:tc><w:p><w:r><w:t>" + v + "</w:t></w:r></w:p></w:tc>"
                    for v in row
                )
                + "</w:tr>"
                for row in (self.header, self.row)
            )
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:tbl>'
                + table
                + "</w:tbl></w:body></w:document>",
            )
        self.parsed(file)

    def test_pdf(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        doc = PdfWriter()
        page = doc.add_blank_page(width=300, height=300)
        content = DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 10 20 Td (Title 1880-1890) Tj ET")
        font = DictionaryObject(
            {
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Type"): NameObject("/Font"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        page[NameObject("/Contents")] = content
        doc.add_blank_page(width=300, height=300)
        file = self.folder / "test.pdf"
        doc.write(file)
        data = list(extract(rows(file)))
        self.assertEqual(data[0]["years"], [1880, 1890])
        self.assertIn("требуется распознавание", data[-1]["at"])

    @unittest.skipUnless(os.getenv("TESSDATA_TEST"), "Для снимков нужна модель rus")
    def test_ocr(self):
        data = list(
            extract(rows(SKILL / "assets/note.png", Path(os.environ["TESSDATA_TEST"])))
        )
        self.assertTrue(any(row.get("years") == [1938] for row in data))

    def test_signature_is_not_year(self):
        data = list(
            extract([("1", ["Ф. 1756. Оп. 2. Д. 1875. Переписка за 1909 год."])])
        )
        self.assertEqual(data[0]["years"], [1909])

    def test_no_ordinal_as_case(self):
        data = list(
            extract(
                [
                    ("1", ["№ п/п", "Заголовок дела", "Годы"]),
                    ("2", ["2", "Книга", "1864"]),
                ]
            )
        )
        self.assertNotIn("case", data[0])

    def test_text(self):
        data = list(extract([("Л. 1", ["Ф. Р-7. Оп. 2. Д. 15а. Книга 1898, 65 л."])]))
        self.assertEqual(
            [data[0][k] for k in ("fund", "inventory", "case", "pages")],
            ["Р-7", "2", "15а", "65"],
        )
