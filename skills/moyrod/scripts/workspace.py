"""Сохранение состояния проекта между сеансами. Работает только с локальными файлами."""

import argparse
import csv
import io
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from evidence import DECISIONS, Coverage, require
from register import request_summary

REPORTS = ("dashboard.htm", "dashboard.pdf", "requests.xlsx")
EDITABLE = (
    "parish.json",
    "migration.json",
    "economy.json",
    "population.json",
    "office.json",
    "family.json",
    "plan.csv",
    "requests.csv",
    "notes/next.md",
)
OUTPUTS = ("book.htm", "book.pdf")
DRAFT = "draft"
HISTORY = "history"
HOME = "index.htm"
HANDOFF = "notes/resume.md"


def safe(base, name):
    path = base
    for part in Path(name).parts:
        require(part not in (".", "..") and not Path(part).anchor, "Неверный путь")
        path = path / part
        require(not path.is_symlink(), f"Запрещена символическая ссылка · {name}")
    return path


@contextmanager
def locked(folder):
    # Создание через O_EXCL исключает две одновременные сборки одного проекта.
    lock = folder / ".book.lock"
    with lock.open("x") as stream:
        stream.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink()


def stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def inputs(folder):
    for name in (*EDITABLE, *OUTPUTS, *REPORTS, HOME, HANDOFF):
        file = safe(folder, name)
        if file.exists():
            require(file.is_file(), f"Ожидался файл {name}")
            yield name
    for name in ("media", "art"):
        for path in safe(folder, name).rglob("*"):
            require(not path.is_symlink(), "Ссылка среди материалов")
            if path.is_file():
                yield path.relative_to(folder).as_posix()


def snapshot(folder, suffix):
    history = safe(folder, HISTORY)
    history.mkdir(exist_ok=True, mode=0o700)
    target = history / (stamp() + "-" + suffix + ".zip")
    with tempfile.TemporaryDirectory(dir=history) as tmp:
        pending = Path(tmp) / "private.zip"
        with ZipFile(pending, "x", compression=ZIP_DEFLATED) as archive:
            for name in sorted(inputs(folder)):
                archive.write(folder / name, name)
        with ZipFile(pending) as archive:
            require(archive.testzip() is None, "Ошибка чтения резервной копии")
        pending.replace(target)
    return target


def begin(folder):
    with locked(folder):
        draft = safe(folder, DRAFT)
        require(
            not draft.exists(),
            "Уже есть черновик. Продолжите его или сохраните отдельно.",
        )
        require(safe(folder, "family.json").is_file(), "Нет family.json")
        backup = snapshot(folder, "before")
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            staged = Path(tmp) / DRAFT
            staged.mkdir(mode=0o700)
            with ZipFile(backup) as archive:
                for name in EDITABLE:
                    if name in archive.namelist():
                        archive.extract(name, staged)
            (staged / "base.txt").write_text(backup.name, encoding="utf8")
            staged.rename(draft)
        return backup


def editable_state(folder):
    # Редактор пользователя не обязан учитывать блокировку сборщика.
    # Сравниваем содержимое, включая файлы плана и переписки.
    return {
        k: safe(folder, k).read_bytes() for k in EDITABLE if safe(folder, k).is_file()
    }


def archived_rows(archive, key):
    text = archive.read(key).decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline=""), strict=True))


def verify_base(folder, draft):
    name = safe(draft, "base.txt").read_text(encoding="utf8")
    require(
        Path(name).name == name and name.endswith("-before.zip"),
        "Нет исходной копии черновика",
    )
    with ZipFile(safe(folder, HISTORY + "/" + name)) as archive:
        for key in EDITABLE:
            current = safe(folder, key)
            staged = safe(draft, key)
            if key in archive.namelist():
                require(staged.is_file(), f"В черновике пропал {key}")
                require(
                    current.is_file() and current.read_bytes() == archive.read(key),
                    f"После начала работы изменился {key}. Сначала согласуйте версии.",
                )
                if key == "parish.json":
                    from parish_data import preserve as preserve_parish

                    preserve_parish(
                        json.loads(archive.read(key)), json.loads(staged.read_bytes())
                    )
                if key == "migration.json":
                    from journeys import preserve as preserve_migration

                    preserve_migration(
                        json.loads(archive.read(key)), json.loads(staged.read_bytes())
                    )
                if key == "economy.json":
                    from property_history import preserve as preserve_economy

                    preserve_economy(
                        json.loads(archive.read(key)), json.loads(staged.read_bytes())
                    )
                if key == "population.json":
                    from settlement import keyed

                    before = json.loads(archive.read(key))
                    after = json.loads(staged.read_bytes())
                    for table in ("records", "coverage", "sources", "gaps"):
                        require(
                            keyed(before.get(table, [])).keys()
                            <= keyed(after.get(table, [])).keys(),
                            "Пропали строки описи населения · " + table,
                        )
                    updated = keyed(after["records"])
                    for record in before["records"]:
                        require(
                            len(updated[record["id"]]["members"])
                            >= len(record["members"]),
                            "Сократился состав записи · " + record["id"],
                        )
                if key == "office.json":
                    from office import preserve_office

                    preserve_office(
                        json.loads(archive.read(key)), json.loads(staged.read_bytes())
                    )
                if key.endswith(".csv"):
                    rows = archived_rows(archive, key)
                    with staged.open(encoding="utf-8-sig", newline="") as f:
                        new = list(csv.reader(f, strict=True))
                    require(
                        new
                        and rows
                        and new[0] == rows[0]
                        and all(len(r) == len(new[0]) for r in new),
                        f"Проверьте заголовок и столбцы {key}",
                    )
                    if key == "requests.csv":
                        require(
                            new[: len(rows)] == rows,
                            "Сохраните прежние события обращений и добавьте новые в конце",
                        )
            else:
                if key == "office.json" and staged.exists():
                    # Отметку прежнего формата вычисляем по исходной копии. Иначе
                    # при подключении можно случайно пропустить проверку новых строк.
                    data = json.loads(staged.read_bytes())
                    count = 0
                    if "requests.csv" in archive.namelist():
                        count = len(archived_rows(archive, "requests.csv")) - 1
                    require(
                        data["baseline"] == count,
                        "Граница реестра отличается от исходной копии",
                    )
                require(not current.exists(), f"После начала работы появился {key}")


def preserve(previous, data):
    if "schema" in previous:
        require(
            previous["schema"] == data.get("schema")
            or (previous["schema"] == "1.1" and data.get("schema") == "1.2"),
            "Нельзя отключить проверку формата",
        )
    for key in ("hypotheses", "log"):
        old = previous.get(key, [])
        require(
            data.get(key, [])[: len(old)] == old,
            f"Прежние записи {key} изменены. Добавьте новую строку.",
        )
    for key in ("fates", "formations", "theories", "press", "memories"):
        before = {item["id"] for item in previous.get("research", {}).get(key, [])}
        after = {item["id"] for item in data.get("research", {}).get(key, [])}
        require(before <= after, f"Пропали записи раздела {key}. Проверьте черновик.")
    new = {row["source"]: row for row in data.get("coverage", [])}
    for r in previous.get("coverage", []):
        current = new.get(r["source"])
        # Иначе уменьшение общего числа кадров скроет ещё не просмотренный конец дела.
        require(
            current
            and current["total"] >= r["total"]
            and set(r["roles"]) <= set(current["roles"]),
            "Нельзя сокращать границы прежней серии или перечень граф",
        )
        numbers = {f["n"] for f in current["frames"]}
        require(
            all(f["n"] in numbers for f in r["frames"]),
            "Пропали ранее учтённые кадры",
        )


def latest(folder):
    items = sorted(safe(folder, HISTORY).glob("*-edition.zip"))
    if items:
        with ZipFile(safe(folder, HISTORY + "/" + items[-1].name)) as archive:
            return json.loads(archive.read("family.json"))
    return None


def resume(folder, data, warnings=()):
    """Сводку всегда собираем заново, в том числе после прерванной работы."""
    lines = [
        "# Продолжение исследования",
        "",
        "Личная памятка. Проверьте ограничения и разрешения заново по текущему диалогу.",
        "",
        f"Людей — {len(data['people'])}, источников — {len(data['sources'])}, связей — {len(data['links'])}.",
    ]
    note = safe(folder, "notes/next.md")
    if note.is_file():
        lines.extend(["", note.read_text(encoding="utf8").strip()])
    if data["log"]:
        last = data["log"][-1]
        lines.extend(
            [
                "",
                "## Последняя проверка",
                f"{last['date']} · {last['title']} · {', '.join(last['refs'])}",
                last["text"],
                "Далее — " + last["next"],
            ]
        )
    lines.extend(["", "## Кадры и незакрытые вопросы"])
    for row in data.get("coverage", []):
        series = Coverage(row, {r["id"] for r in data["sources"]})
        lines.append("- " + series.summary())
        if series.pending:
            n = min(series.pending)
            remaining = set(series.roles) - set(
                series.frames.get(n, {}).get("roles", [])
            )
            lines.append(
                f"  Кадр {n} · "
                + (" / ".join(sorted(remaining)) or "сверить неполное чтение")
            )
    decisions = {h["topic"]: h for h in data.get("hypotheses", [])}
    for h in decisions.values():
        lines.append(
            f"- {h['id']} · {DECISIONS[h['status']]} · {h['text']} · {h['next']}"
        )
    for person in data["people"]:
        if person["status"] == "candidate":
            lines.append(f"- {person['id']} · {person['question']}")
    matters = []
    for person in data["people"]:
        matters.extend(
            (person["id"], x)
            for x in [
                person,
                *person.get("facts", []),
                *person.get("evidence", {}).values(),
            ]
        )
    matters.extend((r["title"], r) for r in data["entries"])
    for key, item in matters:
        if item.get("verify"):
            lines.append(f"- {key} · {', '.join(item['refs'])} · {item['verify']}")
    for name in ("plan.csv", "requests.csv"):
        path = safe(folder, name)
        if not path.is_file():
            continue
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream, strict=True))
        if rows:
            lines.extend(["", "## " + name])
            if name == "requests.csv":
                lines.extend(request_summary(rows))
            else:
                fields = (
                    "priority",
                    "person",
                    "question",
                    "source",
                    "status",
                    "next_step",
                )
                lines.extend(
                    "- " + " · ".join(r.get(f) or "—" for f in fields) for r in rows
                )
    if warnings:
        lines.extend(["", "## Сверить вручную", *("- " + w for w in warnings)])
    return "\n".join(lines) + "\n"


def publish(folder, work, changes, draft):
    """При сбое замены любого файла возвращаем уже заменённые файлы."""
    if draft:
        verify_base(folder, draft)
    else:
        snapshot(folder, "before")
    undo = work / "undo"
    replaced = []
    try:
        for key, path in changes.items():
            dest = safe(folder, key)
            dest.parent.mkdir(exist_ok=True, mode=0o700)
            if dest.exists():
                (undo / key).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, undo / key)
            candidate = work / "ready" / key
            candidate.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, candidate)
            os.replace(candidate, dest)
            replaced.append(key)
        if draft:
            saved = folder / HISTORY / (stamp() + "-draft")
            draft.rename(saved)
        try:
            snapshot(folder, "edition")
        except Exception:
            if draft:
                saved.rename(draft)
            raise
    except Exception:
        for key in reversed(replaced):
            if (undo / key).exists():
                os.replace(undo / key, folder / key)
            else:
                (folder / key).unlink()
        raise


def restore(archive_path, target):
    """Извлекаем разрешённые части только в новый каталог, не трогая исходное дело."""
    require(
        not target.exists() and not target.is_symlink(),
        "Для восстановления укажите новую папку",
    )
    with ZipFile(archive_path) as archive:
        allowed = set(EDITABLE + OUTPUTS + REPORTS + (HOME, HANDOFF))
        names = archive.namelist()
        require(
            "family.json" in names and len(set(names)) == len(names),
            "Нужна копия с family.json",
        )
        for name in names:
            require(
                (name in allowed or name.startswith(("media/", "art/")))
                and "\\" not in name
                and ":" not in name
                and ".." not in name.split("/"),
                "Недопустимый путь в архиве",
            )
        require(archive.testzip() is None, "Повреждённая копия")
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            base = Path(tmp) / "restored"
            for name in names:
                archive.extract(name, base)
            (base / ".gitignore").write_text("*\n", encoding="utf8")
            base.rename(target)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["begin", "restore"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.action == "begin":
        print(begin(args.folder.expanduser().resolve()))
    elif args.archive:
        restore(args.archive, args.folder.expanduser())
    else:
        parser.error("Укажите --archive")
