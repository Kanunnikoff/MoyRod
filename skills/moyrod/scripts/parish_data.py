"""Реестр общин, экземпляров, выписок и выводов о конкретных полях."""

from collections import Counter, defaultdict
from pathlib import Path

from dating import birth_window, period
from evidence import parts, require, valid_id
from geography import year
from holdings import ACCESS
from settlement import ROLES, STATES, keyed

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FILE = "parish.json"
TABLES = ("communities", "volumes", "entries", "claims")
SECTIONS = {
    "birth": "Рождения и крещения",
    "marriage": "Браки",
    "death": "Смерти и погребения",
    "confession": "Исповедные росписи",
    "banns": "Брачные обыски и приложения",
    "clergy": "Духовенство",
    "other": "Иные документы",
}
DATES = {
    "birth": "Рождение",
    "baptism": "Крещение",
    "marriage": "Брак",
    "death": "Смерть",
    "burial": "Погребение",
    "date": "Дата документа",
}
PEOPLE = {
    **ROLES,
    "clergy": "Священнослужитель",
    "deacon": "Диакон",
    "reader": "Псаломщик",
    "signer": "Подписавший",
    "attestor": "Свидетель",
    "spouse": "Супруг",
    "relative": "Родственник",
}
STATUS = {
    "direct": "Документально подтверждено",
    "indirect": "Подтверждено косвенно",
    "likely": "Вероятно (?)",
    "possible": "Возможно (?)",
    "conflict": "Противоречие (?)",
    "unknown": "Не установлено",
    "rejected": "Опровергнуто",
}
ALTERNATIVES = {
    "birth": [
        "Росписи и посемейные списки",
        "Брачный обыск и выпись о возрасте",
        "Призывные и школьные списки",
    ],
    "marriage": [
        "Обыск и приложения",
        "Первые дети и последние раздельные росписи",
        "Разрешение и дело консистории",
    ],
    "death": [
        "Кладбищенская книга",
        "Наследственное дело и опека",
        "Отметка о выбытии, повторный брак",
    ],
    "parents": [
        "Братья и сёстры",
        "Опекунское дело",
        "Семейный список с отношением к главе",
    ],
    "maiden": [
        "Брачный обыск и выпись о рождении",
        "Приданое и наследство",
        "Браки сестёр, восприемники и поручители",
    ],
    "volume": [
        "Второй экземпляр и соседние фонды",
        "Выписи в личных делах",
        "Иная община и гражданский учёт",
    ],
}
COMMON = {"id", "refs", "locator", "include", "media"}
FIELDS = {
    "communities": {
        "name",
        "faith",
        "places",
        "from",
        "to",
        "history",
        "temple",
        "district",
        "diocese",
        "chapels",
        "now",
        "category",
        "verify",
    },
    "volumes": {
        "community",
        "year",
        "section",
        "copy",
        "signature",
        "state",
        "access",
        "scope",
        "checks",
        "next",
    },
    "entries": {
        "volume",
        "unit",
        "family",
        "dates",
        "calendar",
        "members",
        "fields",
        "number",
        "series",
        "text",
        "reviewed",
    },
    "claims": {
        "person",
        "field",
        "value",
        "status",
        "support",
        "against",
        "reason",
        "next",
        "bounds",
    },
}
MEMBER = {
    "name",
    "role",
    "person",
    "actor",
    "side",
    "age",
    "note",
    "residence",
    "estate",
    "origin",
    "status",
    "absence",
    "house",
    "order",
    "parents",
    "maiden",
    "title",
}


def preserve(before, after):
    for key in TABLES:
        require(
            keyed(before.get(key, [])).keys() <= keyed(after.get(key, [])).keys(),
            "Пропали строки реестра · " + key,
        )
    entries = keyed(after.get("entries", []))
    for old in before.get("entries", []):
        row = entries[old["id"]]
        require(
            len(row["members"]) >= len(old["members"])
            and old["dates"].keys() <= row["dates"].keys(),
            "Пропали участники или даты выписки",
        )


def visible(data):
    result = {
        k: [r for r in data.get(k, []) if r.get("include") is True] for k in TABLES
    }
    # Скрытые выписки не должны порождать мнимые пропуски номеров в книге.
    hidden = {e["volume"] for e in data.get("entries", []) if not e.get("include")}
    result["volumes"] = [
        dict(
            v,
            checks={
                k: c
                for k, c in v.get("checks", {}).items()
                if k in ("months", "leaves")
            },
        )
        if v["id"] in hidden
        else v
        for v in result["volumes"]
    ]
    return result


def stamp(entry, field):
    return {"date": entry["dates"][field], "calendar": entry["calendar"]}


def identity(m):
    if m.get("person"):
        return "person/" + m["person"]
    if m.get("actor"):
        return "actor/" + m["actor"]
    return None


def check_ranges(volume, entries):
    # Явно проверенные месяцы отличаются от месяцев, где нашлись события.
    # Нумерация мужских и женских записей может начинаться заново.
    seen = defaultdict(list)
    for e in entries:
        if "number" in e:
            seen[e.get("series", "numbers")].append(e["number"])
    result = []
    checks = volume.get("checks", {})
    require(isinstance(checks, dict), "Нужен словарь проверок")
    for k, check in checks.items():
        require(
            isinstance(check, dict)
            and k in {"months", "leaves", "numbers", "male", "female"}
            and set(check) <= {"range", "seen"},
            "Проверьте вид нумерации",
        )
        lo, hi = check["range"]
        require(
            type(lo) is int
            and type(hi) is int
            and 1 <= lo <= hi <= (12 if k == "months" else 100000),
            "Проверьте границы нумерации",
        )
        source = check.get("seen", []) if k in ("months", "leaves") else seen[k]
        require(
            (k in ("months", "leaves") or "seen" not in check)
            and isinstance(source, list)
            and all(type(x) is int and lo <= x <= hi for x in source),
            "Проверьте номера в пределах ряда",
        )
        duplicates = [n for n, c in Counter(source).items() if c > 1]
        missing = sorted(set(range(lo, hi + 1)) - set(source))
        result.append(
            {
                "volume": volume["id"],
                "series": k,
                "missing": parts(missing),
                "duplicates": parts(sorted(duplicates)),
                "count": len(source),
            }
        )
    return result


def validate(data, book, clean):
    require(
        isinstance(data, dict)
        and data.get("format") == 1
        and set(data) <= {"format", *TABLES},
        "Проверьте формат parish.json",
    )
    tables = {}
    ids = set()
    for table in TABLES:
        rows = data.get(table, [])
        require(isinstance(rows, list), "Ожидался список · " + table)
        tables[table] = keyed(rows)
        for r in rows:
            require(
                r["id"] not in ids
                and set(r) <= COMMON | FIELDS[table]
                and type(r.get("include", False)) is bool,
                "Повтор кода, лишнее поле или неверный допуск · " + r["id"],
            )
            ids.add(r["id"])
            clean(r["locator"])
            book.audit.groups(r)
            if "media" in r:
                n = r["media"]
                require(
                    type(n) is int
                    and 0 <= n < len(book.d["media"])
                    and book.d["media"][n].get("cleared") is True,
                    "Нужен разрешённый снимок",
                )
            for k, v in r.items():
                if k not in {
                    "media",
                    "include",
                    "refs",
                    "places",
                    "from",
                    "to",
                    "year",
                    "checks",
                    "dates",
                    "members",
                    "fields",
                    "number",
                    "reviewed",
                    "support",
                    "against",
                    "bounds",
                }:
                    clean(v)
    for c in tables["communities"].values():
        book.audit.fact(c)
        require(
            year(c["from"]) <= year(c["to"])
            and isinstance(c["places"], list)
            and c["places"]
            and set(c["places"]) <= book.study.places.keys(),
            "Проверьте период и селения общины",
        )
        for k in ("name", "faith", "history"):
            clean(c[k])
    for v in tables["volumes"].values():
        c = tables["communities"][v["community"]]
        require(
            c["from"] <= year(v["year"]) <= c["to"]
            and v["section"] in SECTIONS
            and v["state"] in STATES
            and v["access"] in ACCESS,
            "Проверьте год, часть, сохранность и доступ",
        )
        require(not v.get("include") or c.get("include"), "Скрыта община")
        for k in ("copy", "signature", "scope", "next"):
            clean(v[k])
        if v["state"] == "lost":
            require(
                book.audit.groups(v, "record"),
                "Утрата требует документального основания",
            )
    contents = defaultdict(list)
    units = {}
    for e in tables["entries"].values():
        v = tables["volumes"][e["volume"]]
        contents[v["id"]].append(e)
        require(not e.get("include") or v.get("include"), "Скрыт экземпляр")
        require(
            v["state"] not in {"lost", "unknown", "na"}
            and type(e["reviewed"]) is bool
            and valid_id(e["unit"]),
            "Уточните экземпляр, сверку и код события",
        )
        if e["reviewed"]:
            require(
                book.audit.groups(e, "record") or book.audit.groups(e, "copy"),
                "Нужен документ или копия",
            )
        if "family" in e:
            require(valid_id(e["family"]), "Нужен код семьи")
        if "number" in e:
            require(
                type(e["number"]) is int
                and e["number"] > 0
                and e.get("series", "numbers") in ("male", "female", "numbers"),
                "Проверьте номер записи",
            )
        if "series" in e:
            require("number" in e, "Нужен номер записи")
        clean(e["text"])
        require(
            isinstance(e["dates"], dict)
            and isinstance(e.get("fields", {}), dict)
            and e["dates"]
            and set(e["dates"]) <= DATES.keys(),
            "Укажите даты в именованных полях",
        )
        for k in e["dates"]:
            clean(e["dates"][k])
            period(stamp(e, k))
        for k, value in e.get("fields", {}).items():
            clean(k)
            clean(value)
        # Независимость экземпляров нельзя вывести из разных архивных шифров.
        key = (v["community"], v["year"], v["section"])
        require(
            units.setdefault(e["unit"], key) == key,
            "Разные части книги или общины под одним кодом записи",
        )
        require(
            e["members"] and isinstance(e["members"], list), "Укажите всех участников"
        )
        for m in e["members"]:
            require(
                set(m) <= MEMBER and m["role"] in PEOPLE,
                "Неизвестная роль или поле участника",
            )
            clean(m["name"])
            for k, x in m.items():
                if k != "age":
                    clean(x)
            if "person" in m:
                require(
                    m["person"] in book.people and "actor" not in m,
                    "Проверьте связь с человеком",
                )
            if "actor" in m:
                require(valid_id(m["actor"]), "Проверьте код участника")
            if "age" in m:
                require(
                    isinstance(m["age"], dict)
                    and set(m["age"]) <= {"value", "unit", "tolerance", "approximate"},
                    "Проверьте возраст",
                )
                birth_window(stamp(e, next(iter(e["dates"]))), m["age"])
    for v in tables["volumes"].values():
        rows = contents[v["id"]]
        checks = check_ranges(v, rows)
        if v["state"] == "done":
            require(
                checks
                and all(r["reviewed"] for r in rows)
                and all(not (r["missing"] or r["duplicates"]) for r in checks),
                "Есть непроверенные записи, повторы, пробелы или не задан объём проверки",
            )
    for q in tables["claims"].values():
        validate_claim(q, tables["entries"], book, clean)


def direct_record(q, e):
    # Отдельные графы события и родственные роли обязательны. Упоминание
    # в качестве поручителя не подтверждает собственный брак поручителя.
    field = q["field"]
    members = [m for m in e["members"] if m.get("person") == q["person"]]
    roles = {m["role"] for m in members}
    if field == "maiden":
        return any(m.get("maiden") == q["value"] for m in members)
    if field == "parents":
        return "child" in roles and any(
            m["role"] in ("father", "mother") for m in e["members"]
        )
    principal = {"birth": {"child"}, "marriage": {"bride", "groom"}, "death": {"dead"}}
    return field in e["dates"] and bool(roles & principal.get(field, set()))


def validate_claim(q, entries, book, clean):
    require(
        q["person"] in book.people
        and q["field"] in ALTERNATIVES
        and q["status"] in STATUS,
        "Проверьте предмет вывода",
    )
    for k in ("value", "reason", "next"):
        clean(q[k])
    yes, no = q["support"], q.get("against", [])
    require(
        isinstance(yes, list)
        and isinstance(no, list)
        and len(set(yes + no)) == len(yes + no),
        "Повтор довода",
    )
    for i in yes + no:
        require(
            not q.get("include") or entries[i].get("include"),
            "Скрыта запись, необходимая для вывода",
        )
    if q["status"] in ("direct", "indirect"):
        require(
            yes
            and not no
            and all(entries[i]["reviewed"] for i in yes)
            and book.people[q["person"]]["status"] == "family",
            "Подтверждение требует сверенной записи без открытых возражений",
        )
        if q["status"] == "direct":
            require(
                any(
                    book.audit.groups(entries[i], "record")
                    and direct_record(q, entries[i])
                    for i in yes
                ),
                "Нужна непосредственная запись о человеке",
            )
        else:
            # Даже при ошибке в происхождении источников две выписки одного
            # события или два экземпляра одной записи не дают второго довода.
            from itertools import combinations

            require(
                any(
                    entries[a]["unit"] != entries[b]["unit"]
                    and book.audit.groups(entries[a])
                    and book.audit.groups(entries[b])
                    and book.audit.groups(entries[a]).isdisjoint(
                        book.audit.groups(entries[b])
                    )
                    for a, b in combinations(yes, 2)
                ),
                "Нужны независимые подтверждения",
            )
    if q["status"] == "conflict":
        require(yes and no, "Укажите обе стороны")
    if q["status"] == "rejected":
        require(no, "Нужно опровержение")
    if q["status"] in ("likely", "possible"):
        require(yes, "Укажите основания версии")
    for b in q.get("bounds", []):
        require(
            (b["entry"] in yes or (q["status"] == "conflict" and b["entry"] in no))
            and b["field"] in entries[b["entry"]]["dates"]
            and b["relation"] in {"at", "before", "after", "age"},
            "Проверьте пределы",
        )
        require(set(b) == {"entry", "field", "relation"}, "Лишняя графа границы")
    if q.get("bounds"):
        require(q["field"] in ("birth", "death", "marriage"), "Нужен вопрос о дате")
        if window(q, entries)["conflict"]:
            require(q["status"] == "conflict", "Границы противоречат друг другу")


def window(q, entries):
    from datetime import timedelta

    lows, highs = [], []
    for b in q.get("bounds", []):
        e = entries[b["entry"]]
        row = stamp(e, b["field"])
        span = period(row)
        relation = b["relation"]
        if relation == "age":
            aged = [
                m["age"]
                for m in e["members"]
                if m.get("person") == q["person"] and "age" in m
            ]
            require(
                len(aged) == 1 and q["field"] == "birth",
                "Для возраста требуется один участник",
            )
            span = birth_window(row, aged[0])
        # При неточной дате берём внешнюю границу. Если событие датировано
        # годом, «после» может означать ещё тот же календарный год.
        if relation != "before":
            lows.append(span.first + timedelta(days=int(relation == "after")))
        if relation != "after":
            highs.append(span.last - timedelta(days=int(relation == "before")))
    lo = max(lows, default=None)
    hi = min(highs, default=None)
    return {
        "first": lo.isoformat() if lo else None,
        "last": hi.isoformat() if hi else None,
        "conflict": bool(lo and hi and lo > hi),
    }


def chronology_issues(data, book):
    """Сверяем единовременные события по ключу биографии и общей шкале дат."""
    events = defaultdict(list)
    kinds = {
        "Рождение": "birth",
        "Крещение": "baptism",
        "Смерть": "death",
        "Погребение": "burial",
    }
    for event in book.d.get("research", {}).get("events", []):
        field = kinds.get(event.get("kind"))
        if field and event.get("person"):
            events[event["person"], field].append((event["id"], period(event)))
    # Без кода конкретного союза нельзя считать разные даты браков ошибкой.
    # В поимённом реестре сопоставляем только отмеченных главных участников.
    from settlement import when

    for r in (book.population or {}).get("records", []):
        role = {"birth": "child", "death": "dead"}.get(r["kind"])
        for m in r["members"]:
            if role == m["role"] and m.get("person"):
                events[m["person"], r["kind"]].append((r["id"], period(when(r))))
    issues = []
    for e in data.get("entries", []):
        for field in e["dates"]:
            role = {
                "birth": "child",
                "baptism": "child",
                "death": "dead",
                "burial": "dead",
            }.get(field)
            for m in e["members"]:
                if role != m["role"] or not m.get("person"):
                    continue
                span = period(stamp(e, field))
                previous = events[m["person"], field]
                for code, other in previous:
                    if span.first > other.last or span.last < other.first:
                        issues.append(
                            {
                                "entry": e["id"],
                                "issue": f"{DATES[field]} · {m['person']} · дата расходится с записью {code}. Сверить стиль и личность",
                            }
                        )
                previous.append((e["id"], span))
    return issues
