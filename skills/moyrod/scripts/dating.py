"""Интервалы по полному возрасту. Общая шкала — дни григорианского календаря."""

import calendar
import re
from datetime import date, timedelta

from chronology import Span, parse_estimate
from evidence import require

STYLES = {"julian": "ст. ст.", "gregorian": "н. ст."}
UNITS = {"years": "лет", "months": "мес.", "weeks": "нед.", "days": "дн."}
DAY = timedelta(days=1)


def month_end(year, month, style):
    if month == 2 and style == "julian":
        return 29 if year % 4 == 0 else 28
    return calendar.monthrange(year, month)[1]


def civil(year, month, day, style):
    require(
        1 <= year <= 9999
        and 1 <= month <= 12
        and 1 <= day <= month_end(year, month, style),
        "Неверный день календаря",
    )
    if style == "gregorian":
        return date(year, month, day)
    # До 1 марта столетнего года дополнительный юлианский день ещё не пройден.
    # Считаем от начала месяца, чтобы поддержать и 29.02.1900 старого стиля.
    centuries = (year - int(month < 3)) // 100
    try:
        return date(year, month, 1) + DAY * (day - 1 + centuries - centuries // 4 - 2)
    except OverflowError as exc:
        raise ValueError("Дата выходит за пределы поддерживаемого календаря") from exc


def bounds(raw, style):
    match = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", raw)
    if not match:
        match = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", raw)
        require(
            match,
            "Для датированного события укажите год, месяц с годом или полную дату",
        )
        y, m, d = map(int, reversed(match.groups()))
    else:
        y, m, d = (int(x or 0) for x in match.groups())
        require((not match[2] or m) and (not match[3] or d), "Нулевая часть даты")
    a = (y, m or 1, d or 1)
    require(1 <= y <= 9999 and 1 <= a[1] <= 12, "Неверный год или месяц")
    b = (y, m or 12, d or month_end(y, m or 12, style))
    return a, b


def period(row):
    raw = row["date"]
    style = row.get("calendar", "gregorian")
    require(style in STYLES, "Неизвестный календарь")
    if (
        style == "gregorian"
        and not row.get("dual")
        and re.fullmatch(r"\d{4}\s*[-–—]\s*\d{4}", raw)
    ):
        span = parse_estimate(raw)
        require(span.first, "Обратный интервал")
        return span
    a, b = bounds(raw, style)
    span = Span(civil(*a, style), civil(*b, style))
    if "dual" in row:
        other = "gregorian" if style == "julian" else "julian"
        x, y = bounds(row["dual"], other)
        require(
            a == b and x == y and span.first == civil(*x, other),
            "Две даты обозначают разные дни или неполны",
        )
    return span


def subtract_months(parts, count, style):
    year, month, day = parts
    y, m = divmod(12 * year + month - 1 - count, 12)
    require(y > 0, "Возраст выходит за пределы календаря")
    return civil(y, m + 1, min(day, month_end(y, m + 1, style)), style)


def birth_window(row, age):
    value = age["value"]
    margin = age.get("tolerance", 0)
    unit = age.get("unit", "years")
    require(
        unit in UNITS
        and all(type(n) is int and 0 <= n <= 4_000_000 for n in (value, margin)),
        "Проверьте единицу и границы возраста",
    )
    require(
        not age.get("approximate") or margin,
        "Для приблизительного возраста задайте обоснованный допуск",
    )
    span = period(row)
    lo, hi = max(0, value - margin), value + margin
    # В день наблюдения полных единиц >= lo и строго меньше hi+1.
    # Левую границу сдвигаем на один день. Дни отсчитываем линейно,
    # а месяцы и годы — в календаре самой записи до перевода в общую шкалу.
    try:
        if unit in {"days", "weeks"}:
            step = 7 if unit == "weeks" else 1
            return Span(
                span.first - DAY * ((hi + 1) * step - 1), span.last - DAY * (lo * step)
            )
        style = row.get("calendar", "gregorian")
        if re.fullmatch(r"\d{4}\s*[-–—]\s*\d{4}", row["date"]):
            a, b = (span.first.year, 1, 1), (span.last.year, 12, 31)
        else:
            a, b = bounds(row["date"], style)
        step = 12 if unit == "years" else 1
        return Span(
            subtract_months(a, (hi + 1) * step, style) + DAY,
            subtract_months(b, lo * step, style),
        )
    except OverflowError as exc:
        raise ValueError("Возраст выходит за пределы календаря") from exc


def display(span):
    def fmt(d):
        return d.strftime("%d.%m.%Y")

    if span.first == span.last:
        return fmt(span.first)
    return f"{fmt(span.first)} – {fmt(span.last)}"
