"""Личная панель, печатный отчёт и таблица. Письма и платёжные реквизиты не копируем."""

import re
from collections import Counter
from html import escape
from pathlib import Path

from evidence import require
from workspace import REPORTS

LAYOUT = Path(__file__).resolve().parents[1] / "assets/dashboard.htm"
COLUMNS = (
    "request_id",
    "institution",
    "region",
    "person_ids",
    "priority",
    "status",
    "question",
    "answer",
    "next_action",
    "due",
)
HEAD = (
    "Номер",
    "Учреждение",
    "Регион",
    "Люди",
    "Приоритет",
    "Статус",
    "Вопрос",
    "Ответ",
    "Действие",
    "Срок",
)
TABLE = ("Номер", "Учреждение", "Вопрос и ответ", "Статус", "Следующий шаг")
HISTORY = (
    "event_id",
    "request_id",
    "date",
    "event_type",
    "status",
    "question",
    "answer",
    "next_action",
)
EXPENSE = ("id", "requests", "date", "stage", "purpose", "amount", "currency", "result")
ANSWERS = ("message", "request", "coverage", "result", "next", "refs")
DATES = ("request", "on", "kind", "task", "done")


def who(row):
    return [v for v in re.split(r"[,;\s]+", row.get("person_ids", "")) if v]


def sheets(book, info, model):
    yield "Вопросы", HEAD, COLUMNS, model["rows"]
    yield (
        "История",
        ("Событие", "Номер", "Дата", "Вид", "Статус", "Вопрос", "Ответ", "Действие"),
        HISTORY,
        book.registry,
    )
    yield (
        "Расходы",
        (
            "Код",
            "Вопросы",
            "Дата",
            "Стадия",
            "Назначение",
            "Сумма",
            "Валюта",
            "Результат",
        ),
        EXPENSE,
        info["expenses"],
    )
    yield (
        "Ответы",
        ("Письмо", "Вопрос", "Проверено", "Результат", "Далее", "Источники"),
        ANSWERS,
        info["answers"],
    )
    yield (
        "Даты",
        ("Вопрос", "Дата", "Вид", "Действие", "Выполнено"),
        DATES,
        [
            {**d, "request": k, "done": "да" if d.get("done") else "нет"}
            for k, r in info["details"].items()
            for d in r.get("dates", [])
        ],
    )


def value(row, k):
    v = row.get(k, "")
    return ", ".join(v) if isinstance(v, list) else str(v)


def workbook(book, info, model, target):
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    out = Workbook()
    out.remove(out.active)
    for title, labels, keys, records in sheets(book, info, model):
        sheet = out.create_sheet(title)
        sheet.append(labels)
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor="153F39")
            cell.font = Font(bold=True, color="FFFFFF")
            sheet.column_dimensions[get_column_letter(cell.column)].width = (
                38
                if keys[cell.column - 1]
                in (
                    "question",
                    "answer",
                    "next_action",
                    "result",
                    "purpose",
                    "coverage",
                )
                else 22
            )
        for i, row in enumerate(records, 2):
            for j, k in enumerate(keys, 1):
                raw = value(row, k)
                require(
                    len(raw) <= 32767,
                    "Слишком длинная запись для XLSX. Вынесите расшифровку в отдельное приложение.",
                )
                cell = sheet.cell(i, j, raw)
                # Даже строка с начальным знаком равенства остаётся текстом.
                cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
    out.save(target)
    check = load_workbook(target, read_only=True)
    try:
        require(
            all(c.data_type != "f" for s in check for row in s for c in row),
            "В выгрузке встретилась формула",
        )
    finally:
        check.close()


def html(book, info, model):
    rows = model["rows"]
    people = Counter(p["status"] for p in book.people.values())
    stats = [
        ("В семье", people["family"]),
        ("Кандидаты", people["candidate"]),
        ("Вопросы", len(rows)),
        ("Наше действие", sum(r["rank"] <= 1 for r in rows)),
        ("Источники", len(book.sources)),
    ]
    parts = {
        "DATE": model["today"],
        "TOTALS": " · ".join(
            f"{label} {model['counts'][k]}"
            for label, k in (
                ("Отправленных писем с кодом", "outgoing"),
                ("Разобрано писем", "reviewed"),
                ("Вопросов в ожидании ответа", "awaiting"),
            )
        ),
        "STATS": "".join(
            f"<div>{label}<strong>{n}</strong></div>" for label, n in stats
        ),
        "HEAD": "".join(f"<th>{h}</th>" for h in TABLE),
        "RULES": "".join(
            f"<p><mark>Ограничение</mark> {escape(x)}</p>" for x in model["rules"]
        ),
    }
    controls = ""
    for key, label in (
        ("person", "Человек"),
        ("inst", "Учреждение"),
        ("region", "Регион"),
        ("status", "Статус"),
    ):
        options = (
            {p for r in rows for p in who(r)}
            if key == "person"
            else {r["institution" if key == "inst" else key] for r in rows}
        )
        choices = "".join(
            f'<option value="{escape(v)}">{escape(book.people.get(v, {}).get("name", v) if key == "person" else v)}</option>'
            for v in sorted(options)
            if v
        )
        controls += f'<label>{label}<select id="{key}"><option value="">Все</option>{choices}</select></label>'
    parts["CONTROLS"] = controls
    bodies = []
    for row in rows:
        names = ", ".join(book.people.get(pid, {}).get("name", pid) for pid in who(row))
        attrs = {
            "names": names,
            "id": row["request_id"],
            "date": row["date"],
            "person": " ".join(who(row)),
            "inst": row["institution"],
            "region": row["region"],
            "status": row["status"],
            "rank": str(row["rank"]),
        }
        data = " ".join(f'data-{k}="{escape(v)}"' for k, v in attrs.items())

        def cell(k, row=row):
            return escape(row.get(k, ""))

        cells = [
            f"<b>{cell('request_id')}</b><br><small>{cell('priority')}</small>",
            f"{cell('institution')}<br><small>{cell('region')} · {cell('person_ids')}</small>",
            f"{cell('question')}<br><small>{cell('answer')}</small>",
            f"<mark>{cell('status')}</mark><br><small>{cell('date')}</small>",
            f"{cell('next_action')}<br><small>{cell('due')}</small>",
        ]
        bodies.append(
            f"<tr {data}>"
            + "".join(
                f'<td data-title="{label}">{s}</td>'
                for label, s in zip(TABLE, cells, strict=True)
            )
            + "</tr>"
        )
    parts["ROWS"] = "".join(bodies)
    money = "".join(
        f"<li>{escape(cur)} · "
        + ", ".join(f"{k} {v}" for k, v in group.items())
        + "</li>"
        for cur, group in model["money"].items()
    )
    sections = "<h2>Расходы по валютам</h2><ul>" + money + "</ul>" if money else ""
    for title, labels, keys, records in list(sheets(book, info, model))[1:]:
        if not records:
            continue
        sections += f"<details><summary>{title} · {len(records)}</summary>"
        for row in records:
            sections += (
                "<article>"
                + " · ".join(
                    f"<b>{label}</b> {escape(value(row, k))}"
                    for label, k in zip(labels, keys, strict=True)
                    if value(row, k)
                )
                + "</article>"
            )
        sections += "</details>"
    parts["SECTIONS"] = sections
    return re.sub(
        r"@@(\w+)@@", lambda m: parts[m[1]], LAYOUT.read_text(encoding="utf8")
    )


def build(book, browser, folder):
    info, model = book.office
    paths = {name: folder / name for name in REPORTS}
    paths["dashboard.htm"].write_text(html(book, info, model), encoding="utf8")
    workbook(book, info, model, paths["requests.xlsx"])
    page = browser.new_page(offline=True)
    page.goto(paths["dashboard.htm"].as_uri())
    page.emulate_media(media="print")
    page.evaluate("document.querySelectorAll('details').forEach(e=>e.open=true)")
    page.pdf(
        path=str(paths["dashboard.pdf"]),
        prefer_css_page_size=True,
        print_background=True,
        tagged=True,
    )
    page.close()
    return paths
