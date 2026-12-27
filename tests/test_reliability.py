"""Только вымышленная семья. Ошибки вносятся в отдельный проект каждого теста."""

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

SKILL = Path(__file__).resolve().parents[1] / "skills" / "empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))
import workspace
from book import Book, build, continuation, read_project
from chronology import UNKNOWN, parse_estimate
from project import start
from register import ORIGINAL


class Reliability(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.folder = self.base / "project"
        start(self.folder, "Я")
        self.draft = self.folder / "draft"
        self.file = self.folder / "family.json"
        self.example = (SKILL / "assets/example.json").read_bytes()
        shutil.copy(SKILL / "assets/note.png", self.folder / "media/note.png")
        self.data = json.loads(self.example)
        self.child, self.parent = self.data["people"][:2]
        self.edge = self.data["links"][0]
        self.series = self.data["coverage"][0]

    def book(self):
        return Book(self.folder, self.data)

    def begin(self):
        self.file.write_bytes(self.example)
        return workspace.begin(self.folder)

    def test_required_fields(self):
        for obj, key in [
            (self.child, "category"),
            (self.edge, "method"),
            (self.data["sources"][0], "origin"),
            (self.data, "schema"),
        ]:
            with self.subTest(key=key):
                original = obj.pop(key)
                with self.assertRaises(ValueError):
                    self.book()
                obj[key] = original

    def test_field_override(self):
        self.child["evidence"] = {
            "born": {"refs": ["S4"], "category": "lead", "verify": "Сверить год."}
        }
        with self.assertRaisesRegex(ValueError, "сомнительное"):
            self.book()
        self.child["uncertain"] = ["born"]
        self.assertIn("Сверить год.", self.book().html())

    def test_category_requires_evidence(self):
        for category, refs in [
            ("record", ["S4"]),
            ("family", ["S2"]),
            ("conflict", ["S2"]),
            ("guess", ["S2"]),
        ]:
            self.child.update(category=category, refs=refs, verify="Уточнить год.")
            with self.assertRaises(ValueError):
                self.book()

    def test_independence(self):
        self.edge["method"] = "indirect"
        for refs in [["S1", "S1"], ["S2", "S5"], ["S2", "S4"]]:
            self.edge["refs"] = refs
            with self.assertRaises(ValueError):
                self.book()
        self.edge["refs"] = ["S1", "S2"]
        self.book()
        self.data["sources"][1]["origin"] = "G1"
        with self.assertRaisesRegex(ValueError, "независимых"):
            self.book()

    def test_reference_cannot_replace_record(self):
        for kind in ["index", "family", "copy", "context"]:
            self.data["sources"][4]["kind"] = kind
            self.edge["refs"] = ["S5"]
            with self.assertRaisesRegex(ValueError, "независимых"):
                self.book()

    def test_alias_of_same_record(self):
        src = self.data["sources"][0]
        duplicate = dict(
            src, id="Sduplicate", origin="Gduplicate", title=" " + src["title"].upper()
        )
        self.data["sources"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "повтор"):
            self.book()
        duplicate["title"] = "Другой заголовок"
        src["url"] = duplicate["url"] = "https://example.org/1"
        with self.assertRaisesRegex(ValueError, "повтор"):
            self.book()

    def test_impossible_family(self):
        self.child["died"] = "1939"
        self.parent["born"] = "1940"
        with self.assertRaisesRegex(ValueError, r"(?s)CHR001.*CHR002"):
            self.book()

    def test_intervals(self):
        self.child.update(born="1936–1940", died="1938")
        self.assertTrue(any("CHR007" in s for s in self.book().audit.warnings))
        self.child["died"] = "до 1936"
        with self.assertRaisesRegex(ValueError, "CHR001"):
            self.book()
        self.assertEqual(parse_estimate("после 1900").first.year, 1901)
        self.assertEqual(parse_estimate("1904-02").last.day, 29)
        for value in [
            "около 1900",
            "29.02.1900",
            "1916–1900",
            "01.01.1918 ст. ст.",
            "1895 или 1905",
        ]:
            self.assertEqual(parse_estimate(value), UNKNOWN)

    def test_age_warnings(self):
        self.parent.update(born="1930", died="1935")
        self.child["died"] = "2055"
        self.data["limits"] = {"max_parent_age": 24}
        warnings = " ".join(self.book().audit.warnings)
        for code in ["CHR003", "CHR004", "CHR005", "CHR006"]:
            self.assertIn(code, warnings)

    def test_same_year_and_guardian(self):
        self.child.update(died="1940")
        self.parent["born"] = "1942"
        for kind in ["guardian", "adoption"]:
            self.edge["kind"] = kind
            self.book()

    def test_unknown_and_uncertain(self):
        self.child.update(died="1900", uncertain=["died"])
        self.assertIn("P1 · died", " ".join(self.book().audit.warnings))

    def test_coverage(self):
        series = self.book().audit.series["S2"]
        self.assertEqual(series.pending, {3, 4, 5})
        self.assertEqual(series.roles, {"Фамилия": 2, "Должность": 1})
        self.assertIn("3–5", series.summary())
        self.series["complete"] = True
        with self.assertRaisesRegex(ValueError, "полнота"):
            self.book()
        self.series["frames"] = self.series["frames"][:2]
        self.series["total"] = 2
        self.assertFalse(self.book().audit.series["S2"].pending)

    def test_false_completion(self):
        frame = self.series["frames"][1]
        for key, val in [
            ("n", 1),
            ("n", 6),
            ("roles", ["Фамилия"]),
            ("status", "blocked"),
            ("result", ""),
        ]:
            old = frame[key]
            frame[key] = val
            with self.assertRaises(ValueError):
                self.book()
            frame[key] = old

    def test_revision_chain(self):
        revision = self.data["hypotheses"][-1]
        self.assertEqual(self.book().audit.latest["H1"]["id"], "D2")
        revision["status"] = "confirmed"
        with self.assertRaises(ValueError):
            self.book()
        revision["status"] = "rejected"
        self.book()
        for key, val in [
            ("id", "D1"),
            ("date", "1900-01-01"),
            ("supersedes", "D0"),
            ("refs", []),
        ]:
            old = revision[key]
            revision[key] = val
            with self.assertRaises(ValueError):
                self.book()
            revision[key] = old

    def test_history_cannot_disappear(self):
        previous = json.loads(self.example)
        for key in ["hypotheses", "log", "coverage", "schema"]:
            original = self.data.pop(key)
            with self.assertRaises(ValueError):
                workspace.preserve(previous, self.data)
            self.data[key] = original

    def test_private_notes(self):
        # Сохраняем проверку совместимости с исходными 17 столбцами.
        (self.folder / "requests.csv").write_text(ORIGINAL + "\n")
        self.begin()
        note = "Закрытая пометка"
        (self.draft / "notes/next.md").write_text(note)
        path = self.draft / "requests.csv"
        with path.open("a", newline="") as file:
            for status in ["Ранее", "Ожидаем"]:
                csv.writer(file).writerow(
                    ["R1", status, "", "Музей", *([""] * 5), status, *([""] * 7)]
                )
        book, notes = read_project(self.folder, True)
        for fragment in [note, "Музей", "Ожидаем", "Кадр 3 · Должность", "D2", "K1"]:
            self.assertIn(fragment, notes)
        self.assertNotIn("Ранее", notes)
        self.assertNotIn(note, book.html())

    def test_snapshot_and_recovery(self):
        (self.folder / "letters/private").write_text("Личное")
        archive = self.begin()
        (self.draft / "family.json").write_text("{}")
        target = self.base / "recovered"
        workspace.restore(archive, target)
        self.assertEqual((target / "family.json").read_bytes(), self.example)
        self.assertEqual(
            (target / "media/note.png").read_bytes(),
            (SKILL / "assets/note.png").read_bytes(),
        )
        self.assertFalse((target / "letters/private").exists())
        with self.assertRaises(ValueError):
            workspace.restore(archive, target)
        with self.assertRaises(ValueError):
            self.begin()

    def test_stale_draft(self):
        self.begin()
        self.file.write_bytes(self.example + b"\n")
        with self.assertRaisesRegex(ValueError, "изменился"):
            read_project(self.folder, True)
        self.assertEqual((self.draft / "family.json").read_bytes(), self.example)

    def test_unsafe_restore(self):
        archive = self.base / "bad.zip"
        with ZipFile(archive, "w") as file:
            file.writestr("family.json", "{}")
            file.writestr("media/../../escape", "bad")
        with self.assertRaises(ValueError):
            workspace.restore(archive, self.base / "out")
        self.assertFalse((self.base / "escape").exists())

    def test_symlink(self):
        (self.folder / "media/alias").symlink_to(self.file)
        with self.assertRaisesRegex(ValueError, "Ссылка"):
            self.begin()

    def test_reject_damaged_csv(self):
        self.begin()
        (self.draft / "requests.csv").write_text("")
        with self.assertRaisesRegex(ValueError, "столбцы"):
            read_project(self.folder, True)

    def test_rollback(self):
        self.begin()
        work = self.base / "temp"
        work.mkdir()
        changes = {}
        for name in workspace.OUTPUTS:
            (self.folder / name).write_bytes(b"old")
            file = work / name
            file.write_bytes(b"new")
            changes[name] = file
        original = os.replace

        def replace(src, dest):
            if dest == self.folder / "book.pdf":
                raise OSError("Сбой")
            original(src, dest)

        with (
            patch.object(workspace.os, "replace", side_effect=replace),
            self.assertRaisesRegex(OSError, "Сбой"),
        ):
            workspace.publish(self.folder, work, changes, self.draft)
        for name in workspace.OUTPUTS:
            self.assertEqual((self.folder / name).read_bytes(), b"old")
        self.assertTrue(self.draft.exists())

    def test_apply_and_restart(self):
        self.begin()
        self.data["title"] = "Пробная книга"
        path = self.draft / "family.json"
        path.write_text(json.dumps(self.data))
        build(self.folder, os.environ.get("BROWSER_PATH"), apply=True)
        self.assertFalse(self.draft.exists())
        self.assertEqual(json.loads(self.file.read_bytes()), self.data)
        self.assertEqual(
            (self.folder / "notes/resume.md").read_text(), read_project(self.folder)[1]
        )
        self.data["hypotheses"].clear()
        self.file.write_text(json.dumps(self.data))
        with self.assertRaisesRegex(ValueError, "hypotheses"):
            read_project(self.folder)

    def test_legacy_stays_unclassified(self):
        for k in ["schema", "coverage", "hypotheses", "research"]:
            self.data.pop(k)
        for item in [
            *self.data["people"],
            *self.data["entries"],
            *self.data["sources"],
            *self.data["links"],
        ]:
            for key in [
                "category",
                "facts",
                "evidence",
                "origin",
                "method",
                "reason",
                "verify",
            ]:
                item.pop(key, None)
        original = json.loads(json.dumps(self.data))
        book = self.book()
        self.assertIn("Формат 1.0", book.audit.warnings[0])
        self.assertNotIn("Прямая запись", book.html())
        self.assertEqual(self.data, original)

    def test_failed_edition_keeps_draft(self):
        self.begin()
        work = self.base / "temp"
        work.mkdir()
        with (
            patch.object(workspace, "snapshot", side_effect=OSError("Нет места")),
            self.assertRaisesRegex(OSError, "Нет места"),
        ):
            workspace.publish(
                self.folder,
                work,
                {"family.json": self.draft / "family.json"},
                self.draft,
            )
        self.assertEqual(self.file.read_bytes(), self.example)
        self.assertTrue(self.draft.exists())

    def test_partial_write_on_interruption(self):
        self.begin()
        self.assertIn("Незавершённый черновик", continuation(self.folder))
        (self.draft / "family.json").write_text("{")
        notes = continuation(self.folder)
        self.assertIn("только основная версия", notes)
        self.assertIn("Кадр 3", notes)
        self.assertEqual((self.draft / "family.json").read_text(), "{")

    def test_missing_tail_cannot_be_hidden(self):
        previous = json.loads(self.example)
        previous["coverage"][0]["total"] += 1
        with self.assertRaisesRegex(ValueError, "границы"):
            workspace.preserve(previous, self.data)
