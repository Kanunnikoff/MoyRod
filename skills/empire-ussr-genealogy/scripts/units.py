"""Датированные соответствия почты, госпиталей и формирований из местных источников."""

import re

from chronology import parse_estimate
from evidence import require, valid_id
from names import fold


def key(value):
    # В номере значимы начальные нули и буквенный суффикс.
    return re.sub(r"[\s.№]", "", fold(value.replace("№", "")))


def bounds(value):
    span = parse_estimate(value)
    require(span.first and span.last, f"Нужна ограниченная дата или годы · {value}")
    return span


def formations(book, rows):
    result = {}
    for row in rows:
        code = row["id"]
        require(
            valid_id(code) and code not in result, "Повтор или ошибка кода формирования"
        )
        require(
            set(row)
            <= {"id", "type", "code", "name", "parent", "previous", "period", "refs"},
            "Неизвестное поле формирования",
        )
        require(
            row["type"] in {"mail", "unit", "hospital", "ship"}
            and key(row["code"])
            and row["name"].strip(),
            "Нужен тип, номер и название",
        )
        require(book.audit.groups(row, "record"), "Для соответствия нужен документ")
        bounds(row["period"])
        result[code] = row
    for row in rows:
        if "previous" in row:
            old = result.get(row["previous"])
            require(
                old and bounds(old["period"]).first < bounds(row["period"]).first,
                "Проверьте предыдущее формирование",
            )
    return result


def lookup(entries, kind, code, when):
    """При смене подчинения в течение года возвращаем все пересекающиеся интервалы."""
    found = []
    for row in entries.values():
        if row["type"] != kind or key(code) != key(row["code"]):
            continue
        span = bounds(row["period"])
        if not when or (when.first <= span.last and span.first <= when.last):
            found.append(row)
    return found
