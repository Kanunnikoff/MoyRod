"""Обмен отдельными вопросами. Связь кодов с людьми остаётся у составителя."""

import argparse
import json
import os
import secrets
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

from book import Book, read_project, text
from evidence import require, valid_id
from exchange import digest, readable
from plates import read, write
from workspace import DRAFT, locked, safe


def create(path, item):
    with path.open("x", encoding="utf8") as f:
        json.dump(item, f, ensure_ascii=False, indent=2)


def invite(root, person, question, dest, alias):
    require(valid_id(alias), "Нужен условный код участника")
    text(question)
    with locked(root):
        b, _ = read_project(root)
        key = "T" + secrets.token_hex(10)
        task = {"token": key, "question": question}
        vault = safe(root, "team")
        vault.mkdir(mode=0o700, exist_ok=True)
        require(
            not dest.resolve().is_relative_to(root.resolve()),
            "Подготовьте отдельную папку передачи",
        )
        create(
            vault / (key + ".json"),
            {
                **task,
                "alias": alias,
                "person": person,
                "base": digest(b.people[person]),
            },
        )
        create(dest, task)
        return task


def answer(task, value, basis, allow):
    require(
        set(task) == {"token", "question"} and valid_id(task["token"]),
        "Проверьте карточку",
    )
    for v in [value, basis, task["question"]]:
        text(v)
    return {**task, "answer": value, "basis": basis, "book": allow}


def collect(root, b, responses, decisions):
    data = deepcopy(b.d)
    people = {p["id"]: p for p in data["people"]}
    review = {}
    groups = defaultdict(list)
    for row in responses:
        key = row["token"]
        require(
            valid_id(key) and type(row["book"]) is bool,
            "Нужны код приглашения и решение о передаче",
        )
        task = read(safe(root, "team/" + key + ".json"))
        require(
            task["token"] == key
            and task["question"] == row["question"]
            and set(row) == {"question", "token", "book", "answer", "basis"},
            "Изменён вопрос или состав карточки",
        )
        text(row["answer"])
        text(row["basis"])
        pid = task["person"]
        rid = "C" + readable(digest(row)[:20])
        if rid in review:
            continue
        groups[pid, task["question"]].append(rid)
        review[rid] = {
            "person": pid,
            "alias": task["alias"],
            "stale": task["base"] != digest(b.people[pid]),
            "present": rid in b.sources,
            **row,
        }
    require(set(decisions) <= review.keys(), "Нет ответа с указанным кодом")
    for ids in groups.values():
        variations = {review[i]["answer"].strip().casefold() for i in ids}
        for rid in ids:
            item = review[rid]
            item["different"] = len(variations) > 1
            decision = decisions.get(rid, "hold")
            require(
                decision in {"hold", "skip", "include", "rechecked"},
                "Неизвестное решение",
            )
            item["decision"] = decision
            if item["present"] or decision in {"hold", "skip"}:
                continue
            require(item["book"] is True, "Нет согласия на книгу")
            require(
                not item["stale"] or decision == "rechecked",
                "Карточка человека изменилась. Проверьте заново",
            )
            # Разные ответы одного собеседника имеют общее происхождение.
            # Свидетельства не переписывают биографию и не создают родство.
            data["sources"].append(
                {
                    "id": rid,
                    "kind": "family",
                    "origin": "T" + readable(digest(item["alias"])[:20]),
                    "title": "Семейный рассказ · " + item["alias"],
                    "locator": "Ответ " + rid + " · " + item["basis"],
                }
            )
            people[item["person"]].setdefault("facts", []).append(
                {
                    "text": item["question"] + " — " + item["answer"] + " (?)",
                    "category": "lead",
                    "verify": "Сверить семейное свидетельство с документами.",
                    "refs": [rid],
                }
            )
    Book(root, data).html()
    return data, {"responses": review, "preview": digest([b.d, review, data])}


def review(root, files, decisions, approval):
    with locked(root):
        draft = safe(root, DRAFT)
        if approval:
            require(draft.is_dir(), "Создайте черновик workspace.py begin")
        book, _ = read_project(root, draft.is_dir())
        data, report = collect(root, book, [read(f) for f in files], decisions)
        if approval:
            require(approval == report["preview"], "Изменения после просмотра")
            # Журнал частный. При повторном запуске состав книги вычисляется
            # по источникам в проекте, а не по наличию файла журнала.
            if data != book.d:
                write(safe(draft, "family.json"), data)
            write(
                safe(root, "team/review-" + approval + ".json"),
                {"decisions": decisions, "codes": list(report["responses"])},
            )
        return report


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    i = sub.add_parser("ask")
    i.add_argument("root", type=Path)
    i.add_argument("person")
    i.add_argument("alias")
    i.add_argument("question")
    i.add_argument("dest", type=Path)
    r = sub.add_parser("answer")
    r.add_argument("question", type=Path)
    r.add_argument("dest", type=Path)
    r.add_argument("--book", action="store_true")
    c = sub.add_parser("review")
    c.add_argument("root", type=Path)
    c.add_argument("files", nargs="+", type=Path)
    c.add_argument("--decisions", type=Path)
    c.add_argument("--approve")
    a = cli.parse_args()
    try:
        if a.mode == "ask":
            result = invite(a.root, a.person, a.question, a.dest, a.alias)
        elif a.mode == "answer":
            task = read(a.question)
            print(task["question"])
            response = answer(
                task, input("Ваш ответ → "), input("Откуда известно → "), a.book
            )
            create(a.dest, response)
            result = {"book": a.book}
        else:
            result = review(
                a.root, a.files, read(a.decisions) if a.decisions else {}, a.approve
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as e:
        cli.error(str(e))


if __name__ == "__main__":
    main()
