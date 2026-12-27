"""Мой Род · единая точка входа для работы с семейным архивом."""

import argparse
import os
import sqlite3
import subprocess
import sys
from html import escape
from importlib import metadata, util
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ROUTES = {
    "quality": "quality",
    "mission": "mission",
    "firststeps": "firststeps",
    "international": "international",
    "proofdesk": "proofdesk",
    "budget": "budget",
    "matches": "matches",
    "trials": "trials",
    "transfer": "transfer",
    "gazetteer": "gazetteer",
    "lookup": "lookup",
    "start": "project",
    "build": "book",
    "plan": "strategy",
    "import": "exchange",
    "team": "collaborate",
    "early": "ancestry",
    "print": "pressbook",
    "language": "languages",
    **{
        key: key
        for key in (
            "office",
            "parish",
            "migration",
            "economy",
            "heritage",
            "fates",
            "population",
            "press",
            "scans",
            "research",
            "workspace",
            "watch",
            "inventories",
            "planner",
        )
    },
}
MINIMUM = {
    "playwright": (1, 50),
    "Pillow": (11, 3),
    "pypdf": (6, 1),
    "openpyxl": (3, 1, 5),
    "defusedxml": (0, 7, 1),
}
HELP = """Мой Род · личный архив
python scripts/studio.py КОМАНДА [параметры]

  doctor [--browser ПУТЬ]   проверка среды, без установки
  demo D                    учебный проект в новой папке D
  start D --root Имя        начало собственной книги
  status D                  сводка и план без изменения проекта
  build D [--browser ПУТЬ]  книга HTM, PDF и главная страница index.htm
  plan D --minutes 45       очередь проверок
  lookup                    Поиск по генеалогическим базам
  gazetteer                 Региональный указатель архивов
  transfer                  Обмен GEDCOM и GEDCOM X
  trials                    Испытания помощника на вымышленных семьях
  matches                   Генетическая генеалогия
  budget                    Расходы и проверка результата
  proofdesk                 Ручная проверка родственных связей
  international             Языки исследования
  firststeps                Первое знакомство и установка
  mission                   Единый поиск и проверка находок
  quality                   Комплексная проверка семейного исследования
  guide [раздел]            список тем или один справочник

Исследование · import, team, watch, language, early, parish, research,
  scans, inventories, migration, population, economy, press, fates,
  heritage, office, planner, workspace, print.
Справка по любой команде · добавьте --help. Путь D замените на свой.
"""


def diagnose(browser):
    ok = sys.version_info >= (3, 10)
    print("Python", sys.version.split()[0], "✓" if ok else "нужен 3.10 или новее")
    for package, minimum in MINIMUM.items():
        try:
            version = metadata.version(package)
            parts = tuple(int(x) for x in version.split(".")[: len(minimum)])
            compatible = parts >= minimum and (package != "playwright" or parts[0] == 1)
        except (metadata.PackageNotFoundError, ValueError):
            version = "проверьте установку"
            compatible = False
        ok &= compatible
        print(package, version, "✓" if compatible else "· см. scripts/requirements.txt")
    if not browser and util.find_spec("playwright"):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as api:
            browser = api.chromium.executable_path
    found = bool(browser and Path(browser).is_file() and os.access(browser, os.X_OK))
    print(
        "Файл браузера",
        "✓"
        if found
        else "не найден · укажите --browser или установите Chromium для Playwright",
    )
    try:
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(body)")
        print("Поиск SQLite FTS5 ✓")
    except sqlite3.Error:
        print("SQLite без FTS5 · полная выгрузка указателя недоступна")
    return 0 if ok and found else 1


def describe(book, minutes=60):
    from register import request_summary
    from strategy import evaluate

    plan = evaluate(book, minutes=minutes)
    return plan, request_summary(book.registry)


HOME_MARK = '<meta name="generator" content="MoyRod">'


def check_home(path):
    # В проектах, созданных до появления сводки, может быть свой указатель.
    # Не заменяем этот файл при обновлении книги.
    if path.exists():
        with path.open("rb") as source:
            if HOME_MARK.encode() not in source.read(512):
                raise ValueError(
                    "В проекте уже есть другой index.htm. Сохраните его под отдельным именем."
                )


def page(book, office):
    """Вставляем только экранированные значения за один проход, без данных в коде JS."""
    from book import field, identity

    from mission import home_index, fingerprint

    plan, requests = describe(book)
    candidates = sum(p["status"] == "candidate" for p in book.people.values())

    def person_link(k):
        return (
            f'<a href="book.htm#person-{escape(k)}">{field(book.people[k], "name")}</a>'
        )

    people = []
    for k, p in sorted(
        book.people.items(), key=lambda item: item[1]["name"].casefold()
    ):
        kind = "candidate" if p["status"] == "candidate" else "family"
        badge = (
            "Кандидат (?)"
            if kind == "candidate"
            else ("Корень" if k == book.root else "Семья")
        )
        people.append(
            f'<a class="person" href="book.htm#person-{escape(k)}" data-type="{kind}"><small>{escape(k)} · {badge}</small>{identity(p)}</a>'
        )
    agenda = []
    chosen = {id(r) for r in plan["session"]}
    for r in plan["queue"]:
        stage = "now" if id(r) in chosen else "later"
        agenda.append(f"""<article data-type="{stage}"><small>{person_link(r["person"])} · {r["minutes"]} мин</small>
        <h3>{escape(r["question"])}</h3><p>{escape(r["step"])}</p>
        <div>{escape(r["source"])} · приоритет {r["priority"]}</div></article>""")

    def items(lines, fallback):
        return (
            "".join(f"<li>{escape(s.removeprefix('- '))}</li>" for s in lines)
            or f"<li>{fallback}</li>"
        )

    return Template((ROOT / "assets/studio.htm").read_text(encoding="utf8")).substitute(
        marker=HOME_MARK,
        records=home_index(book),
        project_key=fingerprint(book),
        title=escape(book.d["title"]),
        root=person_link(book.root),
        family=len(book.people) - candidates,
        candidates=candidates,
        links=sum(bool(r.get("verified")) for r in book.d["links"]),
        sources=len(book.sources),
        people="".join(people),
        agenda="".join(agenda),
        minutes=60 - plan["remaining"],
        questions=plan["unresolved"],
        issues=items(
            book.audit.warnings,
            "Автоматическая проверка не выявила предупреждений. Сопоставьте выводы с подлинниками.",
        ),
        warnings=len(book.audit.warnings),
        letters=items(requests, "Реестр пока пуст."),
        count=len(requests),
        office='<a href="dashboard.htm">Открыть журнал ↗</a>' if office else "",
    )


def guide(topic):
    directory = ROOT / "references"
    guides = {
        p.stem: p for p in directory.glob("*.md") if p.is_file() and not p.is_symlink()
    }
    if topic:
        if topic not in guides:
            raise ValueError("Нет такого раздела. Список · studio.py guide")
        print(guides[topic].read_text(encoding="utf8"))
    else:
        for key, path in sorted(guides.items()):
            with path.open(encoding="utf8") as f:
                print(key.ljust(16), f.readline().lstrip("# ").strip())


def main(argv=None):
    os.umask(0o077)
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help"):
        print(HELP)
        return 0
    cmd, *rest = args
    if cmd in ROUTES:
        # Передаём путь отдельным параметром. Содержимое архивных данных
        # и имена файлов никогда не интерпретируются оболочкой.
        return subprocess.run(
            [sys.executable, str(HERE / (ROUTES[cmd] + ".py")), *rest], check=False
        ).returncode
    cli = argparse.ArgumentParser(prog=f"studio.py {cmd}", description=__doc__)
    try:
        if cmd == "guide":
            cli.add_argument("topic", nargs="?")
            guide(cli.parse_args(rest).topic)
        elif cmd == "doctor":
            cli.add_argument("--browser")
            return diagnose(cli.parse_args(rest).browser)
        elif cmd == "demo":
            cli.add_argument("folder")
            a = cli.parse_args(rest)
            return main(["parish", a.folder, "demo"])
        elif cmd == "status":
            cli.add_argument("folder", type=Path)
            cli.add_argument("--minutes", type=int, default=60)
            a = cli.parse_args(rest)
            from book import read_project
            from workspace import DRAFT, locked

            with locked(a.folder):
                if (a.folder / DRAFT).exists():
                    print("Показана основная версия. Есть отдельный черновик.")
                b, _ = read_project(a.folder)
                plan, requests = describe(b, a.minutes)
                print(
                    b.d["title"],
                    "· Карточек",
                    len(b.people),
                    "· Источников",
                    len(b.sources),
                    "· Обращений",
                    len(requests),
                )
                print(
                    "Открытых вопросов",
                    plan["unresolved"],
                    "· Сверить",
                    len(b.audit.warnings),
                )
                for r in plan["session"]:
                    print(r["person"], r["question"], r["step"], r["minutes"], "мин")
        else:
            cli.error("Неизвестная команда. См. studio.py --help")
    except (ValueError, OSError, KeyError, ImportError) as exc:
        cli.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
