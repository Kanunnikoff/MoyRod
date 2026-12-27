"""Следы, маршруты и пробелы. Выводы не изменяют дерево."""

from collections import defaultdict
from datetime import date
from itertools import pairwise
from pathlib import Path

from chronology import parse_estimate
from dating import period
from evidence import require
from geography import distance
from settlement import keyed
from workspace import safe

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FILE = "migration.json"
TABLES = ("marks", "moves", "gaps", "maps")
ROLES = {
    "present": "Лично",
    "home": "Проживание",
    "registered": "Приписка",
    "born": "Место рождения по анкете",
    "mentioned": "Упоминание",
    "absent": "Временно отсутствует",
    "planned": "Намерение",
    "work": "Работа",
    "study": "Учёба",
    "marriage": "Брак",
    "child": "Запись о ребёнке",
    "property": "Имущество",
    "death": "Смерть",
}
KINDS = {
    "origin": "Происхождение",
    "settle": "Переселение",
    "work": "Заработок",
    "city": "В город",
    "war": "Эвакуация и разлука",
    "exile": "Ссылка и выселение",
    "abroad": "За границу",
    "return": "Возвращение",
}
CAUSE = {
    "forced": "Вынужденно",
    "voluntary": "По своей воле",
    "unknown": "Причина неизвестна",
}
ALTERNATIVES = {
    "Переезд": "Проверить выбытие, прибытие и следующий список дворов",
    "Смена имени": "Сопоставить брак, усыновление, натурализацию и прежние фамилии",
    "Временное отсутствие": "Проверить учёбу, наём, службу, больницу и возвращение",
    "Смерть": "Проверить все приходы, гражданские записи и кладбища",
    "Пробел учёта": "Сверить границы, сохранность, новые номера дворов и соседние листы",
}
CHECK = "Сверить дни, календари, тёзок, транспорт и смысл граф"
COMMON = {"id", "text", "refs", "locator", "category", "verify", "include"}
FIELDS = {
    "marks": {
        "date",
        "calendar",
        "dual",
        "person",
        "place",
        "role",
        "presence",
        "group",
        "generation",
        "release",
    },
    "moves": {"a", "b", "kind", "cause", "release"},
    "gaps": {"anchor", "options"},
    "maps": {"file", "rights", "year"},
}


def preserve(before, after):
    for key in TABLES:
        require(
            keyed(before.get(key, [])).keys() <= keyed(after.get(key, [])).keys(),
            "Из реестра исчезли строки · " + key,
        )


def visible(data):
    return {k: [r for r in data.get(k, []) if r.get("include") is True] for k in TABLES}


def direct(r):
    return r.get("presence") is True and r.get("category") == "record"


def deceased(p):
    proof = p.get("evidence", {}).get("died", p)
    return bool(
        p.get("died")
        and (parse_estimate(p["died"]).last or date.max) <= date.today()
        and "died" not in p.get("uncertain", [])
        and proof.get("category") == "record"
        and p.get("status") == "family"
    )


def validate(data, book, clean):
    require(
        data.get("format") == 1 and set(data) <= {"format", *TABLES},
        "Проверьте формат migration.json",
    )
    marks = keyed(data.get("marks", []))
    seen = set()
    for key in TABLES:
        rows = data.get(key, [])
        require(isinstance(rows, list), "Ожидался список · " + key)
        for i, r in keyed(rows).items():
            require(
                i not in seen
                and set(r) <= COMMON | FIELDS[key]
                and type(r.get("include", False)) is bool,
                "Повтор кода, лишнее поле или неверный допуск · " + i,
            )
            seen.add(i)
            clean(r["text"])
            clean(r["locator"])
            if "verify" in r:
                clean(r["verify"])
            require(
                r["category"] in ("record", "lead", "family", "conflict"),
                "Проверьте статус",
            )
            book.audit.fact(r)
            if key == "marks":
                p = book.people[r["person"]]
                period(r)
                require(
                    r["place"] in book.study.places and r["role"] in ROLES,
                    "Проверьте место и роль",
                )
                require(
                    type(r.get("presence", False)) is bool
                    and type(r.get("release", False)) is bool,
                    "Проверьте признаки",
                )
                require(
                    not r.get("presence")
                    or r["role"]
                    in {"present", "home", "work", "study", "marriage", "death"},
                    "Косвенное упоминание не подтверждает присутствие",
                )
                if "group" in r:
                    clean(r["group"])
                if "generation" in r:
                    require(type(r["generation"]) is int, "Нужно целое поколение")
                if r.get("include") or r.get("release"):
                    require(
                        deceased(p),
                        "Для книги и передачи нужна документированная смерть установленного лица",
                    )
            elif key == "moves":
                a, b = marks[r["a"]], marks[r["b"]]
                require(
                    a["person"] == b["person"] and a["place"] != b["place"],
                    "Нужны два места одного человека",
                )
                require(
                    r["kind"] in KINDS and r["cause"] in CAUSE,
                    "Проверьте вид перемещения",
                )
                require(
                    period(a).first <= period(b).last, "Обратная последовательность"
                )
                require(
                    type(r.get("release", False)) is bool
                    and (
                        not r.get("release")
                        or r["category"] == "record"
                        and a.get("release")
                        and b.get("release")
                    ),
                    "Не подтверждена передача линии и обеих точек",
                )
                if r["category"] == "record":
                    require(
                        direct(a) and direct(b) and period(a).last < period(b).first,
                        "Подтвердите личное присутствие и порядок или отметьте версию",
                    )
                require(
                    not r.get("include") or a.get("include") and b.get("include"),
                    "Скрыта точка пути",
                )
            elif key == "gaps":
                anchor = marks[r["anchor"]]
                require(
                    not r.get("include") or anchor.get("include"),
                    "Скрыта исходная запись",
                )
                require(
                    r["category"] in ("lead", "conflict")
                    and isinstance(r["options"], dict)
                    and len(r["options"]) >= 2,
                    "Нужны конкурирующие версии и проверки",
                )
                for h, step in r["options"].items():
                    clean(h)
                    clean(step)
            else:
                clean(r["rights"])
                require(
                    type(r["year"]) is int and 1 <= r["year"] <= 9999, "Нужен год карты"
                )
                name = r["file"]
                require(
                    Path(name).name == name
                    and Path(name).suffix.lower() in {".jpg", ".jpeg", ".png"}
                    and safe(book.base, "media/" + name).is_file(),
                    "Нужна местная карта в media",
                )


def trace(book):
    # Не расширяем круг участников автоматически по ссылкам на родителей и свидетелей.
    for e in book.study.raw.get("events", []):
        if e.get("place"):
            yield {**e, "id": "event/" + e["id"], "role": e.get("kind", "Упоминание")}


def analyze(data, book, existing=True):
    places = book.study.places
    rows = list(data.get("marks", []))
    if existing:
        rows.extend(trace(book))
    marks = keyed(data.get("marks", []))
    paths = []
    conflicts = []
    intervals = []
    leads = []
    people = defaultdict(list)
    families = defaultdict(set)
    last = {}
    gaps = []
    for r in rows:
        people[r["person"]].append(r)
        if r.get("group"):
            families[r["group"]].add(r["person"])

    def pair(a, b):
        return {
            "person": a["person"],
            "a": a["id"],
            "b": b["id"],
            "km": distance(places[a["place"]], places[b["place"]]),
            "refs": sorted(set(a["refs"] + b["refs"])),
            "independent": len(book.audit.groups(a) | book.audit.groups(b)),
        }

    spans = {row["id"]: period(row) for row in rows}

    def span(row):
        return spans[row["id"]]

    for pid, items in people.items():
        # Интервалы точности не заменяем серединой года. При пересечении
        # личных следов порядок неизвестен. Однодневная поездка возможна.
        items.sort(key=lambda x: (span(x).first, span(x).last, x["id"]))
        confirmed = [x for x in items if direct(x)]
        if confirmed:
            latest = max(span(x).first for x in confirmed)
            last[pid] = [x["id"] for x in confirmed if span(x).last >= latest]
        # Достаточно хранить те записи, которые всё ещё могут совпасть по дате.
        active = []
        for b in confirmed:
            active = [a for a in active if span(a).last >= span(b).first]
            for a in active:
                if a["place"] == b["place"]:
                    continue
                same = span(a).first == span(b).last == span(a).last
                conflicts.append(
                    {
                        **pair(a, b),
                        "reason": "Два места в один день"
                        if same
                        else "Периоды пересекаются",
                        "check": CHECK,
                    }
                )
            active.append(b)
        for a, b in pairwise(confirmed):
            if a["place"] != b["place"] and span(a).last < span(b).first:
                intervals.append(
                    {
                        **pair(a, b),
                        "from": span(a).first.isoformat(),
                        "to": span(b).last.isoformat(),
                        "check": "Возможна поездка. Найти свидетельство смены жительства",
                    }
                )
        for a, b in pairwise(items):
            if a["place"] != b["place"] and not (direct(a) and direct(b)):
                leads.append(
                    {
                        **pair(a, b),
                        "clues": [a["role"], b["role"]],
                        "check": ALTERNATIVES,
                    }
                )
    for m in data.get("moves", []):
        a, b = marks[m["a"]], marks[m["b"]]
        paths.append(
            {
                **m,
                **pair(a, b),
                "refs": m["refs"],
                "from": span(a).first.isoformat(),
                "to": span(b).last.isoformat(),
            }
        )
    for g in data.get("gaps", []):
        p = marks[g["anchor"]]["person"]
        gaps.append(
            {
                **g,
                "person": p,
                "last": last.get(p, []),
                "recheck": g["anchor"] not in last.get(p, []),
            }
        )
    return {
        "moves": paths,
        "intervals": intervals,
        "issues": conflicts,
        "signals": leads,
        "last": last,
        "gaps": gaps,
        "groups": {k: sorted(v) for k, v in families.items()},
    }


def compare(report, a, b):
    lhs, rhs = (set(report["groups"][k]) for k in (a, b))
    return {
        "both": sorted(lhs & rhs),
        "only_first": sorted(lhs - rhs),
        "only_second": sorted(rhs - lhs),
        "check": "Разница списков не доказывает разлуку. Проверьте временно отсутствующих и возрастной охват",
    }


def missing(report, book, year):
    # Отсечка задаётся исследователем. Даже полный разрыв ряда не означает гибели.
    marks = {r["id"]: r for r in [*(book.journal or {}).get("marks", []), *trace(book)]}
    result = []
    branches = book.study.raw.get("branches", [])
    for pid, latest in report["last"].items():
        if not latest or any(
            period(marks[x]).last.year >= year
            or marks[x]["role"] in ("death", "Смерть")
            for x in latest
        ):
            continue
        p = book.people[pid]
        if p["status"] != "family":
            continue
        if deceased(p):
            end = parse_estimate(p["died"]).last
            if end and end.year < year:
                continue
        result.append(
            {
                "branches": [b["name"] for b in branches if pid in b["people"]],
                "person": pid,
                "last": latest,
                "death_recorded": deceased(p),
                "options": ALTERNATIVES,
            }
        )
    return result
