"""От вопроса о человеке к следующему действию без автоматической отправки."""

import argparse
import json
from pathlib import Path

from evidence import require
from geography import candidates, communities, history, names, neighbors, year
from holdings import (
    ACCESS,
    PRIORITY,
    archives,
    available,
    guide,
    queries,
    relevant,
    signature,
)
from names import fold


def review_requests(rows, t, found):
    # Реестр остаётся в личном проекте. Не выводим в общую книгу номера писем,
    # контакты, квитанции или тексты из почты.
    requests = set(t.get("requests", []))
    refs = set(t.get("request_sources", []))
    for h in found:
        refs.update(h.get("request_sources", []))
    for row in rows:
        source = (row.get("source_id") or "").strip()
        who = (row.get("person_ids") or "").replace(",", " ").replace(";", " ").split()
        if source and source in refs and (not who or t["person"] in who):
            requests.add(row.get("request_id"))
    matches = {r["request_id"]: r for r in rows if r.get("request_id") in requests}
    if not matches:
        return "Сверить связанное обращение в личном реестре." if requests else ""
    if any(fold(r["status"]) != "закрыто" for r in matches.values()):
        return "Сверить ход прежнего обращения. Не повторять отправку."
    return (
        "Изучить ответ на прежнее обращение и уточнить пробел. Повторно не отправлять."
    )


def investigate(study, t):
    site, when, kind = t["place"], year(t["year"]), t["kind"]
    item = study.places[site]
    faith = t.get("faith", "")
    groups = communities(study.raw, item, when, faith)
    repos = archives(study, site, when, kind, faith)
    found = relevant(study, site, when, kind, faith)
    state, check = study.matrix.get(site, {}).get((when, kind), ("unknown", {}))
    # Открытые копии другого вероисповедания нельзя засчитывать в этот поиск.
    if state in ("listed", "available"):
        if not found:
            state = "unknown"
        elif not any(map(available, found)):
            state = "listed"
    if faith and check.get("faith") and fold(check["faith"]) != fold(faith):
        state = "unknown"
    records = history(item, when)
    links = neighbors(study, site, when, faith)
    references = list(
        dict.fromkeys(
            t.get("refs", [])
            + item["refs"]
            + check.get("refs", [])
            + [
                v
                for entry in [*groups, *repos, *records, *found]
                for v in entry["refs"]
            ]
        )
    )
    old = review_requests(study.book.registry, t, found)
    helpful = guide(when, kind, t.get("estate", ""))
    actions = []
    rank = 2
    if t.get("status") in {"paused", "done"}:
        actions.append(
            "Поиск отложен пользователем."
            if t["status"] == "paused"
            else "Вопрос уже закрыт."
        )
        rank = 0
    elif state == "disputed":
        actions.append(
            "Сверить сообщение об утрате с описью и возможным вторым экземпляром."
        )
    elif state == "read":
        actions.append("Использовать результат завершённой проверки.")
    elif state == "partial":
        actions.append("Дочитать оставшиеся графы и листы. " + check["scope"])
        rank = 4
    elif state == "available":
        actions.append(
            "Изучить доступные снимки · "
            + ", ".join(signature(h) for h in found if available(h))
        )
        rank = 4
    else:
        if not records:
            actions.append(
                "Уточнить название и административную принадлежность на этот год."
            )
        elif len(records) > 1:
            actions.append("Сверить перекрывающиеся описания территории.")
        if (
            t.get("religious")
            or faith
            or when < 1918
            and kind in {"Рождения", "Браки", "Смерти"}
        ) and (len(groups) != 1 or groups[0].get("category") in {"lead", "conflict"}):
            actions.append(
                "Проверить конфессию и состав общины по документам нужного года."
            )
        if state == "lost":
            actions.append("Проверить другой экземпляр и заменяющие источники.")
        elif found:
            actions.append(
                "Проверить бесплатные копии и старые шифры · "
                + ", ".join(signature(h) for h in found)
            )
        elif repos:
            actions.append("Проверить описи · " + repos[0]["name"] + ".")
        else:
            actions.append(
                "Установить создателя документа и место хранения по путеводителям."
            )
        if t.get("free_checked") is True and state != "lost":
            actions = actions[:-1]
            if not old:
                actions.append(
                    "Предложить проект обращения · "
                    + (
                        study.repositories[found[0]["repository"]]["name"]
                        if found
                        else repos[0]["name"]
                    )
                    + ". Сначала сверить реестр."
                    if repos
                    else "Уточнить хранителя по смежным фондам."
                )
            rank = 1
    if old:
        actions.append(old)
        if len(actions) == 1:
            rank = 0
    if state in {"lost", "read", "blocked"} and t.get("status", "active") == "active":
        actions.append("Проверить · " + helpful["alternatives"][0][0] + ".")
    return {
        "state": state,
        "place": item,
        "territory": records,
        "communities": groups,
        "neighbors": links,
        "archives": [
            {
                "priority": PRIORITY[a["priority"]],
                "access": ACCESS[a["access"]],
                **{
                    k: a[k]
                    for k in ("name", "why", "expected", "fonds", "next", "refs")
                    if k in a
                },
            }
            for a in repos
        ],
        "cases": found,
        "steps": actions,
        "weight": rank,
        "refs": references,
        **helpful,
        "queries": queries(
            item, when, kind, names(item, when), groups, found, study.repositories
        ),
    }


def schedule(study, add):
    seen = set()
    # Явное решение (пауза, завершение) имеет приоритет над подсказкой из события.
    goals = list(study.raw.get("targets", []))
    for e in study.raw.get("events", []):
        if "search" in e:
            require("place" in e, "Для нового направления нужно место")
            goals.append(
                {
                    **e["search"],
                    "person": e["person"],
                    "place": e["place"],
                    "refs": e["refs"],
                }
            )
    for goal in goals:
        key = tuple(
            goal.get(k, "") for k in ("person", "place", "year", "kind", "faith")
        )
        if key in seen or goal.get("status", "active") != "active":
            seen.add(key)
            continue
        seen.add(key)
        result = investigate(study, goal)
        if result["state"] == "read" and not goal.get("unresolved"):
            continue
        site = study.places[goal["place"]]
        question = f"{site['name']} · {goal['year']} · {goal['kind']}"
        add(
            goal["person"],
            question,
            " ".join(result["steps"]),
            result["refs"],
            importance=result["weight"],
        )


def main():
    from book import read_project

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--draft", action="store_true")
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--place")
    p.add_argument("--person")
    p.add_argument("--kind", default="Рождения")
    p.add_argument("--faith", default="")
    p.add_argument("--estate", default="")
    p.add_argument("--clue", action="append", default=[])
    p.add_argument("--exclude", action="append", default=[])
    args = p.parse_args()
    book, _ = read_project(args.folder.expanduser().resolve(), args.draft)
    study = book.study
    year(args.year)
    if not args.place:
        result = candidates(study.places, args.year, args.clue, args.exclude)
    else:
        require(
            args.place in study.places
            and (not args.person or args.person in study.people),
            "Проверьте коды места и человека",
        )
        target = {
            "year": args.year,
            "place": args.place,
            "person": args.person or book.root,
            "kind": args.kind,
            "faith": args.faith,
            "estate": args.estate,
        }
        for t in study.raw.get("targets", []):
            if all(target[k] == t[k] for k in ("year", "place", "person", "kind")) and (
                not args.faith or t.get("faith") == args.faith
            ):
                target.update(t)
                break
        result = investigate(study, target)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
