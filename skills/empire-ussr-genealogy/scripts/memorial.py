"""Судьбы поколений. Фильтры меняют только экранную копию главы."""

from html import escape

import tracing
from chapters import atlas, chunks, table
from evidence import CATEGORIES
from fates import FIELDS, LABELS, TERMS, layer, personal
from units import key


def target(row):
    return "trace-" + row["id"]


def link(row):
    label = escape(row.get("at", "Без даты")) + " · " + LABELS[row["kind"]]
    return f'<a href="#{target(row)}">{label}</a>'


def options(key, title, choices):
    items = "".join(
        f'<option value="{escape(k)}">{escape(v)}</option>' for k, v in choices.items()
    )
    return f'<label>{title}<select id="fate-{key}"><option value="">Все</option>{items}</select></label>'


def controls(book, rows):
    selectors = [
        options(
            "person", "Человек", {k: book.people[k]["name"] for k in book.fates.people}
        ),
        options(
            "period",
            "Война или период",
            {r["period"]: r["period"] for r in rows if "period" in r},
        ),
        options("layer", "Раздел", {layer(r["kind"]): layer(r["kind"]) for r in rows}),
        options(
            "proof",
            "Основание",
            {r["category"]: CATEGORIES[r["category"]] for r in rows},
        ),
        options(
            "scope",
            "На карте",
            {
                "person": "Личное присутствие",
                "unit": "Путь части",
                "other": "Прочие упоминания",
            },
        ),
    ]
    return (
        '<div class="maptools screen" id="fate-controls">'
        + "".join(selectors)
        + '<button type="button">Сбросить</button><output aria-live="polite"></output></div>'
    )


def diagram(book, rows):
    sites = {r["place"]: book.study.places[r["place"]] for r in rows if "place" in r}
    trips = []
    for r in rows:
        if "previous" in r:
            old = book.fates.events[r["previous"]]
            trips.append(
                {
                    "a": old["place"],
                    "b": r["place"],
                    "category": r["category"],
                    "text": LABELS[r["kind"]],
                    "start": old["id"],
                    "end": r["id"],
                }
            )
    charts = atlas(sites, trips, prefix="fate-")
    if not charts:
        return []
    return [
        '<p class="route-key">Сплошная стрелка соединяет личные свидетельства, пунктирная показывает путь части. Линии передают последовательность мест. Точная дорога неизвестна. Упоминания без координат остаются в хронологии.</p>',
        *charts,
    ]


def event(book, r):
    # Копию снимка в разметке не создаём. В книге уже есть проверенный оригинал
    # с расшифровкой. На экране и при печати используем его же для миниатюры.
    kind = r["kind"]
    scope = "person" if personal(r) else "unit" if kind == "unit" else "other"
    attrs = {
        "person": r["person"],
        "period": r.get("period", ""),
        "layer": layer(kind),
        "proof": r["category"],
        "scope": scope,
        "site": r.get("place", ""),
    }
    attributes = " ".join(f'data-{k}="{escape(v)}"' for k, v in attrs.items())
    meta = [
        layer(kind),
        escape(r["period"]) if "period" in r else "",
        book.person(r["person"]),
    ]
    details = []
    if "recorded" in r:
        details.append("Документ от " + escape(r["recorded"]))
    if "place" in r:
        place = book.study.places[r["place"]]
        name = escape(place["name"])
        details.append(f'<a href="#place-{r["place"]}">{name}</a>')
    if personal(r):
        details.append("Личный след")
    elif kind == "unit":
        details.append("Присутствие человека не установлено")
    if "previous" in r:
        details.append("Предыдущая точка · " + link(book.fates.events[r["previous"]]))
    if "media" in r:
        details.append(f'<a href="#media{r["media"]}">Изображение и расшифровка</a>')
    # Служебные коды используются локально для сверки. В издания не выводим
    # номера персональных карт, удостоверений и следственных дел.
    details.extend(
        f"{FIELDS[k]} · {escape(v)}"
        for k, v in r.get("fields", {}).items()
        if k not in {"number", "case", "certificate"}
    )
    for code in ("unit", "rank", "camp", "hospital", "authority", "facility"):
        value = r.get("fields", {}).get(code)
        if value and key(value) in TERMS:
            details.append(
                f"Возможное чтение (?) · {escape(value)} — {escape(TERMS[key(value)])}"
            )
    for unit in book.fates.terms.get(r["id"], []):
        status = (
            "Выбор исследователя"
            if r.get("match") == unit["id"]
            else "Соответствие (?)"
        )
        desc = " · ".join(
            escape(unit[k]) for k in ("code", "name", "parent", "period") if k in unit
        )
        details.append(f"{status} · {desc} {book.refs(unit)}")
        if "previous" in unit:
            old = book.fates.formations[unit["previous"]]
            details.append(
                f"Ранее · {escape(old['name'])} · {escape(old['period'])} {book.refs(old)}"
            )
    note = book.fact(r)
    if "media" in r:
        n = r["media"]
        note += f'<a href="#media{n}" class="trace-picture" data-source="media{n}"></a>'

    return (
        f'<article class="trace" id="{target(r)}" {attributes}><small>{"　/　".join(x for x in meta if x)}</small>'
        f"<h3>{escape(r.get('at', 'Дата неизвестна'))}　{LABELS[kind]}</h3>{note}"
        f'<div class="requisites">{"".join("<span>" + v + "</span>" for v in details)}</div></article>'
    )


def dossier(book, pid, rows):
    study = book.fates

    def links(ids):
        return " · ".join(link(study.events[k]) for k in ids) or "Нет данных"

    last = links(study.last[pid])
    notes = []
    if any(personal(r) and not r.get("at") for r in rows):
        notes.append("Есть личное свидетельство без даты.")
    for r in rows:
        if r["kind"] in {
            "letter",
            "contact",
            "silence",
            "missing",
            "notice",
            "search",
            "death",
            "burial",
            "reburial",
        }:
            notes.append(link(r) + " " + book.refs(r))
    summary = f'<article data-dossier="{pid}" id="dossier-{pid}"><h3>{book.person(pid)}</h3><strong>Последний датированный личный след</strong><p>{last}</p>{"<br>".join(notes)}</article>'
    parts = [summary]
    gallery = [
        r
        for r in rows
        if r["kind"] in {"photo", "deed", "nomination", "award", "delivery"}
    ]
    if gallery:
        entries = "".join(
            f"<li>{link(r)} · {escape(r.get('fields', {}).get('award', LABELS[r['kind']]))} {book.refs(r)}</li>"
            for r in gallery
        )
        parts.append(
            f'<article data-dossier="{pid}"><small>{book.person(pid)}</small><h3>Галерея наград и военных фотографий</h3><ul>{entries}</ul></article>'
        )
    for t in study.theories[pid]:
        title = escape(t["title"]) + (
            " (?)" if t["state"] in {"paused", "open"} else ""
        )
        checked = book.refs({"refs": t["checked"]}) if "checked" in t else "Не указано"
        parts.append(
            f'<article data-dossier="{pid}" class="theory"><small>{book.person(pid)} · {tracing.STATES[t["state"]]}</small>'
            f"<h3>{title}</h3><p>{escape(t['reason'])} {book.refs(t)}</p>"
            f"<p>В пользу · {links(t['for'])}<br>Против · {links(t['against'])}<br>Проверены · {checked}</p>"
            f"<strong>Как проверить</strong> · {escape(t['next'])}</article>"
        )
    return parts


def add(book):
    study = book.fates
    if not study.people:
        return
    rows = [r for group in study.people.values() for r in group]
    blocks = []
    if rows:
        blocks = [controls(book, rows), *diagram(book, rows)]
        for pid, records in study.people.items():
            blocks.extend(event(book, r) for r in records)
        blocks.append('<p class="screen"><a href="#memorial">К фильтрам ↑</a></p>')
    blocks.append('<h3 class="fate-heading">Личные следы и версии</h3>')
    for pid, records in study.people.items():
        blocks.extend(dossier(book, pid, records))

    def comparison_link(k):
        row = study.events[k]
        return book.person(row["person"]) + "<br>" + link(row)

    def fields(keys):
        return ", ".join(FIELDS[k] for k in keys) or "—"

    for group in chunks(study.compare, 3):
        cells = []
        for pair in group:
            cells.append(
                [
                    comparison_link(pair["a"]) + "<hr>" + comparison_link(pair["b"]),
                    fields(pair["same"]),
                    fields(pair["different"]),
                    fields(pair["unknown"]),
                    ", ".join(pair["common"]) or "—",
                ]
            )
        blocks.append(
            "<article><h3>Сопоставление записей</h3>"
            + table(
                [
                    "События",
                    "Совпадают",
                    "Различаются",
                    "Не сравнить",
                    "Общее происхождение",
                ],
                cells,
            )
            + "</article>"
        )
    if study.notes:
        blocks.append(
            "<article><h3>Что требует сверки</h3>"
            + "".join(f"<p>{escape(s)}</p>" for s in study.notes)
            + "</article>"
        )
    book.chapter("memorial", "Судьбы поколений", blocks)
