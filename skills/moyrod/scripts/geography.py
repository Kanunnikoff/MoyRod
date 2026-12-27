"""Учитываем дату и источники привязки, включая противоречащие версии."""

from math import asin, cos, radians, sin, sqrt

from evidence import require
from inventories import match
from names import fold

EARTH_KM = 6371.009
EVENTS = (
    "Рождение",
    "Крещение",
    "Брак",
    "Проживание",
    "Работа",
    "Служба",
    "Награда",
    "Переезд",
    "Лечение",
    "Захоронение",
    "Учёба",
    "Смерть",
    "Упоминание",
)


def year(value):
    require(type(value) is int and 1 <= value <= 9999, "Проверьте год")
    return value


def active(item, when):
    return item["from"] <= when <= item["to"]


def period_check(row):
    require(year(row["from"]) <= year(row["to"]), "Обратный интервал")


def history(site, when):
    return [e for e in site.get("history", []) if active(e, when)]


def names(site, when):
    return list(
        dict.fromkeys(
            [e["name"] for e in history(site, when)]
            + [site["name"], *site.get("aliases", [])]
        )
    )


def distance(a, b):
    if "lat" not in a or "lat" not in b:
        return None
    lat1, lat2 = radians(a["lat"]), radians(b["lat"])
    delta = radians(a["lon"] - b["lon"])
    value = sin((lat1 - lat2) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta / 2) ** 2
    return round(2 * EARTH_KM * asin(sqrt(min(1, max(0, value)))), 2)


def candidates(sites, when, clues, exclude=()):
    """Поиск по признакам. Отсутствие в описании означает пробел, не опровержение."""
    options = []
    for site in sites.values():
        eras = history(site, when)
        source_text = names(site, when) + [
            v for e in eras for v in e.values() if isinstance(v, str)
        ]
        source_text += [site.get("note", "")]
        source_text += [
            d["text"] for d in site.get("details", []) if d["from"] <= when <= d["to"]
        ]
        found = {}
        for term in [*clues, *exclude]:
            found[term] = match({"raw": source_text}, term)
        against = [v for v in exclude if found[v]]
        hits = {k: found[k] for k in clues if found[k]}
        if not eras:
            missing = ["нет административных сведений на год"]
        else:
            missing = []
        options.append(
            {
                "place": site["id"],
                "name": site["name"],
                "matched": hits,
                "against": against,
                "unknown": missing + [k for k in clues if not found[k]],
                "refs": list(
                    dict.fromkeys(
                        site["refs"]
                        + [
                            v
                            for row in [*eras, *site.get("details", [])]
                            for v in row["refs"]
                        ]
                    )
                ),
            }
        )
    return sorted(
        options,
        key=lambda r: (
            bool(r["against"]),
            -len(r["matched"]),
            -sum(v == "совпадение" for v in r["matched"].values()),
        ),
    )


def communities(raw, site, when, faith=""):
    rows = [
        r
        for r in raw.get("parishes", [])
        if site["id"] in r["places"] and active(r, when)
    ]
    # Сведения из существующих проектов сохраняем наряду с новыми списками.
    for e in history(site, when):
        if e.get("parish") and not any(
            r["name"] == e["parish"] and r["faith"] == e.get("faith") for r in rows
        ):
            rows.append(
                {
                    **e,
                    "places": [site["id"]],
                    "name": e["parish"],
                    "faith": e.get("faith", "не указана"),
                }
            )
    return [r for r in rows if not faith or fold(r["faith"]) == fold(faith)]


def neighbors(study, key, when, faith=""):
    base = study.places[key]
    result = []
    for other, site in study.places.items():
        if other == key:
            continue
        reasons = []
        for r in study.raw.get("connections", []):
            if {r["a"], r["b"]} == {key, other} and active(r, when):
                reasons.append(
                    r["text"] + (" (?)" if r["category"] != "record" else "")
                )
        for group in communities(study.raw, base, when, faith):
            if other in group["places"]:
                reasons.append(
                    "Общая община · "
                    + group["name"]
                    + (" (?)" if group.get("category") != "record" else "")
                )
        for e in history(base, when):
            for f in history(site, when):
                if any(
                    e.get(k) and e[k] == f.get(k)
                    for k in ("volost", "council", "district")
                ):
                    reasons.append("Совпадает название административной единицы")
        km = distance(base, site)
        if reasons or km is not None:
            result.append(
                {
                    "place": other,
                    "name": site["name"],
                    "km": km,
                    "why": list(dict.fromkeys(reasons)),
                }
            )
    return sorted(result, key=lambda r: (-len(r["why"]), r["km"] is None, r["km"]))


def check_geography(study):
    raw = study.raw
    audit = study.book.audit
    for site in study.places.values():
        for item in site.get("details", []):
            period_check(item)
            audit.fact(item)
            for k in ("topic", "text"):
                study.clean(item[k])
            if "media" in item:
                require(
                    any(
                        r["file"] == item["media"] and r.get("cleared") is True
                        for r in study.book.d["media"]
                    ),
                    "Сначала проверьте материал места",
                )
    for group in raw.get("parishes", []):
        period_check(group)
        audit.fact(group)
        require(
            group["places"] and set(group["places"]) <= study.places.keys(),
            "Неизвестное селение в общине",
        )
        study.clean(group["name"])
        study.clean(group["faith"])
    for r in raw.get("connections", []):
        period_check(r)
        audit.fact(r)
        require(
            r["a"] != r["b"] and {r["a"], r["b"]} <= study.places.keys(),
            "Проверьте пару мест",
        )
        study.clean(r["text"])
    for e in raw.get("events", []):
        require(
            e.get("kind", "Упоминание") in EVENTS, "Неизвестный тип события на карте"
        )
    for r in raw.get("routes", []):
        period_check(r)
        audit.fact(r)
        require(
            r["category"] in {"record", "lead"}
            and r["person"] in study.people
            and r["a"] != r["b"]
            and {r["a"], r["b"]} <= study.places.keys(),
            "Укажите два места и основание переезда",
        )
        study.clean(r["text"])
    for branch in raw.get("branches", []):
        require(
            branch["people"] and set(branch["people"]) <= study.people.keys(),
            "Неизвестный участник ветви",
        )
        study.clean(branch["name"])
