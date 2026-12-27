"""Поселение. Команды работают только в указанном местном каталоге."""

import argparse
import io
import json
import os
import sqlite3
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import population_export as formats
import settlement as study
from book import read_project, text
from evidence import require
from plates import read, write
from workspace import DRAFT, locked, safe, verify_base


def demo(root):
    import heritage

    with redirect_stdout(io.StringIO()):
        heritage.demo(root)
    write(root / study.FILE, read(study.ASSETS / "village.json"))
    write(
        root / "selection.json",
        {"P1": "unspecified", "P2": "HUSB", "P3": "WIFE", "P8": "unspecified"},
    )
    return {"project": str(root)}


def append(root, file):
    """Проверяем объединённый набор до записи, существующие наблюдения не заменяем."""
    batch = read(file)
    require(
        batch.get("format") == 1
        and set(batch) <= {"format", "sources", "records", "gaps", "coverage"},
        "Проверьте формат партии",
    )
    with locked(root):
        draft = safe(root, DRAFT)
        require(draft.is_dir(), "Сначала создайте черновик workspace.py begin")
        verify_base(root, draft)
        file = safe(draft, study.FILE)
        data = (
            read(file) if file.exists() else {"format": 1, "sources": [], "records": []}
        )
        added = {}
        for key in ("sources", "records", "coverage", "gaps"):
            rows = data.setdefault(key, [])
            current = study.keyed(rows)
            incoming = study.keyed(batch.get(key, []))
            added[key] = 0
            for code, row in incoming.items():
                if code in current:
                    require(
                        current[code] == row,
                        "Конфликт кода " + code + " · сверьте чтения",
                    )
                else:
                    rows.append(row)
                    added[key] += 1
        study.validate(
            data, study.keyed(read(safe(draft, "family.json"))["people"]), text
        )
        study.analyze(data)
        if sum(added.values()):
            write(file, data)
        return added


def run(args):
    root = args.folder.expanduser().resolve()
    cmd = args.command
    if cmd == "demo":
        return demo(root)
    if cmd == "guide":
        return study.GUIDE
    if cmd == "import":
        return append(root, args.file)
    with locked(root):
        draft = safe(root, DRAFT)
        require(
            not draft.exists() or args.draft,
            "Есть черновик. Добавьте --draft перед командой или завершите черновик",
        )
        if args.draft:
            verify_base(root, draft)
        location = draft if args.draft else root
        data = read(safe(location, study.FILE))
        book, _ = read_project(root, args.draft)
        if cmd == "report":
            return study.analyze(data)
        if cmd == "export":
            selection = read(args.gedcom) if args.gedcom else None
            if args.gedcom:
                require(
                    isinstance(selection, dict) and selection,
                    "Нужны разрешённые участники",
                )
            formats.export(args.dest, data, book, selection)
            return {"folder": str(args.dest), "gedcom": bool(selection)}
        place = safe(root, "vault")
        place.mkdir(mode=0o700, exist_ok=True)
        db = safe(
            place, "population-draft.sqlite3" if args.draft else "population.sqlite3"
        )
        # Индекс воспроизводим. После смены черновика и при изменении
        # расшифровки нельзя незаметно читать результаты прежнего разбора.
        from voices import fingerprint

        signature = fingerprint(data)
        fresh = False
        if db.exists() and cmd == "search":
            try:
                con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
                try:
                    fresh = con.execute("SELECT stamp FROM metadata").fetchone() == (
                        signature,
                    )
                finally:
                    con.close()
            except sqlite3.DatabaseError:
                pass
        if not fresh:
            with tempfile.TemporaryDirectory(dir=place) as temp:
                new = Path(temp) / "index"
                formats.database(new, data)
                new.replace(db)
        if cmd == "search":
            return formats.search(db, " ".join(args.query))
        return {
            "database": str(db),
            "records": len(data["records"]),
            "mentions": sum(len(x["members"]) for x in data["records"]),
        }


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--draft", action="store_true")
    parts = cli.add_subparsers(dest="command", required=True)
    for key in ("demo", "guide", "report", "index"):
        parts.add_parser(key)
    parts.add_parser("search").add_argument("query", nargs="+")
    parts.add_parser("import").add_argument("file", type=Path)
    exp = parts.add_parser("export")
    exp.add_argument("dest", type=Path)
    exp.add_argument("--gedcom", type=Path)
    try:
        print(json.dumps(run(cli.parse_args()), ensure_ascii=False, indent=2))
    except (
        ValueError,
        TypeError,
        OSError,
        ImportError,
        KeyError,
        sqlite3.Error,
    ) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
