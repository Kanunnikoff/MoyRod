"""Метрические книги, свидетельства и восстановление утраченных сведений."""

import argparse
import json
import os
import sqlite3
import sys
from contextlib import redirect_stdout
from pathlib import Path

import menology
import migration
import parish_analysis as analysis
import parish_data as schema
import parish_export
from book import build, read_project, text
from evidence import require
from names import fold
from plates import read, write
from settlement import keyed
from workspace import DRAFT, locked, safe, verify_base


def demo(root):
    migration.demo(root)
    extra = read(schema.ASSETS / "parish-example.json")
    data = read(root / "family.json")
    data["sources"].extend(extra.pop("sources"))
    # Уточнение учебной хронологии по двум экземплярам. Персонажи,
    # установленные только в приходских выписках, в дерево не добавляются.
    event = keyed(data["research"]["events"])["E1"]
    event.update(
        date="1912-03-25",
        dual="1912-04-07",
        refs=["R1", "R2"],
        text="Крещение Нины. Отчество восприемницы в экземплярах различается.",
    )
    event["roles"] = [m for m in event["roles"] if m["role"] != "Восприемница"]
    write(root / "family.json", data)
    write(root / schema.FILE, extra)
    write(
        root / "parish-selection.json",
        {"people": read(root / "selection.json"), "entries": {"P3": ["BirthA"]}},
    )
    return {"project": str(root)}


def append(root, path):
    batch = read(path)
    require(
        isinstance(batch, dict)
        and batch.get("format") == 1
        and set(batch) <= {"format", *schema.TABLES},
        "Проверьте состав партии",
    )
    with locked(root):
        draft = safe(root, DRAFT)
        require(draft.is_dir(), "Сначала нужен черновик workspace.py begin")
        verify_base(root, draft)
        book, _ = read_project(root, True)
        data = book.parish or {"format": 1}
        added = {}
        for key in schema.TABLES:
            rows = data.setdefault(key, [])
            index = keyed(rows)
            added[key] = 0
            for i, r in keyed(batch.get(key, [])).items():
                if i in index:
                    require(index[i] == r, "Разночтение · " + i)
                else:
                    rows.append(r)
                    added[key] += 1
        schema.validate(data, book, text)
        if sum(added.values()):
            write(safe(draft, schema.FILE), data)
        return added


def run(args):
    root = args.folder.expanduser().resolve()
    cmd = args.cmd
    if cmd == "demo":
        return demo(root)
    if cmd == "guide":
        return {
            k: v
            for k, v in read(schema.ASSETS / "parish-sources.json").items()
            if fold(args.term) in fold(json.dumps([k, v], ensure_ascii=False))
        }
    if cmd == "names":
        return menology.variants(args.term)
    if cmd == "saints":
        return menology.saints(args.term, args.year, read(args.calendar))
    if cmd == "terms":
        return menology.lookup(args.term)
    if cmd == "alternatives":
        return schema.ALTERNATIVES[args.field]
    if cmd == "easter":
        return menology.feasts(args.year, args.style, args.offset)
    if cmd == "latin":
        return menology.latin(args.year, args.month, args.day, args.style)
    if cmd == "world":
        return menology.world(args.year, args.month, args.day, args.style)
    if cmd == "import":
        result = append(root, args.file)
        if args.rebuild:
            with redirect_stdout(sys.stderr):
                build(root, args.browser, True)
        return result
    with locked(root):
        require(
            args.draft or not safe(root, DRAFT).exists(),
            "Укажите --draft перед командой",
        )
        book, _ = read_project(root, args.draft)
        data = book.parish or {}
        if cmd == "places":
            return analysis.find_parishes(book, data, args.place, args.year, args.faith)
        require(data, "Нет реестра parish.json")
        if cmd == "export":
            return parish_export.export(
                args.dest, data, book, read(args.gedcom) if args.gedcom else None
            )
        if cmd == "compare":
            entries = keyed(data["entries"])
            return analysis.diff(entries[args.first], entries[args.second])
        if cmd == "maiden":
            return analysis.candidates(data, book, args.person)
        report = analysis.analyze(data, book)
        if cmd == "search":
            return [
                r
                for r in report["mentions"]
                if fold(args.term) in fold(r["name"])
                and (not args.role or r["role"] == args.role)
            ]
        return report


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--draft", action="store_true")
    cmds = cli.add_subparsers(dest="cmd", required=True)
    for k in ("report", "demo"):
        cmds.add_parser(k)
    for k in ("guide", "search", "names", "terms"):
        command = cmds.add_parser(k)
        command.add_argument("term", nargs="?", default="")
        if k == "search":
            command.add_argument("--role", choices=schema.PEOPLE)
    saints = cmds.add_parser("saints")
    saints.add_argument("term")
    saints.add_argument("year", type=int)
    saints.add_argument("calendar", type=Path)
    for k in ("world", "latin", "easter"):
        command = cmds.add_parser(k)
        command.add_argument("year", type=int)
        if k == "easter":
            command.add_argument("--offset", type=int, default=0)
        else:
            command.add_argument("month", type=int if k == "world" else str)
            command.add_argument("day", type=int)
        command.add_argument(
            "style",
            choices=menology.STYLES if k == "world" else ("gregorian", "julian"),
        )
    cmds.add_parser("alternatives").add_argument("field", choices=schema.ALTERNATIVES)
    cmds.add_parser("maiden").add_argument("person")
    compare = cmds.add_parser("compare")
    compare.add_argument("first")
    compare.add_argument("second")
    loc = cmds.add_parser("places")
    loc.add_argument("place")
    loc.add_argument("year", type=int)
    loc.add_argument("--faith", default="")
    imp = cmds.add_parser("import")
    imp.add_argument("file", type=Path)
    imp.add_argument("--browser")
    imp.add_argument("--rebuild", action="store_true")
    export = cmds.add_parser("export")
    export.add_argument("dest", type=Path)
    export.add_argument("--gedcom", type=Path)
    try:
        print(json.dumps(run(cli.parse_args()), ensure_ascii=False, indent=2))
    except (
        ImportError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        OSError,
        OverflowError,
        sqlite3.Error,
    ) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
