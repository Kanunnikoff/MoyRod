"""Полный местный набор таблиц. Обменная родословная создаётся по отдельному разрешению."""

import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from evidence import require
from parish_analysis import analyze
from parish_data import DATES, TABLES
from population_export import encode, gedcom, write_tables
from settlement import keyed


def selected(book, data, selection):
    # В GEDCOM передаём только утверждённые ссылки на события. Записи
    # крещения и погребения не подменяют даты рождения и смерти из дерева.
    people = selection["people"]
    base = gedcom(book, people)
    entries = keyed(data.get("entries", []))
    notes = defaultdict(list)
    ids = {k: f"@I{i}@" for i, k in enumerate(people, 1)}
    for key, chosen in selection.get("entries", {}).items():
        require(
            key in people
            and isinstance(chosen, list)
            and len(set(chosen)) == len(chosen),
            "Уточните выборку для GEDCOM",
        )
        for i in chosen:
            e = entries[i]
            require(
                e["reviewed"]
                and e.get("include")
                and any(m.get("person") == key for m in e["members"]),
                "Проверьте допуск, сверку и связь с человеком",
            )
            dates = ", ".join(f"{DATES[k]} {v}" for k, v in e["dates"].items())
            notes[ids[key]].append(
                "1 NOTE "
                + " ".join(
                    f"{i} · {dates} ({e['calendar']}) · {e['locator']} · {', '.join(e['refs'])}".split()
                )
            )
    out = []
    for line in base.splitlines():
        out.append(line)
        if line.startswith("0 @") and line.endswith(" INDI"):
            out.extend(notes[line.split()[1]])
    return "\n".join([*out, ""])


def export(dest, data, book, selection=None):
    require(not dest.exists() and not dest.is_symlink(), "Укажите новую папку")
    tables = {k: data.get(k, []) for k in TABLES}
    refs = sorted({x for rows in tables.values() for r in rows for x in r["refs"]})
    tables["sources"] = [book.sources[k] for k in refs]
    tables.update(analyze(data, book))
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        folder = Path(temp) / "parish"
        folder.mkdir()
        (folder / "parish.json").write_text(encode(data), encoding="utf8")
        write_tables(folder, tables, "parish.xlsx")
        with closing(sqlite3.connect(folder / "parish.sqlite3")) as db:
            # Имена таблиц заданы программой. Выписки всегда параметры запроса.
            for name, rows in tables.items():
                db.execute(
                    f'CREATE TABLE "{name}" (seq INTEGER PRIMARY KEY, code TEXT, name TEXT, person TEXT, year INTEGER, payload TEXT NOT NULL)'
                )
                db.executemany(
                    f'INSERT INTO "{name}" VALUES(?,?,?,?,?,?)',
                    (
                        (
                            n,
                            r.get("id", r.get("entry")),
                            r.get("name"),
                            r.get("person"),
                            r.get("year"),
                            encode(r),
                        )
                        for n, r in enumerate(rows, 1)
                    ),
                )
            db.execute("CREATE INDEX participant ON mentions(name,year)")
            db.commit()
            require(
                db.execute("PRAGMA integrity_check").fetchone() == ("ok",),
                "Проверьте целостность таблиц",
            )
        if selection is not None:
            (folder / "family.ged").write_text(
                selected(book, data, selection), encoding="utf8"
            )
        require(not dest.exists() and not dest.is_symlink(), "Папка занята")
        folder.rename(dest)
    return {k: len(v) for k, v in tables.items()}
