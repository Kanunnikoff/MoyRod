"""Дорогами предков. Обработка только на компьютере, без обращений к сайтам."""

import argparse
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

import borders
import economy
import geo_export
import geography
import journeys as history
from book import build, read_project, text
from evidence import require
from plates import read, write
from settlement import keyed
from workspace import DRAFT, locked, safe, verify_base


def demo(root):
    economy.demo(root)
    extra = read(history.ASSETS / "journey-example.json")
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


def run(args):
    root = args.folder.expanduser().resolve()
    cmd = args.command
    if cmd == "demo":
        return demo(root)
    if cmd == "guide":
        return {
            k: v
            for k, v in borders.SOURCES.items()
            if args.term.casefold() in json.dumps([k, v], ensure_ascii=False).casefold()
        }
    if cmd == "names":
        return borders.forms(args.name, args.lang, args.alias)
    if cmd == "reverse":
        return borders.reverse(args.name, args.lang)
    if cmd == "queries":
        return borders.queries(
            args.name, args.lang, args.source, args.place, args.year, args.alias
        )
    if cmd == "letter":
        text(args.context)
        return borders.letter(args.lang, args.context)
    if cmd == "match":
        return borders.compare_records(read(args.first), read(args.second), args.lang)
    if cmd == "import":
        result = append(root, args.file)
        if args.rebuild:
            with redirect_stdout(sys.stderr):
                build(root, args.browser, True)
        return result
    with locked(root):
        require(
            args.draft or not safe(root, DRAFT).exists(),
            "Есть черновик. Используйте --draft перед командой",
        )
        book, _ = read_project(root, args.draft)
        data = book.journal or {}
        if cmd == "places":
            return geography.candidates(
                book.study.places, geography.year(args.year), args.clues
            )
        if cmd in ("review", "export"):
            result = geo_export.review(data, book, args.marks)
            return result if cmd == "review" else geo_export.export(result, args.dest)
        report = history.analyze(data, book)
        if cmd == "groups":
            return history.compare(report, args.first, args.second)
        if cmd == "missing":
            return history.missing(report, book, geography.year(args.year))
        return report


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--draft", action="store_true")
    commands = cli.add_subparsers(dest="command", required=True)
    for key in ("demo", "report"):
        commands.add_parser(key)
    commands.add_parser("guide").add_argument("term", nargs="?", default="")
    for key in ("names", "reverse", "queries", "letter", "match"):
        command = commands.add_parser(key)
        command.add_argument("lang", choices=borders.RULES)
        if key == "match":
            for p in ("first", "second"):
                command.add_argument(p, type=Path)
        elif key == "letter":
            command.add_argument("context")
        else:
            command.add_argument("name")
        if key in ("names", "queries"):
            command.add_argument("--alias", action="append", default=[])
        if key == "queries":
            command.add_argument("source", choices=borders.SOURCES)
            command.add_argument("--place", default="")
            command.add_argument("--year", default="")
    for key in ("places", "missing"):
        command = commands.add_parser(key)
        command.add_argument("year", type=int)
        if key == "places":
            command.add_argument("clues", nargs="+")
    group = commands.add_parser("groups")
    group.add_argument("first")
    group.add_argument("second")
    for key in ("review", "export"):
        command = commands.add_parser(key)
        if key == "export":
            command.add_argument("dest", type=Path)
        command.add_argument("marks", nargs="+")
    imp = commands.add_parser("import")
    imp.add_argument("file", type=Path)
    imp.add_argument("--rebuild", action="store_true")
    imp.add_argument("--browser")
    try:
        print(json.dumps(run(cli.parse_args()), ensure_ascii=False, indent=2))
    except (
        ImportError,
        OSError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
    ) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
