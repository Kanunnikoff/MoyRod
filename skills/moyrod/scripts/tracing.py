"""Сравнение документов и конкурирующих версий. Выводы не записываются в дерево."""

from collections import defaultdict
from itertools import combinations

from evidence import require, valid_id
from names import fold
from units import bounds

LABELS = {
    "letter": "Письмо",
    "contact": "Личный контакт",
    "silence": "Связь прервалась",
    "missing": "Сведения о пропаже",
    "notice": "Извещение",
    "search": "Результат проверки",
    "sighting": "Свидетельство встречи",
}
PRESENCE = {"letter", "contact", "sighting"}
SCOPES_TO_PAUSE = {
    "service",
    "awards",
    "repression",
    "captivity",
    "missing",
    "graves",
    "all",
}
STATES = {
    "open": "Проверяется",
    "paused": "Отложено",
    "rejected": "Опровергнуто",
    "confirmed": "Подтверждено",
}
# Регистрационный номер получает смысл лишь вместе с выдавшим его учреждением.
SCOPES = {"number": "camp", "case": "authority", "order": "unit"}
COMPARE = {
    "office",
    "draftplace",
    "unit",
    "mail",
    "rank",
    "locality",
    "birth",
    "birthplace",
    "relative",
    "name",
    "camp",
    "number",
    "case",
    "facility",
    "authority",
    "hospital",
    "employer",
    "maiden",
    "order",
    "ship",
    "route",
}


def compare(a, b, origins):
    left, right = a.get("fields", {}), b.get("fields", {})
    same, other, unknown = [], [], []
    for key in sorted(COMPARE & (left.keys() | right.keys())):
        owner = SCOPES.get(key)
        if (
            key not in left
            or key not in right
            or (
                owner
                and (
                    owner not in left or fold(left[owner]) != fold(right.get(owner, ""))
                )
            )
        ):
            unknown.append(key)
        elif fold(left[key]) == fold(right[key]):
            same.append(key)
        else:
            other.append(key)
    common = origins(a) & origins(b)
    return {
        "a": a["id"],
        "b": b["id"],
        "same": same,
        "different": other,
        "unknown": unknown,
        "common": sorted(common),
    }


def last_traces(rows):
    # При неопределённости хронологии сохраняем все возможные последние свидетельства.
    dated = [(r, bounds(r["at"])) for r in rows if r.get("at")]
    if not dated:
        return []
    latest = max(s.first for _, s in dated)
    return [r["id"] for r, s in dated if s.last >= latest]


def theories(book, rows, events):
    groups = defaultdict(list)
    seen = set()
    for row in rows:
        uid = row["id"]
        require(
            valid_id(uid) and uid not in seen and row["person"] in book.people,
            "Ошибка кода версии или человека",
        )
        seen.add(uid)
        require(
            set(row)
            <= {
                "id",
                "person",
                "title",
                "state",
                "next",
                "for",
                "against",
                "reason",
                "refs",
                "checked",
                "scope",
            },
            "Неизвестное поле версии",
        )
        require(
            row["state"] in STATES
            and all(row[k].strip() for k in ("title", "next", "reason")),
            "Уточните версию, основание и проверку",
        )
        require(
            row.get("scope", "all") in SCOPES_TO_PAUSE, "Неизвестное направление версии"
        )
        book.audit.groups(row)
        if "checked" in row:
            book.audit.groups({"refs": row["checked"]})
        keys = []
        for field in ("for", "against"):
            require(isinstance(row[field], list), "Нужен список свидетельств")
            keys.extend(row[field])
        require(
            len(set(keys)) == len(keys)
            and all(k in events and events[k]["person"] == row["person"] for k in keys),
            "Версия ссылается на чужое, повторное или неизвестное событие",
        )
        if row["state"] in {"confirmed", "rejected"}:
            side = "for" if row["state"] == "confirmed" else "against"
            require(
                any(
                    events[k]["category"] == "record"
                    and events[k]["kind"]
                    not in {
                        "search",
                        "unit",
                        "silence",
                        "missing",
                        "notice",
                        "charge",
                        "repatriation",
                        "nomination",
                    }
                    and set(row["refs"]) & set(events[k]["refs"])
                    for k in row[side]
                ),
                "Закрытие версии требует прямого документа с этой стороны",
            )
        groups[row["person"]].append(row)
    return groups


def pairs(rows):
    # Явное сопоставление с тёзкой не переносит его находки к исследуемому лицу.
    explicit = set()
    for row in rows.values():
        for k in row.get("compare", []):
            require(k in rows and k != row["id"], "Проверьте коды сравнения")
            explicit.add(tuple(sorted((k, row["id"]))))
    # Не перебираем пары всех людей большой книги. Сравниваем внутри карточки,
    # а между разными людьми только явно указанные пары.
    by_person = defaultdict(list)
    for k in sorted(rows):
        by_person[rows[k]["person"]].append(k)
    for keys in by_person.values():
        for a, b in combinations(keys, 2):
            if (a, b) not in explicit:
                yield rows[a], rows[b], False
    for a, b in sorted(explicit):
        yield rows[a], rows[b], True
