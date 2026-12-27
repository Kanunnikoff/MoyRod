"""Работа с архивной перепиской. Все изменения вносятся только в черновик."""

import argparse
import csv
import hashlib
import io
import json
import os
import tempfile
from datetime import date
from pathlib import Path

import attachments
import correspondence
import duplicates
import expenses
import institutions
import mailbox_import
import reassessment
import responses
from dashboard import who
from deadlines import agenda, iso
from evidence import require
from register import COLUMNS, REGISTRY
from workspace import DRAFT, locked, safe, verify_base

FILE = "office.json"
LISTS = ("institutions", "answers", "expenses", "restrictions")


def blank(rows):
    return {"baseline": len(rows), "details": {}, **{k: [] for k in LISTS}}


def write(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(raw)
    os.replace(stream.name, path)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def preserve_office(before, after):
    require(before["baseline"] == after["baseline"], "Нельзя сдвигать границу истории")
    for k in ("answers", "expenses", "restrictions"):
        require(
            after[k][: len(before[k])] == before[k],
            f"История {k} изменилась. Добавьте событие.",
        )


def view(book, info, today):
    require(
        set(info) == {"baseline", "details", *LISTS}
        and all(isinstance(info[k], list) for k in LISTS),
        "Проверьте структуру office.json",
    )
    rows = book.registry
    latest = correspondence.current(rows, info["baseline"])
    details = info["details"]
    require(
        isinstance(details, dict) and set(details) <= latest.keys(),
        "Неизвестное обращение в карточках",
    )
    index = institutions.directory(info["institutions"])
    answers = responses.review(info["answers"], latest, book.sources)
    # Не привязываем общий ответ ко всем вопросам цепочки по одной лишь теме.
    events = {
        (row["message_ref"].strip(), row["request_id"].strip())
        for row in rows
        if row.get("message_ref")
    }
    for message, key in answers:
        require((message, key) in events, "Нет события для этого письма и вопроса")
    for row in rows[info["baseline"] :]:
        require(
            set(who(row)) <= book.people.keys(), "Неизвестный код человека в реестре"
        )
        if row["source_id"]:
            require(row["source_id"] in book.sources, "Неизвестный источник события")
    amounts = expenses.totals(info["expenses"], latest)
    restrictions = {}
    for rule in info["restrictions"]:
        require(
            rule["text"].strip()
            and type(rule["active"]) is bool
            and rule["id"].strip(),
            "Уточните ограничение",
        )
        restrictions[rule["id"]] = rule
    current = []
    for key, row in latest.items():
        meta = details.get(key, {})
        if "institution_id" in meta:
            require(meta["institution_id"] in index, "Нет карточки учреждения")
        for entry in meta.get("dates", []):
            iso(entry["on"])
            require(
                entry["kind"] in {"срок учреждения", "напоминание", "ссылка", "счёт"}
                and entry["task"].strip()
                and type(entry.get("done", False)) is bool,
                "Уточните тип даты и действие",
            )
            if entry["kind"] != "напоминание":
                require(entry.get("basis", "").strip(), "Укажите основание срока")
        rank, due = agenda(row, meta, today)
        current.append(
            {
                **row,
                "request_id": key,
                "region": meta.get("region", ""),
                "rank": rank,
                "due": due,
            }
        )
    priority = {"высокий": 1, "средний": 2, "низкий": 3}
    current.sort(
        key=lambda r: (
            r["rank"],
            priority.get(r["priority"].casefold(), 4),
            r["request_id"],
        )
    )
    # Считаем письма отдельно от вопросов. Для записей без кода нельзя
    # определить число уникальных писем, поэтому это нижняя граница.
    sent = {
        r.get("message_ref", "").strip()
        for r in rows
        if r.get("event_type", "").casefold() == "отправка"
    }
    replies = {r["message"] for r in info["answers"]}
    return {
        "counts": {
            "outgoing": len(sent - {""}),
            "reviewed": len(replies),
            "awaiting": sum(
                r["status"].strip().casefold() in correspondence.SENT for r in current
            ),
        },
        "rows": current,
        "money": amounts,
        "today": today.isoformat(),
        "rules": [r["text"] for r in restrictions.values() if r["active"]],
        "directory": index,
    }


def checked_view(book, info):
    model = view(book, info, date.today())
    # Проверяем будущую выгрузку до записи события, чтобы ошибка не оставила
    # черновик, который невозможно повторно открыть обычной командой.
    from book import text
    from dashboard import sheets, value

    for _, _, keys, records in sheets(book, info, model):
        for row in records:
            for key in keys:
                if field := value(row, key).strip():
                    text(field)
    for rule in model["rules"]:
        text(rule)
    return model


def load(source, book):
    path = safe(source, FILE)
    if not path.exists():
        return ""
    info = json.loads(path.read_bytes())
    model = checked_view(book, info)
    book.office = (info, model)
    reminders = ["\n## Ограничения и ближайшие действия", *model["rules"]]
    for row in model["rows"]:
        if row["rank"] <= 2:
            reminders.append(
                f"- {row['request_id']} · {row['due']} · {row['next_action']}"
            )
    return "\n".join(reminders) + "\n"


def record(book, info, draft, data):
    registry = safe(draft, "requests.csv")
    require(
        registry.read_text(encoding="utf-8-sig").splitlines()[0] == REGISTRY.strip(),
        "Старый реестр доступен для чтения. Подготовьте отдельную рабочую копию расширенного формата.",
    )
    require(isinstance(data, list) and data, "Нужен список новых событий")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=COLUMNS)
    for row in data:
        require(
            set(row) <= set(COLUMNS) and all(isinstance(v, str) for v in row.values()),
            "Поля события должны быть текстовыми",
        )
        item = {**dict.fromkeys(COLUMNS, ""), **row}
        require(
            not any(v.lstrip().startswith(("=", "+", "-", "@")) for v in item.values()),
            "Уберите начальный знак формулы из поля CSV",
        )
        writer.writerow(item)
        book.registry.append(item)
    checked_view(book, info)
    raw = registry.read_bytes()
    write(
        registry,
        raw + (b"" if raw.endswith(b"\n") else b"\n") + output.getvalue().encode(),
    )
    return {"added": len(data)}


def run(args):
    from book import Book, read_project

    folder = args.folder.expanduser().resolve()
    cmd = args.command
    if cmd == "import":
        return mailbox_import.archive(folder, args.file, args.role)
    if cmd == "mail":
        return mailbox_import.threads(mailbox_import.catalogue(folder))
    if cmd == "read":
        return list(attachments.read(args.file, args.models, args.lang))
    if cmd == "letter":
        return correspondence.letter(args.topic, args.lang, args.context, args.body)
    if cmd == "fingerprint":
        return correspondence.fingerprint(json.loads(args.file.read_bytes()))
    if cmd == "inspect":
        return responses.inspect_text(args.file.read_text(encoding="utf8"))
    with locked(folder):
        draft = safe(folder, DRAFT)
        staged = draft.is_dir()
        if cmd in {"init", "event", "accept"}:
            require(staged, "Начните черновик через workspace.py begin")
            verify_base(folder, draft)
        book, _ = read_project(folder, staged)
        if cmd == "init":
            require(not safe(draft, FILE).exists(), "Переписка уже подключена")
            # init отделяет уже опубликованную историю от новых событий.
            prior = read_project(folder)[0].registry
            require(
                prior == book.registry, "Подключите переписку до внесения новых событий"
            )
            write(draft / FILE, encode(blank(prior)))
            return "Создан draft/office.json"
        require(hasattr(book, "office"), "Сначала выполните init")
        info, model = book.office
        if cmd == "event":
            return record(book, info, draft, json.loads(args.file.read_bytes()))
        if cmd == "plan":
            context = args.context
            if args.person:
                require(args.person in book.people, "Неизвестный человек")
                context += " " + json.dumps(
                    book.people[args.person], ensure_ascii=False
                )
                for e in book.d["entries"]:
                    if args.person in e.get("people", []):
                        context += " " + e["text"]

                for row in model["rows"]:
                    if args.person in who(row):
                        context += " " + " ".join(
                            row[k] for k in ("question", "answer", "region")
                        )
                research = book.d.get("research", {})
                for e in [*research.get("events", []), *research.get("fates", [])]:
                    if args.person == e["person"]:
                        context += " " + e["text"]
                        context += " " + {
                            "draft": "призыв",
                            "capture": "плен",
                            "arrest": "репрессии",
                        }.get(e.get("kind"), "")
                        context += " " + book.study.places.get(e.get("place"), {}).get(
                            "name", ""
                        )
            return institutions.plan(model["directory"], context)
        if cmd == "duplicates":
            return duplicates.suggest(
                json.loads(args.file.read_bytes()),
                {r["request_id"]: r for r in model["rows"]},
                info["details"],
            )
        if cmd == "search":
            return list(reassessment.scan(folder, book.d, args.terms))
        if cmd in {"preview", "accept"}:
            proposal = json.loads(args.file.read_bytes())
            require(
                proposal["request"] in {r["request_id"] for r in model["rows"]},
                "Неизвестный вопрос",
            )
            iso(proposal["date"])
            new, delta = reassessment.changes(book.d, proposal)
            check = Book(folder, new, book.registry)
            check.html()
            matches = (
                list(reassessment.scan(folder, book.d, proposal["terms"]))
                if proposal.get("terms")
                else []
            )
            # Изменение запрета, письма либо расшифровки после просмотра требует новой сверки.
            token = hashlib.sha256(
                encode([book.d, book.registry, info, proposal, matches])
            ).hexdigest()
            if cmd == "accept":
                require(
                    token == args.review,
                    "Выписка или книга изменились. Повторите preview",
                )
                write(draft / "family.json", encode(new))
            return {
                "review": token,
                "changes": delta,
                "warnings": check.audit.warnings,
                "related": [
                    r["request_id"]
                    for r in model["rows"]
                    if r["request_id"] != proposal["request"]
                    and set(who(r)).intersection(
                        f["person"] for f in proposal["findings"]
                    )
                ],
                "matches": matches,
                "source": proposal["source"],
                "log": new["log"][-1],
                "rules": model["rules"],
                "plan": institutions.plan(
                    model["directory"],
                    " ".join(
                        [
                            proposal["summary"],
                            proposal["next"],
                            *proposal.get("terms", []),
                        ]
                    ),
                ),
                "next": proposal["next"],
                "tasks": check.study.tasks,
                "draft_updated": cmd == "accept",
            }
        from dashboard import COLUMNS as visible

        return {
            **model,
            "rows": [
                {
                    key: value
                    for key, value in row.items()
                    if key in (*visible, "rank", "date")
                }
                for row in model["rows"]
            ],
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    sub = cli.add_subparsers(dest="command", required=True)
    for cmd in (
        "init",
        "event",
        "report",
        "plan",
        "duplicates",
        "search",
        "import",
        "mail",
        "inspect",
        "read",
        "preview",
        "accept",
        "letter",
        "fingerprint",
    ):
        p = sub.add_parser(cmd)
        if cmd in {
            "event",
            "duplicates",
            "import",
            "inspect",
            "read",
            "preview",
            "accept",
            "fingerprint",
        }:
            p.add_argument("file", type=Path)
        if cmd == "import":
            p.add_argument(
                "--role",
                choices=("входящие", "отправленные", "черновики", "архив", "смешанные"),
                default="смешанные",
            )
        if cmd == "read":
            p.add_argument("--models", type=Path)
            p.add_argument("--lang", default="rus")
        if cmd == "accept":
            p.add_argument("--review", required=True)
        if cmd == "plan":
            p.add_argument("--person")
            p.add_argument("--context", default="")
        if cmd == "search":
            p.add_argument("terms", nargs="+")
        if cmd == "letter":
            p.add_argument("topic", choices=correspondence.LIBRARY["topics"])
            p.add_argument("--lang", default="ru")
            p.add_argument("--body", default="")
            p.add_argument("--context", required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args), ensure_ascii=False, indent=2))
    except (
        KeyError,
        TypeError,
        OSError,
        ValueError,
        csv.Error,
        ImportError,
        IndexError,
        AttributeError,
    ) as error:
        cli.error(str(error))


if __name__ == "__main__":
    os.umask(0o077)
    main()
