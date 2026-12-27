"""Подворные списки и приходские записи. Наблюдения не изменяют семейное дерево."""

import json
import re
from collections import defaultdict
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

from dating import birth_window, period
from evidence import require, valid_id
from names import fold

FILE = "population.json"
ASSETS = Path(__file__).resolve().parents[1] / "assets"
GUIDE = json.loads((ASSETS / "revisions.json").read_text(encoding="utf8"))
LISTS = {
    "revision": "Ревизия",
    "confession": "Исповедная роспись",
    "census": "Перепись",
}
EVENTS = {
    "birth": "Рождение",
    "baptism": "Крещение",
    "marriage": "Венчание",
    "death": "Смерть",
    "burial": "Погребение",
    "other": "Иной документ",
}
KINDS = LISTS | EVENTS
STATES = {
    "unknown": "Не выяснено",
    "found": "Найдено",
    "partial": "Прочитано частично",
    "done": "Изучено",
    "lost": "Утрата подтверждена",
    "missing": "В списке пропуск",
    "fragment": "Сохранилось частично",
    "na": "Не предусмотрено",
}
ACCESS = {
    "free": "Свободно",
    "login": "Регистрация",
    "paid": "Платно",
    "room": "Читальный зал",
    "request": "По запросу",
    "unknown": "Не выяснено",
}
ROLES = {
    "head": "Глава двора",
    "wife": "Жена",
    "son": "Сын",
    "daughter": "Дочь",
    "child": "Ребёнок",
    "father": "Отец",
    "mother": "Мать",
    "bride": "Невеста",
    "groom": "Жених",
    "godparent": "Восприемник",
    "witness": "Поручитель",
    "dead": "Умерший",
    "other": "Иная роль",
}
MAX_GAP = 5


def keyed(items):
    out = {}
    for item in items:
        require(
            valid_id(item["id"]) and item["id"] not in out, "Повтор или неверный код"
        )
        out[item["id"]] = item
    return out


def validate(data, people, clean):
    require(
        data.get("format") == 1
        and set(data) <= {"format", "sources", "records", "coverage", "gaps"},
        "Проверьте разделы population.json",
    )
    sources = keyed(data["sources"])
    for row in sources.values():
        require(valid_id(row["origin"]), "Укажите происхождение")
        clean(row["title"])
        clean(row["locator"])
    records = keyed(data["records"])
    aliases = {}
    for table in ("records", "coverage", "gaps"):
        for r in keyed(data.get(table, [])).values():
            require(
                isinstance(r.get("include", False), bool),
                "Разрешение на показ задаётся логическим значением",
            )
            clean(r["place"])
            require(r["ref"] in sources, "Источник не найден")
            if table == "gaps":
                gap_options(r)
                continue
            require(
                r["kind"] in KINDS
                and type(r["year"]) is int
                and 1000 <= r["year"] <= 2200,
                "Проверьте вид и год документа",
            )
            if table == "coverage":
                require(
                    r["state"] in STATES and r["access"] in ACCESS,
                    "Проверьте изученность и доступ",
                )
                if r["state"] in ("lost", "done", "partial", "fragment"):
                    clean(r["scope"])
                continue
            require(r["members"], "Нет участников")
            require(
                r["year"] == int(r.get("date", str(r["year"]))[:4]),
                "Укажите дату ГГГГ-ММ-ДД в пределах указанного года",
            )
            period(when(r))
            if r["kind"] in LISTS:
                clean(r["house"])
            if r["kind"] == "revision":
                require(
                    type(r["revision"]) is int and 1 <= r["revision"] <= 10,
                    "Проверьте номер ревизии",
                )
            require(
                isinstance(r.get("previous", []), list)
                and isinstance(r.get("neighbors", []), list),
                "Ожидаются списки прежних дворов и соседей",
            )
            for old in r.get("previous", []):
                require(
                    old in records
                    and records[old]["kind"] in LISTS
                    and r["kind"] in LISTS
                    and records[old]["year"] < r["year"],
                    "Ссылка на прежний двор недействительна",
                )
            for m in r["members"]:
                clean(m["name"])
                require(
                    type(m.get("female", False)) is bool,
                    "Проверьте помету женской линии",
                )
                if "side" in m:
                    require(
                        m["side"] in {"bride", "groom"}
                        and m["role"] == "witness"
                        and r["kind"] == "marriage",
                        "Неясная сторона поручителя",
                    )
                if "prior_age" in m:
                    require(
                        r["kind"] == "revision"
                        and type(m["prior_year"]) is int
                        and 1000 <= m["prior_year"] < r["year"],
                        "Проверьте дату прежнего учёта",
                    )
                    birth_window(
                        {"date": str(m["prior_year"]), "calendar": when(r)["calendar"]},
                        m["prior_age"],
                    )
                require(
                    m["role"] in ROLES,
                    "Отнесите особую роль к other и сохраните буквальную запись",
                )
                if "key" in m:
                    require(valid_id(m["key"]), "Проверьте локальный код жителя")
                    clean(m["basis"])
                if "person" in m:
                    pid = m["person"]
                    require(
                        pid in people
                        and "key" in m
                        and aliases.setdefault(m["key"], pid) == pid,
                        "Неверная связь с книгой",
                    )
                if "age" in m:
                    birth_window(when(r), m["age"])

    # Включённый фрагмент читают отдельно. В его тексте не должно быть контактов.
    def scan(value):
        if isinstance(value, str):
            clean(value)
        elif isinstance(value, list):
            for v in value:
                scan(v)
        elif isinstance(value, dict):
            for v in value.values():
                scan(v)

    scan(data)


def when(r):
    return {
        "date": r.get("date", str(r["year"])),
        "calendar": r.get("calendar", "gregorian"),
    }


def visible(data):
    # Пересчитываем выводы с нуля, иначе даже счётчики могли бы выдать закрытые записи.
    out = {
        k: [r for r in data.get(k, []) if r.get("include") is True]
        for k in ("records", "coverage", "gaps")
    }
    refs = {r["ref"] for rows in out.values() for r in rows}
    out["sources"] = [s for s in data["sources"] if s["id"] in refs]
    out["format"] = 1
    return out


def departure(raw):
    value = fold(raw)
    if "?" in raw or re.search(r"\bне\b", value):
        return []
    return [
        item
        for item in GUIDE["notes"]
        if any(
            re.search(r"(?<!\w)" + re.escape(word) + r"(?:а|ы|ъ)?(?!\w)", value)
            for word in item["words"]
        )
    ]


def gap_options(g):
    # Между двумя датами рождения n переходов дают n−1 пропущенных людей.
    # Это проверка исходного допущения, не биологическая норма.
    start, stop = g["years"]
    lo, hi = g["limits"]
    require(
        all(type(x) is int for x in (start, stop, lo, hi))
        and 1000 <= start < stop <= 2200
        and 1 <= lo <= hi <= 120,
        "Проверьте годы и допущения о возрасте родителей",
    )
    variants = []
    for n in range(1, (stop - start) // lo + 1):
        if n * hi < stop - start:
            continue
        spans = [
            [
                max(start + i * lo, stop - (n - i) * hi),
                min(start + i * hi, stop - (n - i) * lo),
            ]
            for i in range(1, n)
        ]
        variants.append({"missing": n - 1, "windows": spans})
    periods = [
        r["number"]
        for r in GUIDE["revisions"]
        if start <= r["period"][1] and stop >= r["period"][0]
    ]
    return {
        "id": g["id"],
        "variants": variants,
        "revisions": periods,
        "hint": g.get("hint", "Выписать отчество младшего из записи о браке"),
        "next": g.get(
            "next",
            f"Начать с метрики младшего за {stop} год, проверить родителей и соседние приходы",
        ),
    }


def consensus(rows):
    # Отдельные точки изменения покрытия. Дубликаты одного origin дают один голос.
    marks = defaultdict(list)
    for i, row in enumerate(rows):
        marks[date.fromisoformat(row["from"])].append((i, True))
        marks[date.fromisoformat(row["to"]) + timedelta(days=1)].append((i, False))
    active = set()
    parts = []
    for left, right in pairwise(sorted(marks)):
        for i, enter in marks[left]:
            if enter:
                active.add(i)
            else:
                active.discard(i)
        if not active:
            continue
        parts.append(
            {
                "from": str(left),
                "to": str(right - timedelta(days=1)),
                "support": len({rows[i]["origin"] for i in active}),
                "records": sorted({rows[i]["record"] for i in active}),
            }
        )
    best = max(r["support"] for r in parts)
    windows = [r for r in parts if r["support"] == best]
    others = sorted(
        {r["record"] for r in rows} - {key for p in windows for key in p["records"]}
    )
    return {
        "observations": rows,
        "windows": windows,
        "outside": others,
        "conflict": max(r["from"] for r in rows) > min(r["to"] for r in rows),
    }


def fieldset(r, k):
    return {m[k] if k == "key" else fold(m[k]) for m in r["members"] if m.get(k)}


def match(a, b):
    plus = []
    minus = []
    if a["id"] in b.get("previous", []):
        plus.append("Ссылка на прежний двор")
    common = fieldset(a, "key") & fieldset(b, "key")
    if common:
        plus.append("Общие коды · " + ", ".join(sorted(common)))
    same = fieldset(a, "name") & fieldset(b, "name")
    if same:
        plus.append("Одинаковые записи имён · " + ", ".join(sorted(same)))
    overlap = 0
    for x in a["members"]:
        for y in b["members"]:
            if not (
                fold(x["name"]) == fold(y["name"])
                or x.get("key")
                and x["key"] == y.get("key")
            ):
                continue
            if "age" in x and "age" in y:
                u, v = birth_window(when(a), x["age"]), birth_window(when(b), y["age"])
                if max(u.first, v.first) <= min(u.last, v.last):
                    overlap += 1
                else:
                    minus.append("Проверить возраст · " + x["name"])
            for k, label in (
                ("patronym", "Отчество"),
                ("estate", "Сословие"),
                ("surname", "Фамилия"),
            ):
                if x.get(k) and y.get(k) and fold(x[k]) != fold(y[k]):
                    minus.append(label + " различается · " + x["name"])
    if overlap:
        plus.append("Совместимый возраст")
    if a["house"] == b["house"]:
        plus.append("Номер совпадает")
    if a["place"] != b["place"]:
        minus.append("Разные места")
    for k, title in (("surname", "Фамилия"), ("patronym", "Отчество")):
        if fieldset(a, k) & fieldset(b, k):
            plus.append(title + " в обоих списках")
    if set(a.get("neighbors", [])) & set(b.get("neighbors", [])):
        plus.append("Общие соседи")
    return {
        "a": a["id"],
        "b": b["id"],
        "for": plus,
        "against": sorted(set(minus)),
        "order": 10 * (a["id"] in b.get("previous", []))
        + 4 * len(common)
        + len(same)
        + len(plus)
        - len(set(minus)),
        "check": "Проверить строку прежнего учёта, соседей и перевод по обоим спискам",
    }


def houses(rows):
    batches = defaultdict(lambda: defaultdict(list))
    pairs = set()
    index = keyed(rows)
    for r in rows:
        batches[r["kind"], r.get("series", r["place"])][r["year"]].append(r)
        pairs.update((old, r["id"]) for old in r.get("previous", []) if old in index)
    # Сравнение соседних срезов по индексу вместо полного перебора всех веков.
    for dates in batches.values():
        for first, last in pairwise(sorted(dates)):
            pool = defaultdict(set)

            def tokens(r):
                for k in ("key", "name", "surname", "given"):
                    for value in fieldset(r, k):
                        yield k, value
                for nb in r.get("neighbors", []):
                    yield "neighbor", fold(nb)

            for r in dates[first]:
                for token in tokens(r):
                    pool[token].add(r["id"])
            for r in dates[last]:
                for token in tokens(r):
                    for old in pool[token]:
                        a = index[old]
                        if token[0] in ("surname", "given", "neighbor") and not (
                            a["house"] == r["house"]
                            or fieldset(a, "patronym") & fieldset(r, "patronym")
                            or (
                                token[0] != "neighbor"
                                and set(a.get("neighbors", []))
                                & set(r.get("neighbors", []))
                            )
                            or (
                                token[0] == "neighbor"
                                and fieldset(a, "surname") & fieldset(r, "surname")
                            )
                        ):
                            continue
                        pairs.add((old, r["id"]))
    ranked = [match(index[a], index[b]) for a, b in sorted(pairs)]
    changes = []
    for left, right, label in (
        ("a", "b", "Возможный раздел"),
        ("b", "a", "Возможное объединение"),
    ):
        groups = defaultdict(list)
        for row in ranked:
            a, b = index[row["a"]], index[row["b"]]
            common = fieldset(a, "key") & fieldset(b, "key")
            if common or a["id"] in b.get("previous", []):
                groups[row[left], index[row[right]]["year"]].append(
                    (row[right], common, a["id"] in b.get("previous", []))
                )
        for (key, _), group in groups.items():
            if len(group) > 1 and (
                all(x[2] for x in group) or len(set.union(*(x[1] for x in group))) > 1
            ):
                changes.append(
                    {
                        "kind": label,
                        "record": key,
                        "others": [x[0] for x in group],
                        "check": "Сверить номера прежних дворов и документы о разделе",
                    }
                )
    return sorted(ranked, key=lambda x: -x["order"]), changes


def annual(rows):
    by_series = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["kind"] == "confession":
            by_series[r.get("series", r["place"])][r["year"]].append(r)
    result = []
    for dates in by_series.values():
        for y, z in pairwise(sorted(dates)):

            def occupants(year, dates=dates):
                out = defaultdict(list)
                for r in dates[year]:
                    for m in r["members"]:
                        if m.get("key"):
                            out[m["key"]].append((r, m))
                return out

            old, new = occupants(y), occupants(z)
            for key in sorted(old.keys() | new.keys()):
                notes = []
                if key not in old:
                    notes.append("Вновь в просмотренной части списка")
                elif key not in new:
                    notes.append("Нет в просмотренной части списка, проверить пропуски")
                elif len(old[key]) + len(new[key]) != 2:
                    notes.append("Повтор кода в одном срезе, сверить личности")
                else:
                    a, x = old[key][0]
                    b, u = new[key][0]
                    for k, label in (
                        ("role", "Роль"),
                        ("status", "Семейное положение"),
                        ("patronym", "Отчество"),
                        ("spouse", "Супруг или супруга"),
                    ):
                        if x.get(k) and u.get(k) and x[k] != u[k]:
                            notes.append(label + " изменилось · " + x[k] + " → " + u[k])
                    if a["house"] != b["house"]:
                        notes.append("Другой номер двора, проверить перенумерацию")
                    if a["place"] != b["place"]:
                        notes.append("Другое место записи")
                    if x.get("age") and u.get("age"):
                        if x["age"] == u["age"]:
                            notes.append("Возраст повторён, возможна копия")
                        v, w = (
                            birth_window(when(a), x["age"]),
                            birth_window(when(b), u["age"]),
                        )
                        if max(v.first, w.first) > min(v.last, w.last):
                            notes.append("Несогласованный возраст")
                    if [(m["name"], m.get("age")) for m in a["members"]] == [
                        (m["name"], m.get("age")) for m in b["members"]
                    ]:
                        notes.append("Проверить копирование состава и возрастов")
                if notes:
                    result.append(
                        {
                            "key": key,
                            "years": [y, z],
                            "records": [r["id"] for r, _ in old[key] + new[key]],
                            "notes": notes,
                            "check": "Проверить состав семьи, венчания и погребения",
                        }
                    )
    return result


def pair_leads(rows):
    """Предлагаем сравнить пару по обоим именам, не присваивая коды её детям."""
    groups = defaultdict(list)
    for row in rows:
        if row["kind"] not in ("birth", "baptism", "marriage"):
            continue
        roles = (
            ("groom", "bride") if row["kind"] == "marriage" else ("father", "mother")
        )
        members = [[m for m in row["members"] if m["role"] == role] for role in roles]
        if not all(len(group) == 1 for group in members):
            continue
        parents = [group[0] for group in members]
        names = tuple(fold(m["name"]) for m in parents)
        if all(names):
            groups[row["place"], names].append((row["id"], parents))
    return [
        {
            "place": place,
            "names": [m["name"] for m in items[0][1]],
            "records": [code for code, _ in items],
            "check": "Проверить отчества, фамилии, возраст и поручителей",
        }
        for (place, _), items in groups.items()
        if len(items) > 1
        and any(not m.get("key") for _, couple in items for m in couple)
    ]


def parish(rows):
    families = defaultdict(list)
    mates = defaultdict(set)
    network = defaultdict(list)
    deaths = defaultdict(list)
    female = []
    for r in rows:
        byrole = defaultdict(list)
        for m in r["members"]:
            byrole[m["role"]].append(m)
            if m["role"] in ("wife", "bride", "mother", "daughter") or m.get("female"):
                female.append(
                    {
                        "record": r["id"],
                        "name": m["name"],
                        "key": m.get("key"),
                        "maiden": m.get("maiden"),
                        "from": m.get("from"),
                        "check": "Сверить брак, обыск и двор родителей, проверить поручителей невесты",
                    }
                )
            if m.get("key") and m["role"] == "dead":
                deaths[m["key"]].append(r["id"])

        def single(role, byrole=byrole):
            matches = byrole[role]
            return matches[0].get("key") if len(matches) == 1 else None

        if r["kind"] in ("birth", "baptism", "marriage"):
            couple = (
                (single("groom"), single("bride"))
                if r["kind"] == "marriage"
                else (single("father"), single("mother"))
            )
            if all(couple) and couple[0] != couple[1]:
                families[couple].append(r)
                for x, y in (couple, couple[::-1]):
                    mates[x].add(y)
            for m in byrole["godparent"] + byrole["witness"]:
                participants = (single(m["side"]),) if m.get("side") else couple
                for pid in filter(None, participants):
                    if m.get("key") and pid != m["key"]:
                        network[pid, m["key"], m["role"]].append(r["id"])
    couples = []
    for pair, items in families.items():
        weddings = [r for r in items if r["kind"] == "marriage"]
        births = [r for r in items if r["kind"] != "marriage"]
        children = []
        repeated = defaultdict(set)
        for r in births:
            for m in r["members"]:
                if m["role"] != "child":
                    continue
                repeated[fold(m.get("given", m["name"]))].add(m.get("key", r["id"]))
                children.append(
                    {
                        "name": m["name"],
                        "record": r["id"],
                        "deaths": deaths.get(m.get("key"), []),
                    }
                )
        couples.append(
            {
                "parents": list(pair),
                "events": [r["id"] for r in items],
                "children": children,
                "marriages": [r["id"] for r in weddings],
                "search_until": births[0]["year"] if births and not weddings else None,
                "repeated": [k for k, ids in repeated.items() if len(ids) > 1],
                "gaps": [
                    [a["year"] + 1, b["year"] - 1]
                    for a, b in pairwise(births)
                    if b["year"] - a["year"] >= MAX_GAP
                ],
                "places": list(dict.fromkeys(r["place"] for r in items)),
                "other_pairs": sorted((mates[pair[0]] | mates[pair[1]]) - set(pair)),
                "check": "Сверить личности, венчания, смерти детей и возможные повторные браки",
            }
        )
    return (
        couples,
        [
            {
                "parent": a,
                "other": b,
                "role": role,
                "records": list(dict.fromkeys(ids)),
                "reciprocal": (b, a, role) in network,
            }
            for (a, b, role), ids in network.items()
        ],
        female,
    )


def surname_index(rows):
    variants = defaultdict(list)
    same = defaultdict(set)
    for r in rows:
        for m in r["members"]:
            if not m.get("surname"):
                continue
            name = m["surname"]
            variants[name].append(
                {
                    "record": r["id"],
                    "name": m["name"],
                    "key": m.get("key"),
                    "reading": m.get("reading", "Как в источнике"),
                }
            )
            same[r["place"], r["year"], r.get("house", r["id"])].add(name)
    dates = defaultdict(lambda: defaultdict(set))
    for (place, year, house), group in same.items():
        for name in group:
            dates[place, year][name].add(house)
    return [
        {
            "literal": name,
            "search": fold(name),
            "rows": ids,
            "coexists": [
                {
                    "place": place,
                    "year": year,
                    "other": other,
                    "here": sorted(names[name]),
                    "there": sorted(houses),
                }
                for (place, year), names in dates.items()
                if name in names
                for other, houses in names.items()
                if other != name and similar_name(name, other)
            ],
        }
        for name, ids in variants.items()
    ]


def similar_name(a, b):
    # Разрешаем не более двух правок для предложения сверки, без слияния.
    a, b = fold(a), fold(b)
    if abs(len(a) - len(b)) > 2:
        return False
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        curr = [i]
        for j, y in enumerate(b, 1):
            curr.append(min(prev[j] + 1, curr[-1] + 1, prev[j - 1] + (x != y)))
        if min(curr) > 2:
            return False
        prev = curr
    return prev[-1] <= 2


def analyze(data):
    rows = sorted(data["records"], key=lambda r: period(when(r)).first)
    lists = [r for r in rows if r["kind"] in LISTS]
    pairs, changes = houses(lists)
    ages = defaultdict(list)
    movements = []
    sources = keyed(data["sources"])
    for r in rows:
        for m in r["members"]:
            if m.get("note") or m.get("from") or m.get("to"):
                movements.append(
                    {
                        "record": r["id"],
                        "name": m["name"],
                        "text": m.get("note", ""),
                        "from": m.get("from"),
                        "to": m.get("to"),
                        "meaning": departure(m.get("note", "")),
                    }
                )
            if "key" not in m:
                continue
            if "prior_age" in m:
                # Возраст из прежней графы относится к другому году, но может
                # быть переписан из уже учтённой сказки. Сохраняем общий origin.
                prior = birth_window(
                    {"date": str(m["prior_year"]), "calendar": when(r)["calendar"]},
                    m["prior_age"],
                )
                ages[m["key"]].append(
                    {
                        "record": r["id"],
                        "origin": m.get("prior_origin", sources[r["ref"]]["origin"]),
                        "from": str(prior.first),
                        "to": str(prior.last),
                        "prior": True,
                    }
                )
            if m["role"] == "child" and r["kind"] == "birth":
                span = period(when(r))
            elif m.get("age"):
                span = birth_window(when(r), m["age"])
            else:
                continue
            ages[m["key"]].append(
                {
                    "record": r["id"],
                    "origin": sources[r["ref"]]["origin"],
                    "from": str(span.first),
                    "to": str(span.last),
                }
            )
    couples, network, female = parish(rows)
    return {
        "matches": pairs,
        "changes": changes,
        "annual": annual(lists),
        "births": [{"key": key, **consensus(v)} for key, v in ages.items()],
        "families": couples,
        "pair_leads": pair_leads(rows),
        "network": network,
        "female": female,
        "surnames": surname_index(rows),
        "moves": movements,
        "gaps": [gap_options(g) for g in data.get("gaps", [])],
        "coverage": data.get("coverage", []),
    }
