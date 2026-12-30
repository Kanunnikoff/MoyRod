"""Хозяйственная история. Поиск по местным файлам, черновики и полная частная выгрузка."""

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import correspondence
import inventories
import population
import population_export
import property_history as history
from book import build, read_project, text
from evidence import require
from old_measures import measure
from plates import read, write
from settlement import keyed
from workspace import DRAFT, locked, safe, verify_base


def demo(root):
    population.demo(root)
    extra = read(history.ASSETS / "estate-example.json")
    data = read(root / "family.json")
    data["sources"].extend(extra.pop("sources"))
    write(root / "family.json", data)
    write(root / history.FILE, extra)
    return {"project": str(root)}


def append(root, path):
    batch = read(path)
    require(
        isinstance(batch, dict)
        and batch.get("format") == 1
        and set(batch) <= {"format", *history.TABLES},
        "Неверный формат партии",
    )
    with locked(root):
        draft = safe(root, DRAFT)
        require(draft.is_dir(), "Сначала нужен черновик workspace.py begin")
        verify_base(root, draft)
        book, _ = read_project(root, True)
        path = safe(draft, history.FILE)
        data = read(path) if path.exists() else {"format": 1}
        added = {}
        for table in history.TABLES:
            rows = data.setdefault(table, [])
            old = keyed(rows)
            added[table] = 0
            for k, r in keyed(batch.get(table, [])).items():
                if k in old:
                    require(old[k] == r, "Разночтение · " + table + " · " + k)
                else:
                    rows.append(r)
                    added[table] += 1
        history.validate(data, book, text)
        history.analyze(data, book)
        if sum(added.values()):
            write(path, data)
        return added


def lookup(path, topic=None, place=None, models=None):
    # Поиск по началу слов для склоняемых форм. Результат всегда
    # снабжён исходной строкой и требует чтения заголовка дела.
    compiled = []
    for code, item in history.GUIDE.items():
        if topic and topic != code:
            continue
        for term in item["terms"]:
            words = inventories.simplify(term).split()
            parts = [
                re.escape(
                    re.sub(r"(?:ые|ие|ая|ое|ый|ой|ы|а|я|и)$", "", w)
                    if len(w) > 4
                    else w
                )
                + r"\w*"
                for w in words
            ]
            compiled.append(
                (code, term, re.compile(r"\b" + r"\s+".join(parts) + r"\b"))
            )
    for row in inventories.extract(inventories.rows(path, models)):
        if place and not inventories.match(row, place):
            continue
        hay = inventories.simplify(" ".join(row["raw"]))
        hits = {}
        for code, term, rx in compiled:
            if rx.search(hay):
                hits.setdefault(code, []).append(term)
        if hits:
            yield {**row, "hits": hits}


def draft_letter(topic, context):
    text(context)
    card = history.GUIDE[topic]
    body = (
        "Прошу Вас по возможности "
        + card["ask"]
        + ". Если такие документы не сохранились, буду благодарен за подсказку, где продолжить поиск. Возможно, помогут "
        + card["alternative"]
        + ". Прошу сообщить архивные шифры и условия получения копий."
    )
    result = correspondence.letter("trade", "ru", context, body)
    return {
        **result,
        "topic": card["title"],
        "check": "Уточнить учреждение, место, годы и прежнюю переписку",
        "status": "Черновик без отправки",
    }


def export(dest, data, book):
    require(not dest.exists() and not dest.is_symlink(), "Укажите новую папку")
    report = history.analyze(data, book)
    # Один ряд на двор сохраняет локатор даже при пустой графе.
    tables = {k: data.get(k, []) for k in history.TABLES}
    tables["farms"] = [
        {**r, "batch": s["id"]} for s in tables["surveys"] for r in s["rows"]
    ]
    tables["surveys"] = [
        {k: v for k, v in r.items() if k != "rows"} for r in tables["surveys"]
    ]
    refs = {x for k in history.TABLES for r in data.get(k, []) for x in r["refs"]}
    tables["sources"] = [
        {
            "id": k,
            "title": book.sources[k]["title"],
            "locator": book.sources[k].get("locator"),
            "kind": book.sources[k].get("kind"),
        }
        for k in sorted(refs)
    ]
    people = {
        r[k]
        for rows in tables.values()
        for r in rows
        for k in ("person", "recipient")
        if k in r
    }
    tables["persons"] = [
        {"id": p, "name": book.people[p]["name"], "status": book.people[p]["status"]}
        for p in sorted(people)
    ]
    tables["places"] = [
        {"id": k, "name": book.study.places[k]["name"]}
        for k in sorted(
            {r["place"] for rows in tables.values() for r in rows if "place" in r}
        )
    ]
    tables.update(report)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        out = Path(tmp) / "economy"
        out.mkdir()
        write(out / history.FILE, data)
        write(out / "analysis.json", report)
        population_export.write_tables(out, tables, "economy.xlsx")
        db = sqlite3.connect(out / "economy.sqlite3")
        try:
            # Таблицы и колонки заданы программой. Даже необычный заголовок
            # хозяйственной ведомости сохраняется только как значение.
            for name, rows in tables.items():
                db.execute(
                    f'CREATE TABLE "{name}" (row_number INTEGER PRIMARY KEY, code TEXT, asset TEXT, person TEXT, year INTEGER, payload TEXT NOT NULL)'
                )
                db.executemany(
                    f'INSERT INTO "{name}" VALUES(?,?,?,?,?,?)',
                    (
                        (
                            n,
                            r.get("id", r.get("event")),
                            r.get("object"),
                            r.get("person"),
                            r.get("year"),
                            population_export.encode(r),
                        )
                        for n, r in enumerate(rows, 1)
                    ),
                )
            db.execute("CREATE INDEX history ON events(asset,year)")
            db.commit()
            require(
                db.execute("PRAGMA integrity_check").fetchone() == ("ok",),
                "Ошибка сохранения базы",
            )
        finally:
            db.close()
        require(not dest.exists(), "Папка уже занята")
        out.rename(dest)
    return {k: len(v) for k, v in tables.items()}


def run(args):
    root = args.folder.expanduser().resolve()
    cmd = args.command
    if cmd == "demo":
        return demo(root)
    if cmd == "guide":
        return history.GUIDE
    if cmd == "letter":
        return draft_letter(args.topic, args.context)
    if cmd == "inventory":
        return list(lookup(args.file, args.topic, args.place, args.models))
    if cmd == "convert":
        return measure(args.amount, args.unit, args.year, args.system, args.standard)
    if cmd == "import":
        result = append(root, args.file)
        if args.rebuild:
            # Повторный запуск после ошибки сборки не создаст дубликатов.
            with redirect_stdout(sys.stderr):
                build(root, args.browser, True)
        return result
    with locked(root):
        draft = safe(root, DRAFT)
        require(
            args.draft or not draft.exists(),
            "Есть черновик. Используйте --draft перед командой",
        )
        book, _ = read_project(root, args.draft)
        data = read(safe(draft if args.draft else root, history.FILE))
        if cmd == "report":
            return history.analyze(data, book)
        return export(args.dest, data, book)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--draft", action="store_true")
    commands = cli.add_subparsers(dest="command", required=True)
    for c in ("demo", "guide", "report"):
        commands.add_parser(c)
    letter = commands.add_parser("letter")
    letter.add_argument("topic", choices=history.GUIDE)
    letter.add_argument("context")
    inv = commands.add_parser("inventory")
    inv.add_argument("file", type=Path)
    inv.add_argument("--place")
    inv.add_argument("--topic", choices=history.GUIDE)
    inv.add_argument("--models", type=Path)
    meter = commands.add_parser("convert")
    meter.add_argument("amount")
    meter.add_argument("unit")
    meter.add_argument("year", type=int)
    meter.add_argument("--system")
    meter.add_argument("--standard", action="store_true")
    imp = commands.add_parser("import")
    imp.add_argument("file", type=Path)
    imp.add_argument("--rebuild", action="store_true")
    imp.add_argument("--browser")
    commands.add_parser("export").add_argument("dest", type=Path)
    try:
        print(json.dumps(run(cli.parse_args()), ensure_ascii=False, indent=2))
    except (
        ImportError,
        OSError,
        KeyError,
        ValueError,
        TypeError,
        sqlite3.Error,
    ) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
