"""Воспроизводимые локальные выгрузки. В GEDCOM нет записей по совпадению имён."""

import csv
import json
import re
import sqlite3
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from evidence import require
from names import fold
from settlement import KINDS, ROLES, analyze


def encode(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def tables(data):
    result = {
        "sources": data["sources"],
        "records": [],
        "mentions": [],
        "survey": data.get("coverage", []),
        "questions": data.get("gaps", []),
    }
    for row in data["records"]:
        result["records"].append({k: v for k, v in row.items() if k != "members"})
        for n, m in enumerate(row["members"], 1):
            result["mentions"].append(
                {
                    **m,
                    "record": row["id"],
                    "line": n,
                    "year": row["year"],
                    "place": row["place"],
                    "house": row.get("house"),
                    "ref": row["ref"],
                    "kind": KINDS[row["kind"]],
                    "role_label": ROLES[m["role"]],
                }
            )
    return result


def database(path, data):
    rows = tables(data)
    db = sqlite3.connect(path)
    try:
        db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE metadata(stamp TEXT);
        CREATE TABLE sources(id TEXT PRIMARY KEY, origin TEXT, title TEXT, locator TEXT, raw TEXT);
        CREATE TABLE records(id TEXT PRIMARY KEY, year INTEGER, place TEXT, kind TEXT, house TEXT, ref TEXT REFERENCES sources,raw TEXT);
        CREATE TABLE mentions(record TEXT REFERENCES records, line INTEGER, resident TEXT, name TEXT, surname TEXT,role TEXT, raw TEXT, PRIMARY KEY(record,line));
        CREATE INDEX resident ON mentions(resident);
        CREATE INDEX settlement ON records(place,year);
        CREATE VIRTUAL TABLE names USING fts5(record UNINDEXED,line UNINDEXED,words, tokenize='unicode61');
        CREATE TABLE survey(id TEXT PRIMARY KEY, raw TEXT);
        CREATE TABLE questions(id TEXT PRIMARY KEY,raw TEXT);
        """)
        for table, keys in (
            ("sources", "id origin title locator"),
            ("records", "id year place kind house ref"),
            ("mentions", "record line key name surname role"),
            ("survey", "id"),
            ("questions", "id"),
        ):
            fields = keys.split()
            # Имена таблиц и список столбцов заданы здесь, строки из дела идут параметрами.
            values = ",".join("?" for _ in range(len(fields) + 1))
            db.executemany(
                f"INSERT INTO {table} VALUES({values})",
                ([row.get(k) for k in fields] + [encode(row)] for row in rows[table]),
            )
        db.executemany(
            "INSERT INTO names VALUES(?,?,?)",
            (
                (
                    m["record"],
                    m["line"],
                    fold(" ".join(str(v) for v in m.values() if v is not None)),
                )
                for m in rows["mentions"]
            ),
        )
        from voices import fingerprint

        db.execute("INSERT INTO metadata VALUES(?)", (fingerprint(data),))
        db.commit()
        require(
            db.execute("PRAGMA integrity_check").fetchone() == ("ok",), "Ошибка базы"
        )
    finally:
        db.close()


def search(path, query):
    words = re.findall(r"\w+", fold(query))
    require(words, "Введите слова")
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        expr = " AND ".join('"' + term + '"*' for term in words)
        return [
            json.loads(x[0])
            for x in db.execute(
                "SELECT m.raw FROM names n JOIN mentions m ON n.record=m.record AND n.line=m.line JOIN records r ON m.record=r.id WHERE names MATCH ? ORDER BY r.year,m.record,m.line",
                (expr,),
            )
        ]
    finally:
        db.close()


def cell(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        return encode(value)
    # Не даём таблицам выполнить формулы из расшифровки. Подлинная строка
    # всегда доступна в JSON и SQLite, включая ведущие пробелы и нули.
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(
        ("\t", "\r", "\n")
    ):
        return "'" + value
    return value


def tabular(dest, data, report):
    write_tables(dest, {**tables(data), **report}, "population.xlsx")


def write_tables(dest, rows_by_name, filename):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    for name, rows in rows_by_name.items():
        if not rows:
            continue
        sheet = book.create_sheet(name)
        columns = list(dict.fromkeys(k for r in rows for k in r))
        require(
            len(rows) < 1048576 and len(columns) <= 16382, "Разделите таблицу на части"
        )
        with (dest / (name + ".csv")).open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([cell(c) for c in columns])
            sheet.append(["Строка", "Часть"] + [cell(c) for c in columns])
            for number, row in enumerate(rows, 1):
                fields = [cell(row.get(k)) for k in columns]
                writer.writerow(fields)
                # Длинные массивы разбиваем на пронумерованные продолжения.
                for start in range(0, max(1, max(map(len, fields))), 15000):
                    require(sheet.max_row < 1048576, "Превышен размер листа")
                    sheet.append(
                        [number, 1 + start // 15000]
                        + [cell(v[start : start + 15000]) for v in fields]
                    )
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
        for i, col in enumerate(sheet.columns, 1):
            sheet.column_dimensions[get_column_letter(i)].width = min(
                48, max(14, max(len(str(c.value)) for c in col) + 2)
            )
            col[0].font = Font(bold=True, color="FFFFFF")
            col[0].fill = PatternFill("solid", fgColor="14544C")
            for c in col:
                c.alignment = Alignment(vertical="top", wrap_text=True)
    if not book.sheetnames:
        book.create_sheet("Пустая база")
    book.save(dest / filename)


def gedcom(book, allowed):
    # Явный список разрешений и направление родительской роли нужны, чтобы
    # сторонняя программа не назначила пол по порядку строк или имени.
    fields = {"HUSB", "WIFE", "unspecified"}
    require(
        allowed
        and set(allowed) <= set(book.order)
        and all(x in fields for x in allowed.values()),
        "Для GEDCOM выберите подтверждённых людей и роли",
    )

    def clean(v):
        from book import text

        text(v)
        value = " ".join(v.split())
        return "@" + value if value.startswith("@") else value

    def ged_date(raw):
        months = [
            "JAN",
            "FEB",
            "MAR",
            "APR",
            "MAY",
            "JUN",
            "JUL",
            "AUG",
            "SEP",
            "OCT",
            "NOV",
            "DEC",
        ]
        if re.fullmatch(r"[1-9][0-9]{3}", raw):
            return raw
        if re.fullmatch(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}", raw):
            raw = "-".join(reversed(raw.split(".")))
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}(-[0-9]{2})?", raw):
            parsed = date.fromisoformat(raw if len(raw) == 10 else raw + "-01")
            return (
                (f"{parsed.day} " if len(raw) == 10 else "")
                + months[parsed.month - 1]
                + " "
                + str(parsed.year)
            )
        return None

    ids = {key: f"@I{i}@" for i, key in enumerate(allowed, 1)}
    families = defaultdict(lambda: {"children": [], "refs": set()})
    parents = defaultdict(list)
    assoc = defaultdict(list)
    for link in book.d["links"]:
        a, b = link["a"], link["b"]
        if not (a in ids and b in ids):
            continue
        require(
            link.get("verified") is True
            and link.get("method") in ("direct", "indirect"),
            "Сначала проверьте основание связи",
        )
        kind = link["kind"]
        if kind == "parent":
            parents[b].append(link)
        elif kind == "partner":
            families[tuple(sorted([a, b]))]["refs"].update(link["refs"])
        else:
            from book import TYPES

            assoc[a].append((b, TYPES[kind][1], link["refs"]))
            assoc[b].append((a, TYPES[kind][0], link["refs"]))
    for child, edges in parents.items():
        key = tuple(sorted(e["a"] for e in edges))
        families[key]["children"].append(child)
        for edge in edges:
            families[key]["refs"].update(edge["refs"])
    family_lines = []
    connections = defaultdict(list)

    def evidence(refs):
        return " · ".join(sorted(refs))

    for i, (pair, group) in enumerate(families.items(), 1):
        tag = f"@F{i}@"
        family_lines.append(f"0 {tag} FAM")
        slots = [allowed[x] for x in pair]
        require(
            "unspecified" not in slots and len(slots) == len(set(slots)),
            "Уточните HUSB/WIFE для родительских и партнёрских записей либо сократите выборку",
        )
        for x in pair:
            family_lines.append(f"1 {allowed[x]} {ids[x]}")
            connections[x].append(f"1 FAMS {tag}")
        for x in group["children"]:
            family_lines.append(f"1 CHIL {ids[x]}")
            connections[x].append(f"1 FAMC {tag}")
        family_lines.append("1 NOTE Основания связи · " + evidence(group["refs"]))
    lines = ["0 HEAD", "1 GEDC", "2 VERS 7.0"]
    for key, ident in ids.items():
        person = book.people[key]
        # Для имени и каждой даты основание может отличаться от источника карточки.
        fields = person.get("evidence", {})
        disputed = {"lead", "conflict", "context"}
        require(
            "name" not in person.get("uncertain", [])
            and person.get("category") not in disputed
            and fields.get("name", {}).get("category") not in disputed,
            "Проверьте имя и личность",
        )
        name = clean(person["name"])
        require("/" not in name, "Уточните запись имени без разделителя /")
        lines.extend([f"0 {ident} INDI", "1 NAME " + name])
        if "name" in fields:
            lines.append("2 NOTE Основания имени · " + evidence(fields["name"]["refs"]))
        for field, event in (("born", "BIRT"), ("died", "DEAT")):
            value = person.get(field, "")
            if fields.get(field, {}).get("category") in disputed:
                continue
            if field not in person.get("uncertain", []) and (
                converted := ged_date(value)
            ):
                lines.extend(["1 " + event, "2 DATE " + converted])
                if field in fields:
                    lines.append(
                        "2 NOTE Основания даты · " + evidence(fields[field]["refs"])
                    )
        lines.extend(connections[key])
        for other, role, refs in assoc[key]:
            lines.extend(
                [
                    "1 ASSO " + ids[other],
                    "2 ROLE OTHER",
                    "3 PHRASE " + role,
                    "2 NOTE " + evidence(refs),
                ]
            )
        lines.append("1 NOTE Основания карточки · " + evidence(person["refs"]))
    return "\n".join(lines + family_lines + ["0 TRLR", ""])


def export(dest, data, book, allowed=None):
    require(not dest.exists() and not dest.is_symlink(), "Нужна новая папка")
    report = analyze(data)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        out = Path(tmp) / "export"
        out.mkdir()
        (out / "population.json").write_text(encode(data) + "\n", encoding="utf8")
        (out / "analysis.json").write_text(encode(report) + "\n", encoding="utf8")
        database(out / "population.sqlite3", data)
        tabular(out, data, report)
        if allowed:
            (out / "family.ged").write_text(gedcom(book, allowed), encoding="utf8")
        require(not dest.exists(), "Каталог уже создан")
        out.rename(dest)
