"""Отдельный учёт вопросов в общей переписке. Не подключается к почте."""

import re
from collections import Counter
from datetime import date

from evidence import require

ORIGINAL = (
    "request_id,event_id,date,institution,priority,question,expected,channel,"
    "thread_ref,status,receipt,answer,next_action,next_date,cost,approval,source_id"
)
EXTRA = "event_type,message_ref,registration_number,related_request_id,person_ids,contact_source"
REGISTRY = ORIGINAL + "," + EXTRA + "\n"
COLUMNS = REGISTRY.strip().split(",")
REQUIRED = ("request_id", "event_id", "institution", "question", "event_type", "status")
INFORMATIONAL = {"автоответ", "регистрация", "доставка", "отправка", "перенаправление"}


def request_summary(rows):
    """Для старых таблиц сохраняем исходное правило выбора последней строки."""
    if not rows:
        return []
    if "event_type" not in rows[0]:
        latest = {r.get("request_id") or i: r for i, r in enumerate(rows)}
        return [
            "- "
            + " · ".join(
                r.get(k) or "—"
                for k in (
                    "request_id",
                    "institution",
                    "status",
                    "next_action",
                    "next_date",
                )
            )
            for r in latest.values()
        ]

    names = set(COLUMNS)
    current = {}
    seen = set()
    last = 0
    for line, row in enumerate(rows, 2):
        require(
            set(row) == names
            and None not in row.values()
            and all(row[k].strip() for k in REQUIRED),
            f"Реестр, строка {line} · проверьте обязательные поля",
        )
        key = row["request_id"].strip()
        event = row["event_type"].strip().casefold()
        status = row["status"].strip().casefold()
        message = row["message_ref"].strip()
        suffix = re.search(r"[0-9]+$", row["event_id"].strip())
        # Очередность внесения события отличается от даты самого письма.
        require(
            suffix and int(suffix[0]) > last,
            f"Строка {line} · нужен новый возрастающий номер события",
        )
        last = int(suffix[0])
        if message:
            # Один ответ может покрывать несколько вопросов. Повтор при пересылке
            # не должен создавать второе событие одного вида для того же вопроса.
            identity = (key, message, event)
            require(
                identity not in seen,
                f"Строка {line} · повтор события по тому же письму",
            )
            seen.add(identity)
        previous = current.get(key)
        if previous:
            require(
                row["institution"].strip() == previous["institution"].strip(),
                f"{key} · для нового адресата нужен отдельный вопрос",
            )
        if event in INFORMATIONAL:
            require(
                status != "закрыто"
                or previous
                and previous["status"].strip().casefold() == "закрыто",
                f"{key} · служебное уведомление не закрывает вопрос",
            )
            if previous and previous["status"].strip().casefold() == "закрыто":
                require(
                    status == "закрыто",
                    f"{key} · старое уведомление не открывает закрытый вопрос",
                )
        if event == "автоответ":
            require(
                status != "зарегистрировано"
                or previous
                and previous["status"].strip().casefold() == "зарегистрировано",
                f"{key} · автоответ не подтверждает регистрацию",
            )
        if row["date"]:
            require(
                date.fromisoformat(row["date"]).isoformat() == row["date"],
                f"{key} · укажите дату ГГГГ-ММ-ДД",
            )
        current[key] = row

    # Связи проверяем после чтения всей таблицы. Второй адресат иногда
    # появляется лишь на следующей строке, а в новой сводке ссылка уже снята.
    for row in rows:
        key = row["request_id"].strip()
        related = row["related_request_id"].strip()
        require(
            not related or (related != key and related in current),
            f"{key} · неверная ссылка на связанный вопрос",
        )
    counts = Counter(r["status"].strip().casefold() for r in current.values())
    lines = [
        f"Вопросов — {len(current)}. "
        + ", ".join(f"{k} — {v}" for k, v in counts.items())
    ]
    for key, row in current.items():
        related = row["related_request_id"].strip()
        if row["status"].strip().casefold() == "закрыто":
            continue
        parts = [key, row["institution"], row["question"], row["status"]]
        if related:
            parts.append("связан с " + related)
        parts.extend(row[k] for k in ("next_action", "next_date") if row[k])
        lines.append("- " + " · ".join(parts))
    return lines
