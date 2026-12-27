"""Личные страницы собираются из тех же свидетельств, что и тематические главы."""

from collections import defaultdict
from html import escape
from pathlib import Path
from evidence import require
from journeys import visible, ROLES
from landscape import diagram

LABELS = {"portrait": "Портрет", "signature": "Подпись"}
GROUPS = (
    "Биография",
    "Проживание",
    "Учёба",
    "Работа",
    "Служба",
    "Награды",
    "Семья",
    "Документы",
    "Другие сведения",
)


def collect(book):
    """Берём только явные перемещения. Две соседние записи не означают переезд."""
    records = defaultdict(list)
    moves = defaultdict(list)
    for person, events in book.study.events.items():
        for span, row in sorted(events, key=lambda pair: pair[0].first):
            records[person].append(row)
    for row in book.study.raw.get("routes", []):
        moves[row["person"]].append(row)
    if book.journal:
        data = visible(book.journal)
        marks = {row["id"]: row for row in data["marks"]}
        for m in marks.values():
            records[m["person"]].append(dict(m, kind=ROLES[m["role"]]))
        for row in data["moves"]:
            if row["a"] in marks and row["b"] in marks:
                a, b = marks[row["a"]], marks[row["b"]]
                moves[a["person"]].append(dict(row, a=a["place"], b=b["place"]))
    return records, moves


def verify(book):
    for person in book.people.values():
        for item in person.get("profile", []):
            require(item["section"] in GROUPS, "Проверьте раздел биографии")
            book.audit.fact(item)
            book.refs(item)
            book.study.clean(item["text"])
    for row in book.d["media"]:
        if "feature" not in row:
            continue
        require(
            row["feature"] in LABELS
            and len(row.get("people", [])) == 1
            and row.get("cleared") is True
            and row.get("identified") is True
            and row.get("category") == "record",
            "Личный снимок требует проверки документа и владельца",
        )
        book.audit.fact(row)
        from book import PICTURES

        require(Path(row["file"]).suffix.lower() in PICTURES, "Нужен снимок документа")


def gallery(book, pid):
    # Один и тот же снимок встраивается один раз в галерее. В биографию
    # браузер помещает копию перед печатью, не загружая её из сети.
    from book import text

    panels = []
    for i, row in enumerate(book.d["media"]):
        if pid not in row.get("people", []) or not row.get("feature"):
            continue
        title = text(row["title"])
        label = LABELS[row["feature"]]
        panels.append(
            f'<figure class="mr-facsimile"><small>{label}</small><div data-preview="media{i}"></div><figcaption><a href="#media{i}">{title} ↗</a> {book.refs(row)}</figcaption></figure>'
        )
    return '<div class="mr-photos">' + "".join(panels) + "</div>" if panels else ""


def geography(book, people, scope):
    records, moves = book.profile_rows
    sites = book.study.places
    keys = {}
    pairs = []
    for who in people:
        for item in records[who]:
            if "place" in item:
                keys[item["place"]] = None
        for row in moves[who]:
            if row.get("category") != "record":
                continue
            for k in ("a", "b"):
                keys[row[k]] = None
            pairs.append((row["a"], row["b"]))
    mapped = {k: sites[k] for k in keys if "lat" in sites[k]}
    return diagram(mapped, pairs, scope)


def details(book, pid):
    if book.abridged:
        return ""
    from book import text

    out = []

    def heading(title):
        out.append(f"<h4>{title}</h4>")

    for section in GROUPS:
        rows = [
            r for r in book.people[pid].get("profile", []) if r["section"] == section
        ]
        if rows:
            heading(section)
            out.extend(book.fact(r) for r in rows)
    records, moves = book.profile_rows

    def name(key):
        row = book.study.places[key]
        return f'<a href="#place-{key}">{text(row["name"])}</a>'

    if records[pid] or moves[pid]:
        heading("События и места")
        for row in records[pid]:
            loc = " · " + name(row["place"]) if row.get("place") else ""
            out.append(
                f'<div class="mr-event"><b>{text(str(row.get("date") or row.get("from") or "Без даты"))}</b><div>{text(row.get("kind", "Упоминание"))}{loc}{book.fact(row)}</div></div>'
            )
        if moves[pid]:
            heading("Перемещения")
        for r in moves[pid]:
            years = "–".join(dict.fromkeys(str(r[k]) for k in ("from", "to") if k in r))
            out.append(
                f'<div class="mr-event"><b>{escape(years)}</b><div>{name(r["a"])} → {name(r["b"])}{book.fact(r)}</div></div>'
            )
        out.append(geography(book, [pid], "mr-site-" + pid))
    return "".join(out)


def overview(book):
    if book.abridged:
        return
    world = geography(book, book.order, "mr-world")
    if world:
        links = "　".join(
            book.person(k)
            for k in book.order
            if any(r.get("place") for r in book.profile_rows[0][k])
            or book.profile_rows[1][k]
        )
        book.chapter("mr-world", "География семьи", [world, f"<p>{links}</p>"])
