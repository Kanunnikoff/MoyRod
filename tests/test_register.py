"""Вымышленные вопросы, сообщения и ответы архива."""

import csv
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))
from book import read_project
from project import start
from register import COLUMNS, request_summary
from workspace import begin


def event(
    n, question="Q1", message="M1", kind="отправка", status="ожидаем ответ", **details
):
    row = dict.fromkeys(COLUMNS, "")
    row.update(
        request_id=question,
        event_id=f"E-{n}",
        institution="Музей",
        question="Список школ" if question == "Q1" else "Место работы",
        thread_ref="T1",
        message_ref=message,
        event_type=kind,
        status=status,
    )
    row.update(details)
    return row


class RegisterTests(unittest.TestCase):
    def test_shared_reply(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "example"
            start(folder, "Я")
            begin(folder)
            rows = [
                event(1),
                event(2, "Q2"),
                event(3, "Q1", "M2", "ответ", "проверить"),
                event(4, "Q2", "M2", "уточнение", "требуется действие"),
                event(5, "Q1", "M2", "проверка", "закрыто"),
                event(6, "Q2", "M3"),
                event(
                    7,
                    "Q2",
                    "M4",
                    "смета",
                    "требуется действие",
                    next_action="Решить вопрос о смете и документах",
                    cost="600 RUB",
                ),
            ]
            with (folder / "draft/requests.csv").open(
                "a", encoding="utf8", newline=""
            ) as stream:
                csv.DictWriter(stream, fieldnames=COLUMNS).writerows(rows)
            book, notes = read_project(folder, True)
            self.assertIn("Вопросов — 2", notes)
            self.assertIn("закрыто — 1", notes)
            self.assertIn("Q2 · Музей · Место работы", notes)
            self.assertNotIn("Q1 · Музей", notes)
            self.assertIn(rows[-1]["next_action"], notes)
            self.assertNotIn(rows[-1]["next_action"], book.html())

    def test_service_notice(self):
        for kind, status in [
            ("автоответ", "зарегистрировано"),
            ("регистрация", "закрыто"),
            ("доставка", "закрыто"),
        ]:
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                request_summary([event(1, kind=kind, status=status)])

    def test_forwarded_copy(self):
        rows = [event(1, kind="регистрация"), event(2, kind="регистрация")]
        with self.assertRaisesRegex(ValueError, "повтор"):
            request_summary(rows)

    def test_late_registration(self):
        closed = event(1, kind="проверка", status="закрыто", date="2025-01-23")
        notice = event(2, message="M2", kind="регистрация", date="2025-01-02")
        with self.assertRaisesRegex(ValueError, "старое"):
            request_summary([closed, notice])
        notice["status"] = "закрыто"
        self.assertIn("закрыто — 1", request_summary([closed, notice])[0])

    def test_referral(self):
        rows = [
            event(1, kind="перенаправление", status="перенаправлено"),
            event(
                2,
                "Q2",
                institution="Архив",
                related_request_id="Q1",
                kind="план",
                status="план",
            ),
        ]
        self.assertIn("связан с Q1", request_summary(rows)[-1])
        for bad in ["Q2", "Q3"]:
            rows[1]["related_request_id"] = bad
            with self.assertRaisesRegex(ValueError, "связан"):
                request_summary(rows)

    def test_order_and_missing_fields(self):
        for row in [
            event(1, "Q2"),
            event(2, "Q2", status=""),
            event(2, institution="Другой архив"),
        ]:
            with self.assertRaises(ValueError):
                request_summary([event(1), row])
