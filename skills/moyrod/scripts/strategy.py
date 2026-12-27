"""Объяснимый план следующего сеанса. Никаких автоматических расходов."""

import argparse
import json
import os
from graphlib import TopologicalSorter
from pathlib import Path

from book import read_project, text
from evidence import require, valid_id
from exchange import MAX_SIZE, decode, digest, proposal
from plates import read
from workspace import locked

STATES = {"open", "done", "negative", "paused", "waiting", "blocked"}
DEFERRED_ACCESS = {"fee": "paid", "room": "room"}
ACCESS = {"free", "account", "letter", "unknown", *DEFERRED_ACCESS.values()}
REVIEW_REASON = (
    "Сначала оценить находки в открытых бесплатных источниках "
    "и проверить, ожидается ли ответ по этому вопросу."
)
WEIGHTS = {"direct": 4, "context": 1, "index": 2}


def template(book):
    out = {}
    for item in book.study.tasks:
        pid = item["person"]
        key = "Q" + digest([pid, item["text"], item["step"]])[:14]
        out[key] = {
            "person": pid,
            "question": item["text"],
            "requires": [],
            "options": [],
        }
    # Уточняем существующие вопросы по описям. Завершённые и отложенные
    # цели не открываем повторно из-за совпадения места и года.
    from holdings import remote_access, signature
    from planner import investigate

    for g in book.study.raw.get("targets", []):
        if g.get("status", "active") != "active":
            continue
        result = investigate(book.study, g)
        label = f"{result['place']['name']} · {g['year']} · {g['kind']}"
        for q in out.values():
            if (q["person"], q["question"]) != (g["person"], label):
                continue
            for h in result["cases"]:
                # Даже бесплатный читальный зал требует личного визита.
                # В очередь из дома попадает только проверенная удалённая копия.
                remote = remote_access(h)
                access = remote or DEFERRED_ACCESS.get(h["access"], "unknown")
                q["options"].append(
                    {
                        "source": book.study.repositories[h["repository"]]["name"]
                        + " · "
                        + signature(h),
                        "expected": h["title"],
                        "step": "Сверить разворот и соседние записи."
                        if remote
                        else "Проверить условия и бесплатные копии.",
                        "type": "direct" if remote else "index",
                        "minutes": 25,
                        "access": access,
                    }
                )
    return out


def paths(book):
    distance = {book.root: 0}
    for p in book.order:
        for other, _, _ in book.kin[p]:
            distance.setdefault(other, distance[p] + 1)
    return distance


def evaluate(book, inputs=None, minutes=60):
    require(type(minutes) is int and minutes > 0, "Нужен бюджет времени в минутах")
    current = template(book)
    inputs = inputs or {}
    require(isinstance(inputs, dict), "Нужен словарь вопросов")
    questions = {**current, **inputs}
    graph = {}
    for key, q in questions.items():
        require(
            valid_id(key) and q["person"] in book.people,
            "Проверьте код вопроса и человека",
        )
        text(q["question"])
        deps = q.get("requires", [])
        require(
            isinstance(deps, list)
            and set(deps) <= questions.keys()
            and len(set(deps)) == len(deps),
            "Неизвестная или повторная зависимость",
        )
        graph[key] = deps
    order = list(TopologicalSorter(graph).static_order())
    children = {k: set() for k in questions}
    for k in reversed(order):
        for dep in graph[k]:
            children[dep].update({k} | children[k])
    tasks = {
        "Q" + digest([t["person"], t["text"], t["step"]])[:14]: t
        for t in book.study.tasks
    }
    distance = paths(book)
    ready = []
    deferred = []
    decisions = {}
    for key in order:
        q = questions[key]
        t = tasks.get(key, {})
        if t:
            require(
                t["person"] == q["person"] and t["text"] == q["question"],
                "Не заменяйте вопрос под существующим кодом",
            )
        pid = q["person"]
        state = q.get("status", "open")
        require(state in STATES, "Неизвестный статус вопроса")
        if state != "open":
            text(q["result"])
        waiting = [dep for dep in graph[key] if decisions[dep] != "done"]
        choices = q.get("options", [])
        require(isinstance(choices, list), "Проверьте источники")
        decisions[key] = state
        rows = []
        seen = set()
        for c in choices or [
            {
                "source": "Уточнение плана",
                "expected": q["question"],
                "step": t.get("step", "Подобрать источник по месту и периоду."),
                "access": "free",
                "type": "context",
                "minutes": 10,
            }
        ]:
            for k in ("source", "expected", "step"):
                text(c[k])
            access = c["access"]
            cost = c["minutes"]
            status = c.get("status", "open")
            require(
                access in ACCESS
                and type(cost) is int
                and cost > 0
                and status in STATES
                and c["type"] in WEIGHTS,
                "Проверьте доступ, статус, время и тип",
            )
            if status != "open":
                text(c["result"])
            same = (c["source"], c["step"])
            require(same not in seen, "Проверка источника повторена")
            seen.add(same)
            origin = c.get("origin")
            if origin:
                require(valid_id(origin), "Уточните происхождение")
            old = {book.audit.origins.get(i) for i in t.get("refs", [])}
            # Неизвестная зависимость от прежних документов не даёт прибавки.
            independent = (
                2 if origin and old and origin not in old and None not in old else 0
            )
            score = {
                "исходный приоритет": t.get("rank", 2),
                "тип источника": WEIGHTS[c["type"]],
                "новое происхождение": independent,
                "открывает вопросы": min(len(children[key]), 4),
                "трудоёмкость": -min(cost // 30, 4),
            }
            total = sum(score.values())
            row = {
                "id": key,
                "person": pid,
                "question": q["question"],
                "distance": distance.get(pid),
                "why": score,
                "priority": total,
                "unlocks": sorted(children[key]),
                "source": c["source"],
                "step": c["step"],
                "expected": c["expected"],
                "access": access,
                "minutes": cost,
                "waiting": waiting,
                "origin": origin,
            }
            if (
                state != "open"
                or status != "open"
                or waiting
                or access not in ("free", "account")
            ):
                row.update(
                    reason=q.get("result")
                    or c.get("result")
                    or (
                        "Сначала зависимые вопросы"
                        if waiting
                        else REVIEW_REASON
                        if access in DEFERRED_ACCESS.values()
                        else "Уточнить доступ или согласовать действие"
                    )
                )
                deferred.append(row)
            else:
                rows.append(row)
        ready.extend(rows)
    ready.sort(
        key=lambda r: (
            r["distance"] if r["distance"] != None else len(distance) + 1,
            -r["priority"],
            r["minutes"],
            r["id"],
        )
    )
    used = set()
    plan = []
    remaining = minutes
    for r in ready:
        # Одну линию происхождения по одному вопросу достаточно проверить
        # один раз за подход. Другие копии остаются видимыми в очереди.
        token = (r["id"], r["origin"] or r["source"])
        if token in used or r["minutes"] > remaining:
            continue
        plan.append(r)
        used.add(token)
        remaining -= r["minutes"]
    return {
        "session": plan,
        "remaining": remaining,
        "queue": ready,
        "deferred": deferred,
        "unresolved": len([k for k in order if decisions[k] != "done"]),
        "people": len(distance),
    }


def discrepancies(book, path, encoding="utf-8-sig"):
    """Пересчитываем сравнение для текущей версии книги без импорта."""
    require(path.stat().st_size <= MAX_SIZE, "Слишком большой файл")
    people, pairs, issues = decode(path.read_bytes(), encoding)
    review = proposal(book.d, people, pairs)
    tasks = {}
    labels = {"born": "рождение", "died": "смерть"}
    namesakes = {item for group in review["same_names"] for item in group}
    for key, matches in review["matches"].items():
        for match in matches:
            person = match["id"]
            row = people[key]
            reasons = [labels[k] for k in match["differences"]]
            if key in namesakes or len(matches) > 1:
                reasons.append("есть тёзки или несколько совпадений")
            if not reasons:
                continue
            # В тексте задания нет внешних имён, контактов или адресов.
            # Изменение сравниваемых данных снимает старое решение только для этой пары.
            token = "G" + digest([key, row, book.people[person], reasons])[:14]
            tasks[token] = {
                "person": person,
                "question": "Один ли это человек? Сверить · "
                + ", ".join(reasons)
                + ".",
                "options": [
                    {
                        "type": "index",
                        "access": "free",
                        "minutes": 10,
                        "source": f"GEDCOM · строка {row['line']}",
                        "expected": "Различить людей или установить причину расхождения",
                        "step": "Сверить родителей, место и даты по исходным записям. Не объединять автоматически.",
                    }
                ],
            }
    return tasks, issues


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    cli.add_argument("--plan", type=Path)
    cli.add_argument(
        "--gedcom",
        type=Path,
        help="Добавить в очередь расхождения и тёзок без применения импорта",
    )
    cli.add_argument(
        "--encoding", choices=("utf-8-sig", "utf-16", "cp1251"), default="utf-8-sig"
    )
    cli.add_argument("--minutes", type=int, default=60)
    cli.add_argument("--template", type=Path)
    cli.add_argument("--draft", action="store_true")
    a = cli.parse_args()
    try:
        with locked(a.project):
            b, _ = read_project(a.project, a.draft)
            additional, issues = (
                discrepancies(b, a.gedcom, a.encoding) if a.gedcom else ({}, [])
            )
            custom = read(a.plan) if a.plan else {}
            require(isinstance(custom, dict), "Нужен словарь вопросов")
            selected = {**additional, **custom}
            result = evaluate(b, selected, a.minutes)
            if a.gedcom:
                result.update(comparisons=len(additional), gedcom_notes=issues)
            if a.template:
                with a.template.open("x", encoding="utf8") as out:
                    json.dump(
                        {**template(b), **selected}, out, ensure_ascii=False, indent=2
                    )
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
