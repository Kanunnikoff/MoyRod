"""Учебные письма. В тестах нет почтового соединения, отправок или платежей."""

import io
import json
import mailbox
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from openpyxl import load_workbook
from playwright.sync_api import sync_playwright
from pypdf import PdfReader

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
ASSETS = SKILL / "assets"
sys.path.insert(0, str(SKILL / "scripts"))

import attachments
import correspondence
import dashboard
import deadlines
import duplicates
import expenses
import institutions
import mailbox_import as mail
import office
import project
import reassessment
import responses
import workspace
from book import read_project
from register import COLUMNS

TODAY = date(2026, 12, 23)


def event(n, kind, state, **fields):
    return {
        **dict.fromkeys(COLUMNS, ""),
        "request_id": "Q1",
        "event_id": str(n),
        "date": TODAY.isoformat(),
        "event_type": kind,
        "status": state,
        "institution": "Музей",
        "question": "Список учеников",
        **fields,
    }


def history(**fields):
    return event(
        1,
        "история",
        "частичный ответ",
        answer="Есть сведения за 1938 год",
        message_ref="M1",
        **fields,
    )


def message(mid="a", body="Записи не обнаружены", parent=None):
    letter = EmailMessage()
    letter["Subject"] = "Списки учеников"
    letter["Message-ID"] = f"<{mid}@example.org>"
    if parent:
        letter["In-Reply-To"] = f"<{parent}@example.org>"
    letter.set_content(body)
    return letter


class Rules(unittest.TestCase):
    def test_letter_library(self):
        library = correspondence.LIBRARY
        self.assertEqual((len(library["topics"]), len(library["languages"])), (29, 12))
        for topic in library["topics"]:
            self.assertTrue(correspondence.letter(topic, "ru", "Село")["check"])
        for lang in library["languages"]:
            self.assertIn(
                "XYZ", correspondence.letter("school", lang, "ABC", "XYZ")["text"]
            )
        with self.assertRaises(ValueError):
            correspondence.letter("photo", "de", "ABC")

    def test_russian_correspondence_layout(self):
        # Два связанных предложения остаются вместе, авторский текст и подпись
        # сохраняются дословно. В ответе не повторяем вступление первого письма.
        context = "Ищу школьную летопись. Год известен со слов родных."
        request = "Подскажите, пожалуйста, есть ли у Вас опись?"
        signature = "И. П. Примеров"
        for topic in ("school", "clarify", "thanks", "follow"):
            letter = correspondence.letter(topic, "ru", context, request, signature)
            blocks = letter["text"].split("\n\n")
            self.assertTrue(all(block.strip() for block in blocks))
            self.assertTrue(blocks[1].endswith(context))
            if topic != "school":
                self.assertEqual(blocks[1], context)
            self.assertEqual(blocks[2], request)
            self.assertEqual(blocks[-1].splitlines()[-1], signature)

    def test_military_inquiry_keeps_risk_check_private(self):
        for topic in ("service", "draft", "grave"):
            with self.subTest(topic=topic):
                context = "Ищу сведения о родственнике."
                body = "Подскажите, пожалуйста, где хранится опись?"
                original = correspondence.LIBRARY["topics"][topic][2]
                draft = correspondence.letter(topic, "ru", context, body)
                self.assertTrue(draft["check"].startswith(original))
                self.assertIn("мобилизац", draft["check"])
                self.assertNotIn("мобилизац", draft["text"])
                self.assertIn(body, draft["text"].split("\n\n"))
                self.assertEqual(correspondence.LIBRARY["topics"][topic][2], original)
        civil = correspondence.letter("school", "ru", "Учебный пример")
        self.assertEqual(civil["check"], correspondence.LIBRARY["topics"]["school"][2])

    def test_legacy(self):
        old = event(1, "старый этап", "ищем")
        self.assertEqual(correspondence.current([old], 1)["Q1"], old)
        with self.assertRaises(ValueError):
            correspondence.current([old], 0)

    def test_history_needs_evidence_and_valid_state(self):
        for row in (
            {**history(), "message_ref": ""},
            {**history(), "status": "черновик"},
            {**history(), "status": "закрыто"},
        ):
            with self.assertRaises(ValueError):
                correspondence.current([row], 0)

    def test_same_letter_after_history(self):
        reply = event(2, "ответ", "частичный ответ", answer="Текст", message_ref="M1")
        with self.assertRaises(ValueError):
            correspondence.current([history(), reply], 0)
        self.assertEqual(
            len(
                correspondence.current(
                    [history(), {**history(), "event_id": "2", "request_id": "Q2"}], 0
                )
            ),
            2,
        )

    def test_send_requires_evidence(self):
        draft = event(1, "черновик", "ожидает согласования")
        sent = event(2, "отправка", "отправлено", approval="A1", message_ref="M1")
        for rows in (
            [sent],
            [draft, {**sent, "approval": ""}],
            [draft, {**sent, "message_ref": ""}],
            [draft, {**sent, "event_type": "исправление", "answer": "Изменение"}],
        ):
            with self.assertRaises(ValueError):
                correspondence.current(rows, 0)
        self.assertEqual(correspondence.current([draft, sent], 0)["Q1"], sent)

    def test_receipt_after_response(self):
        for kind, state in [
            ("регистрация", "частичный ответ"),
            ("автоответ", "ожидаем ответ"),
            ("регистрация", "зарегистрировано"),
        ]:
            with self.assertRaises(ValueError):
                correspondence.current([history(), event(2, kind, state)], 0)

    def test_close_and_resume(self):
        close = event(2, "проверка", "закрыто", answer="Проверено")
        with self.assertRaises(ValueError):
            correspondence.current(
                [history(), close, event(3, "черновик", "черновик")], 0
            )
        correspondence.current(
            [history(), close, event(3, "возобновление", "запланировано")], 0
        )

    def test_multiple_conclusions(self):
        raw = "В фонде 5 за 1938 год записи не обнаружены.\nУточните отчество. Бесплатно.\n> Дело 7 за 1899 год утрачено."
        data = responses.inspect_text(raw)
        self.assertEqual(data["references"], ["фонде 5"])
        self.assertEqual(data["years"], ["1938"])
        self.assertEqual(
            [v["possible"] for v in data["hints"]], ["не найдено", "уточнение"]
        )
        self.assertEqual(
            responses.inspect_text("Ф. Р-35, оп. 3, д. 41а, л. 2")["references"],
            ["Ф. Р-35", "оп. 3", "д. 41а", "л. 2"],
        )

    def test_missing_and_lost_differ(self):
        data = responses.inspect_text(
            "На хранение не поступало. Другая книга утрачена."
        )
        self.assertEqual(
            [v["possible"] for v in data["hints"]], ["не поступало", "утрата"]
        )

    def test_answer_coverage(self):
        record = {
            "message": "A",
            "request": "Q",
            "coverage": "Только 1938",
            "result": "Не найдено",
            "next": "1939",
        }
        for rows in (
            [record, record],
            [{**record, "coverage": ""}],
            [{**record, "refs": ["S2"]}],
        ):
            with self.assertRaises(ValueError):
                responses.review(rows, {"Q": {}}, {})

    def test_deadlines(self):
        meta = {
            "dates": [
                {
                    "on": "2026-12-01",
                    "kind": "ссылка",
                    "task": "Проверить",
                    "done": True,
                },
                {"on": "2026-12-24", "kind": "счёт", "task": "Сверить"},
            ]
        }
        row = {"status": "ожидаем ответ"}
        self.assertEqual(deadlines.agenda(row, meta, TODAY)[0], 2)
        self.assertEqual(
            deadlines.agenda({**row, "next_date": "2026-12-22"}, meta, TODAY)[0], 0
        )
        self.assertEqual(deadlines.agenda({"status": "закрыто"}, meta, TODAY), (4, ""))
        with self.assertRaises(ValueError):
            deadlines.iso("2026-02-29")

    def test_money(self):
        ids = {"Q1": {}, "Q2": {}}
        cost = {
            "id": "B1",
            "requests": list(ids),
            "amount": "10.20",
            "currency": "EUR",
            "purpose": "Копии",
            "date": "2026-12-20",
            "stage": "счёт",
        }
        confirmed = {**cost, "stage": "согласовано", "approval": "A1"}
        paid = {**cost, "stage": "оплачено", "receipt": "R1"}
        rows = [
            cost,
            confirmed,
            paid,
            {**paid, "stage": "результат", "result": "Копии"},
            {**cost, "id": "B2", "currency": "RUB"},
        ]
        self.assertEqual(
            expenses.totals(rows, ids),
            {"EUR": {"оплачено": "10.20"}, "RUB": {"счёт": "10.20"}},
        )
        for items in (
            [cost, paid],
            [cost, confirmed, paid, paid],
            [cost, confirmed, {**paid, "amount": "12"}],
            [cost, {**confirmed, "approval": ""}],
            [cost, confirmed, {**paid, "receipt": ""}],
            [cost, confirmed, {**cost, "amount": "15"}, paid],
        ):
            with self.assertRaises(ValueError):
                expenses.totals(items, ids)

    def test_duplicates(self):
        row = {**history(), "thread_ref": "T1", "person_ids": "P1"}
        target = {
            **row,
            "request_id": "",
            "period": "1937–1940",
            "person_ids": "",
            "names": ["Фёдоров"],
        }
        hit = duplicates.suggest(
            target, {"Q1": row}, {"Q1": {"period": "1939–1941", "names": ["Федоров"]}}
        )[0]
        self.assertEqual(hit["thread"], "T1")
        self.assertIn("пересечение лет", hit["matches"])
        self.assertIn("вариант имени", hit["matches"])

    def test_no_false_captivity(self):
        self.assertEqual(institutions.plan({}, "приказ о выступлении"), [])
        self.assertTrue(institutions.plan({}, "попал в плен"))

    def test_route(self):
        data = json.loads((ASSETS / "desk.json").read_bytes())["institutions"]
        data[1]["links"] = [{**data[0]["links"][0], "to": "School", "type": "преемник"}]
        result = institutions.plan(
            institutions.directory(data), "Речная Слобода, учитель"
        )
        self.assertEqual([x["id"] for x in result[0]["path"]], ["School", "Archive"])
        self.assertEqual(result[0]["priority"], 1)
        data[0]["links"][0]["url"] = "https://example.org/?key=1"
        with self.assertRaises(ValueError):
            institutions.directory(data)

    def test_preserve(self):
        for key in ("answers", "restrictions", "expenses"):
            with self.assertRaises(ValueError):
                office.preserve_office(
                    {**office.blank([]), key: [{}]}, office.blank([])
                )


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.folder = self.path / "work"
        with redirect_stdout(io.StringIO()):
            project.start(self.folder, "Учебная семья")
        self.backup = workspace.begin(self.folder)
        self.draft = self.folder / "draft"
        self.cmd("init")
        self.file = self.path / "input.json"

    def cmd(self, command, **kw):
        return office.run(SimpleNamespace(command=command, folder=self.folder, **kw))

    def put(self, obj):
        self.file.write_bytes(office.encode(obj))
        return self.file

    def test_safe_attachment_names(self):
        save = attachments.Attachments(self.path, {})
        f = save.save("Школа".encode(), "../лист.txt")
        self.assertEqual(f["state"], "сохранено")
        self.assertNotIn("лист", f["file"])
        self.assertEqual(next(attachments.read(self.path / f["file"]))["text"], "Школа")
        self.assertEqual(save.save("Школа".encode(), "другое.txt")["state"], "повтор")
        save.remaining = 1
        self.assertEqual(save.save(b"AB", "a.txt")["state"], "лимит")

    def test_zip(self):
        for name in ("../a.txt", "a.zip", "c:/a.txt", "a.exe", "a.pdf"):
            raw = io.BytesIO()
            with ZipFile(raw, "w") as z:
                z.writestr(name, b"test")
            result = attachments.Attachments(self.path, {}).save(
                raw.getvalue(), "a.zip"
            )
            self.assertEqual(
                result["state"],
                "распаковано" if name == "a.pdf" else "архив требует ручной проверки",
            )

    def test_fingerprint(self):
        draft = {
            "recipient": "Музей",
            "subject": "Список",
            "text": "Текст",
            "channel": "Форма",
            "files": [str(self.put(1))],
        }
        a = correspondence.fingerprint(draft)
        self.put(2)
        self.assertNotEqual(a, correspondence.fingerprint(draft))

    def test_import(self):
        source = self.path / "a.eml"
        msg = message()
        msg.add_attachment(b"photo", maintype="image", subtype="png", filename="1.png")
        source.write_bytes(msg.as_bytes())

        def load():
            return mail.archive(self.folder, source, "архив")

        self.assertEqual(load()["added"], 1)
        self.assertEqual(load()["added"], 0)
        source.write_bytes(message(body="Иной ответ").as_bytes())
        self.assertEqual(load()["review"], 1)
        msg["X-Imported"] = "1"
        source.write_bytes(msg.as_bytes())
        self.assertEqual(load()["added"], 0)
        self.assertEqual(len(self.cmd("mail")), 2)
        self.assertFalse(any("sender" in r for r in self.cmd("mail")))

    def test_mbox(self):
        path = self.path / "a.mbox"
        box = mailbox.mbox(path)
        for m in [message("b", parent="a"), message("a"), message("c")]:
            box.add(m)
        box.close()
        self.assertEqual(mail.archive(self.folder, path, "архив")["added"], 3)
        rows = self.cmd("mail")
        self.assertEqual(rows[0]["thread"], rows[1]["thread"])
        self.assertNotEqual(rows[2]["thread"], rows[1]["thread"])

    def test_html(self):
        msg = message()
        msg.set_content(
            "<style>CSS</style><p>Запись</p><script>JS</script>", subtype="html"
        )
        info = mail.parse(
            msg.as_bytes(), attachments.Attachments(self.path, {}), "архив"
        )
        self.assertEqual(info["text"].strip(), "Запись")

    def test_empty_batch(self):
        path = self.path / "a.mbox"
        path.write_bytes(b"")
        with self.assertRaises(ValueError):
            mail.archive(self.folder, path, "архив")
        self.assertEqual(mail.catalogue(self.folder), [])

    def test_transaction(self):
        registry = self.draft / "requests.csv"
        before = registry.read_bytes()
        for row in (
            history(),
            {**history(), "event_id": "2", "request_id": "Q2", "answer": "=1+1"},
        ):
            with self.assertRaises(ValueError):
                self.cmd("event", file=self.put([history(), row]))
            self.assertEqual(registry.read_bytes(), before)
        self.cmd("event", file=self.put([history()]))
        self.assertEqual(len(self.cmd("report")["rows"]), 1)

    def test_baseline(self):
        (self.draft / "office.json").write_bytes(office.encode(office.blank([{}])))
        with self.assertRaises(ValueError):
            self.cmd("report")

    def test_unknown_person(self):
        with self.assertRaises(ValueError):
            self.cmd("event", file=self.put([history(person_ids="P900")]))

    def test_unrelated_response(self):
        self.cmd("event", file=self.put([history()]))
        info = office.blank([])
        info["answers"] = [
            {
                "message": "M2",
                "request": "Q1",
                "coverage": "1938",
                "result": "Нет",
                "next": "1939",
            }
        ]
        (self.draft / "office.json").write_bytes(office.encode(info))
        with self.assertRaises(ValueError):
            self.cmd("report")

    def test_old_scan(self):
        scans = self.folder / "notes/scans"
        scans.mkdir()
        (scans / "1.json").write_bytes(office.encode({"text": "Фёдоров"}))
        result = self.cmd("search", terms=["Федоров"])
        self.assertEqual(result, [{"term": "Федоров", "at": "scans/1.json/text"}])

    def test_preview(self):
        self.cmd("event", file=self.put([history()]))
        data = {
            "request": "Q1",
            "date": "2026-12-24",
            "source": {
                "id": "S2",
                "origin": "G2",
                "title": "Учебная справка",
                "kind": "record",
                "locator": "Лист 2",
            },
            "summary": "Нет записи за 1938 год.",
            "next": "Проверить 1939 год",
            "findings": [],
            "terms": ["семья"],
        }
        preview = self.cmd("preview", file=self.put(data))
        self.assertEqual(preview["source"], data["source"])
        self.assertTrue(preview["matches"])
        self.assertFalse(preview["draft_updated"])
        json.dumps(preview)
        with self.assertRaises(ValueError):
            self.cmd(
                "accept",
                file=self.put({**data, "next": "Другое"}),
                review=preview["review"],
            )
        self.cmd("accept", file=self.put(data), review=preview["review"])
        with self.assertRaises(ValueError):
            self.cmd("accept", file=self.file, review=preview["review"])
        self.assertEqual(len(read_project(self.folder, True)[0].sources), 2)
        self.assertEqual(len(read_project(self.folder)[0].sources), 1)

    def test_conflict_and_relationship(self):
        book = read_project(self.folder, True)[0]
        data = {
            "source": {
                "id": "S2",
                "origin": "G2",
                "title": "Приказ",
                "kind": "record",
                "locator": "Лист 1",
            },
            "date": "2026-12-23",
            "summary": "Иное чтение",
            "next": "Сверить",
            "findings": [
                {
                    "person": "P1",
                    "field": "name",
                    "value": "Другое имя",
                    "explanation": "Чтение",
                    "verify": "Сверить",
                }
            ],
        }
        new, changes = reassessment.changes(book.d, data)
        self.assertEqual(new["people"][0]["name"], book.d["people"][0]["name"])
        self.assertEqual(changes[0]["action"], "противоречие")
        data["findings"][0]["field"] = "parent"
        with self.assertRaises(ValueError):
            reassessment.changes(book.d, data)

    def test_restore(self):
        (self.folder / "office.json").write_bytes(office.encode(office.blank([])))
        for name in workspace.REPORTS:
            (self.folder / name).write_bytes(b"test")
        (self.folder / "letters/private.eml").write_bytes(b"private")
        path = workspace.snapshot(self.folder, "test")
        restored = self.path / "restored"
        workspace.restore(path, restored)
        for name in (*workspace.REPORTS, "office.json"):
            self.assertTrue((restored / name).is_file())
        self.assertFalse((restored / "letters/private.eml").exists())

    def demo(self):
        for src, dest in [
            ("desk.csv", "requests.csv"),
            ("desk.json", "office.json"),
            ("example.json", "family.json"),
        ]:
            shutil.copy(ASSETS / src, self.folder / dest)
        shutil.copy(ASSETS / "note.png", self.folder / "media")
        return read_project(self.folder)[0]

    def test_sheet(self):
        book = self.demo()
        info, model = book.office
        self.assertEqual(model["counts"], {"outgoing": 5, "reviewed": 4, "awaiting": 1})
        self.assertEqual(len(model["rows"]), 6)
        self.assertEqual(len(book.registry), 18)
        model["rows"][0]["question"] = "=1+1"
        path = self.path / "test.xlsx"
        dashboard.workbook(book, info, model, path)
        sheets = load_workbook(path)
        self.assertEqual(len(sheets.worksheets), 5)
        self.assertEqual(sheets.active["G2"].data_type, "s")
        sheets.close()

    def test_browser(self):
        book = self.demo()
        with sync_playwright() as engine:
            browser = engine.chromium.launch(executable_path=os.getenv("BROWSER_PATH"))
            files = dashboard.build(book, browser, self.path)
            page = browser.new_page(offline=True)
            page.goto(files["dashboard.htm"].as_uri())
            page.select_option("#person", "P3")
            self.assertEqual(page.locator("tbody tr:visible").count(), 2)
            page.select_option("#region", "Речная Слобода")
            self.assertEqual(page.locator("tbody tr:visible").count(), 2)
            page.select_option("#inst", "Музей пристани")
            self.assertEqual(page.locator("tbody tr:visible").count(), 1)
            page.click("#clear")
            page.fill("#find", "снимки педагогов")
            self.assertEqual(page.locator("tbody tr:visible").count(), 1)
            page.click("#clear")
            page.select_option("#sort", "id")
            self.assertEqual(
                page.locator("tbody tr:visible").first.get_attribute("data-id"), "Q-01"
            )
            page.set_viewport_size({"width": 390, "height": 820})
            page.select_option("#person", "P2")
            self.assertEqual(page.locator("tbody tr:visible").count(), 3)
            page.check("#action")
            self.assertEqual(page.locator("tbody tr:visible").count(), 2)
            page.click("#clear")
            page.fill("#find", "Соколов Антон")
            self.assertEqual(page.locator("tbody tr:visible").count(), 3)
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            browser.close()
        report = " ".join(
            p.extract_text() for p in PdfReader(files["dashboard.pdf"]).pages
        )
        self.assertIn("Q-06", report)
        self.assertNotIn("https://example.org", report)
        self.assertNotIn("Приказ о приёме учителя", book.html())
