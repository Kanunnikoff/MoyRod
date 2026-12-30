"""Местный поиск по изданиям. Записи библиотеки не публикуются в книге автоматически."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path
from zipfile import BadZipFile

import press_library as lib
import press_research as research
from evidence import require
from plates import read
from pypdf.errors import PdfReadError
from workspace import safe


def bibliography(data):
    title = data["title"].strip()
    require(title, "Введите заглавие")
    author = data.get("author", "")
    year = str(data.get("year", ""))
    place = data.get("place", "")
    editions = data.get("editions", [])
    return {
        "queries": [
            f'"{title}" {author} {year}'.strip(),
            f'"{title}" {place} краеведение'.strip(),
            f"{author} {place} библиографический указатель".strip(),
            *[f'"{t}" {author}'.strip() for t in data.get("variants", [])],
        ],
        "catalogues": [
            r
            for r in research.LIBRARIES
            if r["name"]
            in {
                "WorldCat",
                "Российская национальная библиотека",
                "Российская государственная библиотека",
                "Национальная электронная библиотека",
            }
        ],
        "editions": editions,
        "draft": (
            "Уважаемые сотрудники библиотеки!\n\n"
            f"Прошу Вас уточнить, есть ли в фонде библиотеки издание «{title}» {author} {year} "
            "и какой у него шифр. "
            f"Буду признателен, если Вы сможете проверить оглавление и именной указатель по теме «{data.get('topic', '[тема]')}» "
            "и подсказать, как получить нужные страницы с учётом прав на издание.\n\n"
            "Если работа потребует оплаты, прошу Вас заранее сообщить стоимость и дождаться моего согласия.\n\n"
            "Благодарю Вас за внимание к моей просьбе!\n\nС уважением,\n[имя]"
        ),
    }


def demo(folder):
    from plates import write
    from project import start

    assets = research.ASSETS
    data = read(assets / "example.json")
    news = read(assets / "press-example.json")
    data["sources"].extend(news["sources"])
    data["research"]["press"] = news["press"]
    start(folder, "Учебный пример")
    write(folder / "family.json", data)
    for name in ("note.png", "press-note.png"):
        shutil.copy(assets / name, folder / "media")
    for src, dst in (("desk.json", "office.json"), ("desk.csv", "requests.csv")):
        shutil.copy(assets / src, folder / dst)
    originals = folder / "originals"
    story = news["press"][0]
    (originals / "news.txt").write_text(
        story["title"]
        + "\n"
        + story["excerpt"]
        + "\nОкончание на 3-й полосе.\f"
        + news["press"][1]["text"],
        encoding="utf8",
    )
    write(
        originals / "index.json",
        [
            {
                "id": "Issue18",
                "title": "Голос пристани",
                "number": "18",
                "year": 1938,
                "files": ["news.txt"],
                "source": "Учебная расшифровка и пересказ, N1 и N7",
            },
            {
                "id": "Issue19",
                "title": "Голос пристани",
                "number": "19",
                "year": 1938,
                "files": [],
                "source": "Учебный перечень",
                "missing": "В учебной подборке нет копии",
            },
        ],
    )
    with lib.library(folder) as db:
        lib.ingest(db, originals / "index.json")
    return "Создан отдельный учебный проект"


def family_terms(folder):
    # Изменённый черновик может содержать ещё не проверенные гипотезы.
    # По умолчанию для очереди используем только опубликованную семью.
    data = read(safe(folder, "family.json"))
    forms = []
    for person in data["people"]:
        if person["status"] == "family":
            forms.append(person["name"].split()[0])
            if person.get("married"):
                forms.extend(person["married"].replace(";", ",").split(","))
    return list(
        dict.fromkeys(
            term.strip() for term in forms if term.strip() and term.strip() != "?"
        )
    )


def run(o):
    cmd = o.command
    if cmd == "demo":
        return demo(o.folder)
    if cmd == "catalog":
        return {
            "libraries": research.LIBRARIES,
            "handbooks": research.GUIDES,
            "professions": research.JOBS,
        }
    if cmd == "compare":
        pair = read(o.file)
        return research.compare(pair["known"], pair["mention"])
    if cmd == "book":
        return bibliography(read(o.file))
    if cmd == "plan":
        extra = read(o.profile) if o.profile else {}
        person = (
            research.profile(read(safe(o.folder, "family.json")), o.person)
            if o.person
            else extra
        )
        return research.plan(
            person, extra, read(o.editions or research.ASSETS / "press-titles.json")
        )
    with lib.library(o.folder) as db:
        if cmd == "index":
            return lib.ingest(db, o.file, o.models, o.lang)
        if cmd == "search":
            return [lib.search(db, term, o.distance, o.context) for term in o.terms]
        if cmd == "report":
            return lib.report(
                db, o.terms + (family_terms(o.folder) if o.family else []), o.distance
            )
        if cmd == "review":
            return lib.review(
                db,
                o.issue,
                o.page,
                o.quality,
                o.note,
                o.correction.read_text(encoding="utf-8-sig") if o.correction else None,
            )
        record = lib.page(db, o.issue, o.page)
        if cmd == "extract":
            return research.leads(record)
        return record


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    sub = cli.add_subparsers(dest="command", required=True)
    for name in (
        "demo",
        "index",
        "report",
        "search",
        "page",
        "extract",
        "review",
        "plan",
        "catalog",
        "book",
        "compare",
    ):
        parser = sub.add_parser(name)
        if name in ("index", "book", "compare"):
            parser.add_argument("file", type=Path)
        if name == "index":
            parser.add_argument("--models", type=Path)
            parser.add_argument("--lang", default="rus")
        if name in ("report", "search"):
            parser.add_argument("terms", nargs="+" if name == "search" else "*")
            parser.add_argument(
                "--distance", choices=range(lib.MAX_DISTANCE + 1), type=int, default=0
            )
        if name in ("page", "review", "extract"):
            parser.add_argument("issue")
            parser.add_argument("page", type=int)
        if name == "search":
            parser.add_argument("--context", action="append", default=[])
        if name == "report":
            parser.add_argument("--family", action="store_true")
        if name == "review":
            parser.add_argument("--quality", choices=sorted(lib.QUALITY), required=True)
            parser.add_argument("--note", required=True)
            parser.add_argument("--correction", type=Path)
        if name == "plan":
            parser.add_argument("--person")
            parser.add_argument("--profile", type=Path)
            parser.add_argument("--editions", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args), ensure_ascii=False, indent=2))
    except (
        OSError,
        ImportError,
        TypeError,
        KeyError,
        ValueError,
        AttributeError,
        IndexError,
        sqlite3.Error,
        BadZipFile,
        PdfReadError,
        subprocess.SubprocessError,
    ) as e:
        cli.error(str(e))


if __name__ == "__main__":
    os.umask(0o077)
    main()
