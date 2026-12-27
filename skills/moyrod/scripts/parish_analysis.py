"""Сопоставление выписок без изменения людей и семейных связей."""

from collections import defaultdict
from itertools import combinations, pairwise

from dating import period
from geography import active, communities, neighbors, year
from names import fold
from parish_data import (
    ALTERNATIVES,
    check_ranges,
    chronology_issues,
    identity,
    stamp,
    window,
)
from settlement import keyed


def find_parishes(book, data, site, when, faith=""):
    study = book.study
    year(when)

    def local(k):
        rows = communities(study.raw, study.places[k], when, faith)
        rows.extend(
            c
            for c in data.get("communities", [])
            if k in c["places"]
            and active(c, when)
            and (not faith or fold(faith) == fold(c["faith"]))
        )
        # При подключении нового реестра карточка могла уже присутствовать
        # в атласе. Объединяем только согласующиеся описания одного периода.
        merged = []
        for row in rows:
            match = next(
                (
                    m
                    for m in merged
                    if all(
                        m.get(k) == row.get(k)
                        for k in (
                            "name",
                            "faith",
                            "from",
                            "to",
                            "places",
                            "refs",
                            "temple",
                            "diocese",
                        )
                    )
                    and all(m[k] == row[k] for k in m.keys() & row.keys())
                ),
                None,
            )
            if match is None:
                merged.append(dict(row))
            else:
                match.update(row)
        return merged

    own = local(site)
    known = {(fold(r["name"]), fold(r["faith"])) for r in own}
    result = []
    nearby = {r["place"]: r for r in neighbors(study, site, when, faith)}
    for k in study.places:
        if k == site:
            continue
        base = nearby.get(
            k, {"place": k, "name": study.places[k]["name"], "why": [], "km": None}
        )
        for r in local(k):
            if (fold(r["name"]), fold(r["faith"])) in known:
                continue
            why = base["why"][:]
            if any(c.get("diocese") and c["diocese"] == r.get("diocese") for c in own):
                why.append("Одна епархия")
            if not why and base["km"] is None:
                continue
            result.append(
                {
                    **base,
                    "why": why or ["Только расстояние"],
                    "parish": r["name"],
                    "faith": r["faith"],
                    "refs": r["refs"],
                    "evidence": len(why),
                }
            )
    result.sort(key=lambda r: (-r["evidence"], r["km"] is None, r["km"]))
    return {
        "local": own,
        "alternatives": result,
        "check": "Уточнить по справочнику за нужный год. Близость не доказывает регистрацию",
    }


def diff(a, b):
    # Сравниваем и порядок участников. Сдвиг строки может дать сразу
    # несколько отличий. Не заменяем ни одно чтение автоматически.
    def flatten(e):
        result = {k: e[k] for k in ("text", "calendar", "number", "series") if k in e}
        for group in ("dates", "fields"):
            result.update({group + "/" + k: v for k, v in e.get(group, {}).items()})
        for n, m in enumerate(e["members"], 1):
            result.update(
                {f"{n}/{k}": v for k, v in m.items() if k not in ("person", "actor")}
            )
        return result

    x, y = flatten(a), flatten(b)
    return [
        {"field": k, "left": x.get(k), "right": y.get(k)}
        for k in sorted(x.keys() | y.keys())
        if x.get(k) != y.get(k)
    ]


def household(a, b):
    def members(e):
        persons = defaultdict(list)
        for m in e["members"]:
            persons[identity(m)].append(m)
        return persons

    x, y = members(a), members(b)
    result = []
    for k in sorted((x.keys() | y.keys()) - {None}):
        before, after = x.get(k, []), y.get(k, [])
        change = (
            "нет во втором"
            if not after
            else "нет в первом"
            if not before
            else "повтор кода"
            if max(len(before), len(after)) > 1
            else "обе росписи"
        )
        fields = {}
        if change == "обе росписи":
            fields = {
                f: [before[0].get(f), after[0].get(f)]
                for f in sorted(before[0].keys() | after[0].keys())
                if before[0].get(f) != after[0].get(f)
            }
        result.append(
            {
                "identity": k,
                "state": change,
                "names": list(dict.fromkeys(m["name"] for m in before + after)),
                "changes": fields,
            }
        )
    return {
        "a": a["id"],
        "b": b["id"],
        "people": result,
        "unlinked": [m["name"] for m in x.get(None, []) + y.get(None, [])],
        "houses": [e.get("fields", {}).get("house") for e in (a, b)],
    }


def network(entries):
    ties = defaultdict(dict)
    clients = defaultdict(set)
    residents = defaultdict(set)
    labels = defaultdict(dict)
    for e in entries:
        group = e.get("family")
        if not group or not e["reviewed"]:
            continue
        for m in e["members"]:
            key = identity(m)
            if key is None:
                continue
            labels[key][m["name"]] = None
            if m["role"] in (
                "father",
                "mother",
                "child",
                "bride",
                "groom",
                "head",
                "wife",
                "son",
                "daughter",
            ):
                residents[key].add(group)
            if m["role"] not in ("godparent", "witness"):
                continue
            ties[group, key, m["role"], m.get("side", "")].setdefault(
                e["unit"], e["id"]
            )
            clients[key].add(group)
    output = []
    for (group, key, role, side), events in ties.items():
        # Число событий делим на число обслуженных семей. Это порядок
        # ручной проверки, а не вероятность кровного родства.
        breadth = len(clients[key])
        reciprocal = sorted(
            {
                other
                for other, helper, _, _ in ties
                if other != group
                and other in residents[key]
                and group in residents[helper]
            }
        )
        output.append(
            {
                "family": group,
                "identity": key,
                "name": " / ".join(labels[key])
                + (" (?)" if len(labels[key]) > 1 else ""),
                "role": role,
                "side": side,
                "entries": list(events.values()),
                "count": len(events),
                "families": breadth,
                "priority": round(len(events) / breadth, 3),
                "reciprocal": reciprocal,
            }
        )
    return sorted(output, key=lambda r: (-r["priority"], r["name"]))


def analyze(data, book):
    volumes = keyed(data.get("volumes", []))
    entries = keyed(data.get("entries", []))
    copies = defaultdict(list)
    contents = defaultdict(list)
    series = defaultdict(list)
    bykey = defaultdict(list)
    mentions = []
    issues = chronology_issues(data, book)
    for e in entries.values():
        k = e["volume"]
        v = volumes[k]
        copies[e["unit"]].append(e)
        contents[k].append(e)
        if v["section"] == "confession" and e.get("family") and e["reviewed"]:
            series[e["family"]].append(e)
        if "number" in e:
            bykey[
                v["community"],
                v["year"],
                v["section"],
                e.get("series", "numbers"),
                e["number"],
            ].append(e)
        for i, m in enumerate(e["members"], 1):
            mentions.append(
                {
                    **m,
                    "entry": e["id"],
                    "row": i,
                    "volume": k,
                    "year": v["year"],
                    "locator": e["locator"],
                    "refs": e["refs"],
                    "reviewed": e["reviewed"],
                }
            )
        for first, second in [("birth", "baptism"), ("death", "burial")]:
            if {first, second} <= e["dates"].keys() and period(
                stamp(e, first)
            ).first > period(stamp(e, second)).last:
                issues.append(
                    {
                        "entry": e["id"],
                        "issue": "Обратный порядок дат. Проверить графы и календарь",
                    }
                )
    checks = [r for k, v in volumes.items() for r in check_ranges(v, contents[k])]
    differences = []
    for group in copies.values():
        for a, b in combinations(group, 2):
            differences.append({"a": a["id"], "b": b["id"], "differences": diff(a, b)})
    potential = [
        {
            "a": a["id"],
            "b": b["id"],
            "check": "Одинаковый номер в разных экземплярах. Сверить участников и даты",
        }
        for group in bykey.values()
        for a, b in combinations(group, 2)
        if a["volume"] != b["volume"] and a["unit"] != b["unit"]
    ]
    reports = []
    for family, values in series.items():
        # Не выбираем один из расходящихся экземпляров за исследователя.
        byyear = defaultdict(list)
        for e in values:
            byyear[volumes[e["volume"]]["year"]].append(e)
        for left, right in pairwise(sorted(byyear)):
            for a in byyear[left]:
                for b in byyear[right]:
                    reports.append(
                        {"family": family, "years": [left, right], **household(a, b)}
                    )
    questions = []
    for r in data.get("claims", []):
        questions.append(
            {
                "claim": r["id"],
                "field": r["field"],
                "status": r["status"],
                "value": r["value"],
                "support": r["support"],
                "against": r.get("against", []),
                "next": r["next"],
                "alternatives": ALTERNATIVES[r["field"]],
                **window(r, entries),
            }
        )
    return {
        "mentions": mentions,
        "coverage": checks,
        "copies": differences,
        "possible_copies": potential,
        "changes": reports,
        "links": network(entries.values()),
        "results": questions,
        "issues": issues,
    }


def candidates(data, book, person):
    from chronology import parse_estimate
    from dating import birth_window
    from menology import variants

    target = book.people[person]
    parts = target["name"].split()
    if len(parts) < 2:
        return []
    names = {fold(parts[1]), *(fold(x) for group in variants(parts[1]) for x in group)}
    birth = parse_estimate(target.get("born", ""))
    result = []
    volumes = keyed(data.get("volumes", []))
    known = {
        volumes[e["volume"]]["community"]
        for e in data.get("entries", [])
        if any(m.get("person") == person for m in e["members"])
    }
    for e in data.get("entries", []):
        v = volumes[e["volume"]]
        for m in e["members"]:
            if m["role"] not in (
                "bride",
                "daughter",
                "child",
                "mother",
                "wife",
                "godparent",
                "relative",
            ):
                continue
            raw = m["name"].split()
            if len(raw) < 2 or not names.intersection(map(fold, raw)):
                continue
            pro = ["Похожая форма имени"]
            con = []
            if m.get("person") and m["person"] != person:
                con.append("Другой код человека")
            if v["community"] in known:
                pro.append("Совпадает община")
            if len(raw) > 2 and len(parts) > 2:
                if fold(parts[2]) in set(map(fold, raw)):
                    pro.append("Совпадает отчество")
                else:
                    con.append("Проверить отчество и порядок слов")
            if birth.first and birth.last and "age" in m and len(e["dates"]) == 1:
                ages = birth_window(stamp(e, next(iter(e["dates"]))), m["age"])
                if ages.first <= birth.last and birth.first <= ages.last:
                    pro.append("Согласуется возраст")
                else:
                    con.append("Расхождение возраста")
            result.append(
                {
                    "entry": e["id"],
                    "name": m["name"],
                    "role": m["role"],
                    "for": pro,
                    "against": con,
                    "next": "Уточнить фамилию при рождении и родителей по обыску и метрике. Совпадение не устанавливает личность",
                }
            )
    return sorted(result, key=lambda r: (len(r["against"]), -len(r["for"])))
