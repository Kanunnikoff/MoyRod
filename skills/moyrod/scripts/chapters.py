"""Разделы исследования для автономной книги. Все переходы работают без сети."""

from html import escape
from math import cos, radians

from atlas import controls, heritage, repositories, routes_svg, trips
from atlas import years as era_label
from dating import STYLES, UNITS, birth_window, display, period
from research import HEADINGS, MATRIX

LABELS = dict(
    zip(
        HEADINGS,
        (
            "Название",
            "Приход",
            "Конфессия",
            "Волость",
            "Уезд или район",
            "Губерния",
            "Сельсовет",
            "Область",
            "Республика",
            "Страна",
            "Хранитель",
            "Примечание",
            "Стан",
            "Историческая территория",
            "Муниципалитет",
        ),
        strict=True,
    )
)


def when(row):
    raw = escape(row["date"])
    if "calendar" in row or "dual" in row:
        style = row.get("calendar", "gregorian")
        raw += " " + STYLES[style]
        if "dual" in row:
            raw += (
                " / "
                + escape(row["dual"])
                + " "
                + STYLES["gregorian" if style == "julian" else "julian"]
            )
        elif style == "julian":
            raw += " / " + display(period(row)) + " н. ст."
    return raw


def age_label(age):
    n = age["value"]
    unit = age.get("unit", "years")
    margin = age.get("tolerance", 0)
    label = UNITS[unit]
    if unit == "years" and not 11 <= n % 100 <= 14:
        if n % 10 == 1:
            label = "год"
        elif 2 <= n % 10 <= 4:
            label = "года"
    return f"{n} {label}" + (f" (±{margin})" if margin else "")


def table(headers, rows):
    return (
        '<div class="scroll"><table><thead><tr>'
        + "".join("<th>" + c + "</th>" for c in headers)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join("<td>" + c + "</td>" for c in row) + "</tr>"
            for row in rows
        )
        + "</tbody></table></div>"
    )


def join(values):
    return " · ".join(values) or "—"


def chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def atlas(places, routes=(), prefix=""):
    points = [r for r in places.values() if "lat" in r]
    if not points:
        return []

    # Сетка в градусах без внешних тайлов. Координаты нужны лишь для населённых
    # пунктов. Близкие точки разводим выносками, сохраняя истинную точку привязки.
    def axis(dim):
        vals = [r[dim] for r in points]
        return (min(vals) + max(vals)) / 2, max(vals) - min(vals)

    lat, dy = axis("lat")
    lon, dx = axis("lon")
    aspect = max(0.05, cos(radians(lat)))
    scale = min(730 / max(0.05, dx * aspect), 218 / max(0.05, dy))
    sections = []
    for page, group in enumerate(chunks(points, 8)):
        lines = []
        markers = []
        keys = []
        labels = []
        for i in range(-2, 3):
            x = 480 + i * 195
            y = 174 + i * 64
            lines.append(
                f'<path d="M{x} 18V330M58 {y}H918"/><text x="{x}" y="347">{lon + i * 195 / scale / aspect:.3f}°</text><text x="35" y="{y + 5}">{lat - i * 64 / scale:.3f}°</text>'
            )
        for n, r in enumerate(group, 1 + page * 8):
            x = 480 + (r["lon"] - lon) * scale * aspect
            y = 174 - (r["lat"] - lat) * scale
            # Выбираем ближайшую свободную позицию для подписи.
            u, v = min(
                (
                    (a, b)
                    for a in range(87, 901, 42)
                    for b in range(42, 314, 42)
                    if (a, b) not in labels
                ),
                key=lambda q: (q[0] - x) ** 2 + (q[1] - y) ** 2,
            )
            labels.append((u, v))
            k = r["id"]
            markers.append(
                f'<path d="M{x} {y}L{u} {v}"/><circle cx="{x}" cy="{y}" r="4"/><a href="#place-{k}" aria-label="{escape(r["name"])}"><circle cx="{u}" cy="{v}" r="17"/><text x="{u}" y="{v + 5}">{n}</text></a>'
            )
            keys.append(f'<a href="#place-{k}">{n}　{escape(r["name"])}</a>')
        sections.append(
            '<article class="diagram"><small>Карта населённых пунктов · географические координаты · север сверху</small>'
            + '<svg class="atlas" role="group" aria-label="Карта мест" viewBox="0 0 960 364"><g class="grid">'
            + "".join(lines)
            + "</g><g>"
            + routes_svg(routes, places, group, lat, lon, scale, aspect, page, prefix)
            + "".join(markers)
            + '</g></svg><div class="keys">'
            + "".join(keys)
            + "</div></article>"
        )
    return sections


class Chapters:
    def __init__(self, book):
        self.book = book
        self.study = book.study
        self.person = book.person
        self.refs = book.refs

    def source(self, row):
        return (
            ("(?) " if row.get("category") in {"lead", "conflict"} else "")
            + self.book.badge(row)
            + self.refs(row)
            + self.book.verification(row)
        )

    def location(self, row):
        if "place" not in row:
            return ""
        k = row["place"]
        return f' · <a href="#place-{k}">{escape(self.study.places[k]["name"])}</a>'

    def geography(self):
        blocks = atlas(self.study.places, self.study.raw.get("routes", []))
        if blocks:
            options = []
            for pid, seq in self.study.life.items():
                sites = list(
                    dict.fromkeys(
                        r["place"]
                        for _, r, _ in seq
                        if "place" in r and "lat" in self.study.places[r["place"]]
                    )
                )
                if sites:
                    options.append(
                        f'<option data-sites="{" ".join(sites)}" value="{pid}">{escape(self.book.people[pid]["name"])}</option>'
                    )
            if options:
                blocks.insert(
                    0,
                    '<label class="screen filter">Места упоминаний <select id="places-filter"><option value="">Все места</option>'
                    + "".join(options)
                    + "</select></label>",
                )
            blocks.insert(0, controls(self.study))
        blocks.extend(trips(self))
        for k, r in self.study.places.items():
            label = (
                f"{r['lat']}°, {r['lon']}° · {escape(r['precision'])}"
                if "lat" in r
                else "Координаты не установлены"
            )
            lines = [
                f'<article id="place-{k}"><small>{label}</small><h3>{escape(r["name"])}　{self.refs(r)}</h3>'
            ]
            if r.get("aliases"):
                lines.append(
                    "<p>Другие названия · " + join(map(escape, r["aliases"])) + "</p>"
                )
            if r.get("note"):
                lines.append("<p>" + escape(r["note"]) + "</p>")
            for era in sorted(r.get("history", []), key=lambda e: e["from"]):
                summary = join(
                    LABELS[f] + " — " + escape(era[f]) for f in HEADINGS if f in era
                )
                lines.append(
                    f"<p><b>{era_label(era)}</b>　{summary} {self.refs(era)}</p>"
                )
            links = [
                f'<a href="#event-{e["id"]}">{escape(e["date"])} · {escape(e["text"])}</a>'
                for e in self.study.raw.get("events", [])
                if e.get("place") == k
            ]
            blocks.append("".join(lines) + join(links or [""]) + "</article>")
        return blocks

    def timeline(self):
        blocks = []
        for pid, seq in self.study.life.items():
            lines = [f'<article id="life-{pid}"><h3>{self.person(pid)}</h3>']
            previous = None
            for _, row, label in seq:
                if label:
                    result = escape(label)
                    if "id" in row:
                        result += (
                            f' · <a href="#event-{row["id"]}">к событию {row["id"]}</a>'
                        )
                    lines.append(
                        f'<p class="brief">{when(row)} · {result}{self.location(row)}　{self.source(row)}</p>'
                    )
                    continue
                site = row.get("place")
                move = (
                    " · другое место записи"
                    if site and previous and site != previous
                    else ""
                )
                previous = site or previous
                roles = join(
                    escape(r["role"]) + " — " + self.person(r["person"])
                    for r in row.get("roles", [])
                )
                lines.append(
                    f'<div class="observation" id="event-{row["id"]}"><small>{row["id"]} · {when(row)}{self.location(row)}{move}</small>'
                    f"<p>{escape(row['text'])}　{self.source(row)}</p>"
                    + (f"<p>{roles}</p>" if row.get("roles") else "")
                    + "</div>"
                )
            for note in self.study.notes[pid]:
                lines.append(f'<p class="caution">{escape(note)}</p>')
            blocks.append("".join(lines) + "</article>")
        return blocks

    def ages(self):
        blocks = []
        for pid, rows in self.study.windows.items():
            evidence = []
            for span, row, age in sorted(rows, key=lambda x: x[0].first):
                evidence.append(
                    [
                        when(row),
                        age_label(age),
                        display(span),
                        self.source(row),
                    ]
                )
            span = self.study.birth(pid)
            result = (
                display(span)
                if span
                else "Общего интервала нет. Сверить первоисточники."
            )
            blocks.append(
                f"<article><h3>{self.person(pid)}</h3>"
                + table(
                    [
                        "Наблюдение",
                        "Возраст",
                        "Интервал рождения · н. ст.",
                        "Основание",
                    ],
                    evidence,
                )
                + f"<p>Пересечение с данными карточки · {result} (?)</p></article>"
            )
        return blocks

    def names(self):
        blocks = []
        for pid, rows in self.study.names.originals.items():
            p = self.book.people[pid]
            lines = [f"<article><h3>{self.person(pid)}</h3>"]
            for row in rows:
                lines.append(f"<p>«{escape(row['text'])}»　{self.source(row)}</p>")
            queries = self.study.names.queries(p)
            if queries:
                lines.append(
                    "<small>Дополнительные поисковые формы · "
                    + join(escape(x) for x in queries)
                    + "</small>"
                )
            blocks.append("".join(lines) + "</article>")
        return blocks

    def households(self):
        blocks = []
        for key, series in self.study.homes.items():
            previous = {}
            last = None
            for span, row, members in series:
                lines = []
                changes = []
                if last:
                    if last["number"] != row["number"]:
                        changes.append("Изменился номер двора")
                    for pid in sorted(set(previous) - set(members)):
                        changes.append(
                            "Без записи в текущем списке · " + self.person(pid)
                        )
                    for pid in sorted(set(members) - set(previous)):
                        changes.append(
                            "Впервые в этой паре списков · " + self.person(pid)
                        )
                for pid, m in members.items():
                    age = m.get("age")
                    age_text = age_label(age) if age else "—"
                    lines.append(
                        [
                            self.person(pid),
                            escape(m["name"]),
                            escape(m.get("role", "—")),
                            age_text,
                        ]
                    )
                    old = previous.get(pid)
                    if old:
                        if old["name"] != m["name"]:
                            changes.append("Другое написание · " + self.person(pid))
                        if age and old.get("age"):
                            a, b = (
                                birth_window(last, old["age"]),
                                birth_window(row, age),
                            )
                            if a.last < b.first or b.last < a.first:
                                changes.append(
                                    "Возраст расходится · " + self.person(pid)
                                )
                blocks.append(
                    f"<article><small>Серия {key} · {when(row)}{self.location(row)}</small><h3>Двор {escape(row['number'])}　{self.source(row)}</h3>"
                    + table(["Карточка", "Как записано", "Роль", "Возраст"], lines)
                    + ("".join(f"<div>• {line}</div>" for line in changes))
                    + "</article>"
                )
                previous, last = members, row
        return blocks

    def network(self):
        blocks = []
        for pid, neighbors in self.study.network.items():
            if len(neighbors) < 2 and not any(
                role != "Основное лицо записи"
                for items in neighbors.values()
                for role, _ in items
            ):
                continue
            for group in chunks(list(neighbors.items()), 6):
                nodes = []
                edges = []
                details = []
                for i, (other, items) in enumerate(group):
                    x = 730 if i % 2 else 158
                    y = 160 + (i // 2 - (len(group) - 1) // 2 / 2) * 100
                    name = escape(self.book.people[other]["name"].split()[0][:16])
                    edges.append(f'<path d="M450 160L{x} {y}"/>')
                    nodes.append(
                        f'<a href="#contact-{pid}-{other}"><rect x="{x - 128}" y="{y - 33}" width="256" height="66" rx="14"/>'
                        f'<text x="{x}" y="{y - 3}">{name}</text><text x="{x}" y="{y + 19}">{other} · записей {len({r["id"] for _, r in items})}</text></a>'
                    )
                    refs = join(
                        f'<a href="#event-{r["id"]}">{escape(r["date"])} · {escape(role)}</a> {self.refs(r)}'
                        for role, r in items
                    )
                    details.append(
                        f'<p id="contact-{pid}-{other}">{self.person(other)}　{refs}</p>'
                    )
                blocks.append(
                    f'<article class="diagram"><h3>{self.person(pid)}</h3><small>Совместные упоминания · выберите участника для просмотра записей</small>'
                    + '<svg class="fan" viewBox="0 0 900 320" aria-label="Окружение" role="group">'
                    + "".join(edges + nodes)
                    + f'<a href="#person-{pid}"><circle cx="450" cy="160" r="69"/><text x="450" y="166">{pid}</text></a></svg>'
                    + "".join(details)
                    + "</article>"
                )
        return blocks

    def year(self, pid):
        p = self.book.people[pid]
        return escape(p.get("born", "—")) + (
            " (?)" if "born" in p.get("uncertain", []) else ""
        )

    def shared(self, a, b):
        descriptions = []
        for key, values in self.study.traits[a].items():
            for value in sorted(values & self.study.traits[b].get(key, set())):
                if key in {"родители", "супруги", "дети", "соседи", "окружение"}:
                    label = self.person(value)
                elif key == "место":
                    label = self.location({"place": value})[3:]
                elif key == "двор":
                    site, stamp, number = value
                    label = (
                        self.location({"place": site})[3:]
                        + f" · {stamp.year} · № {escape(number)}"
                    )
                else:
                    label = escape(value)
                descriptions.append(key + " — " + label)
        return "<p>" + join(descriptions) + "</p>" if descriptions else ""

    def comparisons(self):
        blocks = []
        for pair in self.study.pairs:
            a, b = pair["a"], pair["b"]
            blocks.append(
                f"<article><small>Проверка тождества · {a} и {b} · карточки раздельны</small>"
                f"<h3>{self.person(a)}　/　{self.person(b)}</h3>"
                f"<p>Рождение по карточкам · {self.year(a)} / {self.year(b)}</p>"
                + table(
                    ["Признаки", "Наблюдения"],
                    [
                        [title, join(pair[k])]
                        for k, title in (
                            ("matches", "Совместимы"),
                            ("issues", "Расходятся"),
                            ("missing", "Мало данных"),
                        )
                    ],
                )
                + self.shared(a, b)
                + f"<p>{escape(pair['next'])}　{self.refs(pair)}</p></article>"
            )
        return blocks

    def tasks(self):
        def sentence(value):
            return escape(value) + ("" if value.endswith((".", "!", "?", "…")) else ".")

        return [
            f'<article class="task"><small>{r["priority"]} · {r["why"]}</small><h3>{self.person(r["person"])}</h3>'
            f"<p>{sentence(r['text'])} {escape(r['step'])}　{self.refs(r)}</p></article>"
            for r in self.study.tasks
        ]

    def survey(self):
        blocks = []
        for site, entries in self.study.matrix.items():
            kinds = list(dict.fromkeys(kind for _, kind in entries))
            years = sorted({year for year, _ in entries})
            for columns in chunks(kinds, 5):
                cells = []
                notes = []
                for year in years:
                    line = [str(year)]
                    for kind in columns:
                        value = entries.get((year, kind))
                        if not value:
                            line.append("—")
                            continue
                        status, r = value
                        refs = self.refs(r) if r.get("refs") else ""
                        line.append(
                            f'<span class="cell {status}">{MATRIX[status]}</span> {refs}'
                        )
                        if r.get("scope"):
                            notes.append(
                                f"<p>{year} · {escape(kind)} · {escape(r['scope'])} {refs}</p>"
                            )
                    cells.append(line)
                blocks.append(
                    f'<article class="survey"><h3>{self.location({"place": site})[3:]}</h3>'
                    + table(["Год", *map(escape, columns)], cells)
                    + "<small>Прочерк · вне плана. Полнота относится только к указанным границам.</small>"
                    + "".join(notes)
                    + "</article>"
                )
        return blocks

    def add(self):
        for key, title, make in (
            ("timeline", "Хронология семьи", self.timeline),
            ("geography", "География семьи", self.geography),
            ("heritage", "Родные места", lambda: heritage(self)),
            ("repositories", "Где искать документы", lambda: repositories(self)),
            ("households", "История дворов", self.households),
            ("ages", "Когда родились", self.ages),
            ("neighbors", "Окружение", self.network),
            ("names", "Имена в документах", self.names),
            ("matches", "Сопоставление людей", self.comparisons),
            ("tasks", "Что проверить дальше", self.tasks),
            ("survey", "Изученность источников", self.survey),
        ):
            self.book.chapter(key, title, make())
