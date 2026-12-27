"""Из разрешённой части реестра строим десять тематических разделов."""

from collections import defaultdict
from html import escape as esc

from atlas import site_link
from generations import table
from plates import read
from property_history import FEATURES, INHERIT, KINDS, LOSS, analyze, validate, visible
from settlement import keyed

TITLES = (
    "Сословия и общественное положение",
    "Земля предков",
    "Родовые дома и усадьбы",
    "Семейные предприятия",
    "Торговля и промыслы",
    "Крестьянское хозяйство",
    "Наследство и имущественные отношения",
    "Революция и судьба семейного имущества",
    "Колхозы и советская деревня",
    "Благосостояние семьи в разные эпохи",
)
SECTIONS = {
    "land": 1,
    "home": 2,
    "mill": 3,
    "enterprise": 3,
    "shop": 4,
    "farm": 5,
    "collective": 8,
}


def prepare(book, path, clean):
    data = read(path)
    validate(data, book, clean)
    book.economy = visible(data)
    objects = keyed(book.economy["objects"])
    for r in book.economy["events"]:
        obj = objects[r["object"]]
        for k in ("person", "recipient"):
            if k in r:
                book.assets_by_person[r[k]].append(
                    (obj["id"], obj["title"] + mark(obj))
                )


def mark(r):
    return " (?)" if r["category"] in {"lead", "conflict"} else ""


def link(key, label):
    return f'<a href="#{key}">{esc(label)}</a>'


def add(book):
    d = book.economy
    if not d or not any(d[k] for k in ("objects", "ranks", "surveys", "prices")):
        return
    report = analyze(d, book)
    groups = [[] for _ in TITLES]
    objects = keyed(d["objects"])
    events = keyed(d["events"])
    prices = keyed(d["prices"])
    measures = {r["event"]: r for r in report["measures"]}
    issues = defaultdict(list)
    for row in report["issues"]:
        issues[row["event"]].append(row["reason"])

    def asset(k):
        return link("asset-" + k, objects[k]["title"] + mark(objects[k]))

    def loc(r):
        parts = [esc(r["locator"]), book.refs(r)]
        if "press" in r:
            parts.append(link("press-" + r["press"], "Выписка ↗"))
        if "media" in r:
            parts.append(link("media" + str(r["media"]), "Иллюстрация ↗"))
        return "<small>" + "　".join(parts) + "</small>"

    def place(r):
        return site_link(book.study, r["place"])

    def name(r):
        return book.person(r["person"]) if "person" in r else "—"

    def event(k):
        return link("econ-" + k, k)

    def price(r):
        unit = {"рубль": "руб.", "копейка": "коп."}.get(r["unit"], r["unit"])
        return esc(r["label"]) + " · " + esc(str(r["amount"])) + " " + esc(unit)

    for r in sorted(d["ranks"], key=lambda x: (x["person"], x["year"])):
        authority = " · " + esc(r["authority"]) if r.get("authority") else ""
        groups[0].append(
            f"<p>{name(r)} · {r['year']} · {place(r)}<br>{book.badge(r)} «{esc(r['literal'])}»{mark(r)}{authority} · {esc(r['text'])} {loc(r)}{book.verification(r)}</p>"
        )
    for change in report["rank_changes"]:
        groups[0].append(
            f'<p class="caution">{name(change)} · {change["year"]} · {esc(change["check"])}</p>'
        )
    timeline = defaultdict(list)
    for row in report["timeline"]:
        timeline[row["object"]].append(events[row["event"]])
    for k, o in objects.items():
        rows = timeline[k]
        actors = " ".join(
            dict.fromkeys(r[x] for r in rows for x in ("person", "recipient") if x in r)
        )
        lines = [
            f'<div id="asset-{k}" class="property" data-owners="{actors}"><h4>{esc(o["title"])}{mark(o)}</h4>{book.badge(o)} {KINDS[o["kind"]]} · {place(o)} {loc(o)}{book.verification(o)}'
        ]
        features = [
            label.capitalize() + " · " + esc(o[field])
            for field, label in FEATURES.items()
            if field in o
        ]
        if features:
            lines.append("<br><small>" + "　".join(features) + "</small>")
        for r in rows:
            code = r["id"]
            actor = (
                name(r) + (" · " + esc(r["role"]) if r["role"] != "упоминание" else "")
                if "person" in r
                else ""
            )
            if "recipient" in r:
                actor += " · получатель по тексту · " + book.person(r["recipient"])
            body = esc(r["text"]) + mark(r)
            if r.get("successor"):
                body += " · Правопреемник по записи · " + asset(r["successor"])
            if r.get("basis"):
                body += " · " + esc(r["basis"])
            if code in measures:
                q = measures[code]
                approx = q["result"]
                if q["dimension"] == "площадь":
                    from decimal import Decimal

                    approx = (
                        str(round(Decimal(approx) / 10000, 3)).replace(".", ",") + " га"
                    )
                else:
                    approx = approx.replace(".", ",") + " " + q["base"]
                body += f" · {esc(q['unit'])} × {esc(q['amount'])} ≈ {approx}"
            check = "".join(
                f'<small class="caution">Проверить · {esc(x)}</small>'
                for x in issues[code]
            )
            lines.append(
                f'<div class="deed" id="econ-{code}"><b>{r["year"]}　{esc(r["action"])}</b> · {esc(r["stage"])} · {code}<br>{book.badge(r)} {actor}<br>{body} {loc(r)}{check}</div>'
            )
            if r["action"] in LOSS or r["action"] in INHERIT:
                groups[7 if r["action"] in LOSS else 6].append(
                    f"<p>{asset(k)} · {r['year']} · {esc(r['action'])}{mark(r)} · {esc(r['stage'])} · {event(code)}</p>"
                )
        groups[SECTIONS[o["kind"]]].append("".join(lines) + "</div>")
    for x in report["matches"]:
        a, b = x["a"], x["b"]
        groups[SECTIONS[objects[a]["kind"]]].append(
            f"<p>Один объект (?) · {asset(a)} и {asset(b)}<br>Совпадает · {', '.join(x['same'])}. Расхождения · {', '.join(x['different']) or 'пока не видны'}. {x['check']}.</p>"
        )
    if report["owners"]:
        groups[6].append(
            table(
                ["Объект", "Год", "Указанный в документе владелец", "Запись"],
                [
                    [
                        asset(r["object"]),
                        str(r["year"]),
                        name(r) + " · " + esc(r["role"]),
                        event(r["event"]),
                    ]
                    for r in report["owners"]
                ],
            )
        )
    for r in report["transfers"]:
        groups[6].append(
            f'<div class="passage"><div>{book.person(r["giver"])}</div><div>{r["year"]} · {esc(r["action"])} {event(r["event"])}<br>━━→<br>{asset(r["object"])} · {esc(r["share"])}</div><div>{book.person(r["recipient"])}</div></div>'
        )
    for r in report["kin"]:
        groups[6].append(
            f"<p>Родство для проверки (?) · {event(r['event'])}<br>«{esc(r['fragment'])}»</p>"
        )
    for s in d["surveys"]:
        groups[5].append(
            f"<p>{s['year']} · {place(s)} · {name(s)}<br>{esc(s['text'])} · {esc(s['scope'])} {loc(s)}</p>"
        )
        groups[9].append(
            f"<h4>{s['year']} · {place(s)} · двор {esc(s['target'])}</h4>{loc(s)}"
        )
        groups[9].append(
            table(
                [
                    "Показатель",
                    "Двор",
                    "Медиана",
                    "Ниже / равно¹",
                    "Значений / прочитано / всего",
                ],
                [
                    [
                        esc(x["metric"]) + " · " + esc(x["unit"]),
                        x["value"] or "—",
                        x["median"] or "—",
                        str(x["lower"]) + " / " + str(x["equal"])
                        if x["lower"] is not None
                        else "—",
                        f"{x['n']} / {x['read']} / {x['total']}",
                    ]
                    for x in report["comparisons"]
                    if x["batch"] == s["id"]
                ],
            )
        )
    if d["surveys"]:
        groups[9].append(
            "<p>¹ Среди остальных дворов с известным значением. Медиана включает исследуемый двор при наличии значения. Пропуск обозначен тире. По этой выборке нельзя присваивать семье социальную категорию.</p>"
        )
    for r in prices.values():
        groups[9].append(
            f"<p>{r['year']} · {place(r)} · {price(r)} · {esc(r['system'])} · {esc(r['scale'])}<br>{esc(r['text'])} {loc(r)}</p>"
        )
    for x in report["equivalents"]:
        a, b = prices[x["price"]], prices[x["base"]]
        groups[9].append(
            f'<p class="ratio">{price(a)} / {price(b)} ≈ <b>{x["ratio"]}</b> · {book.refs(a)} {book.refs(b)}</p>'
        )
    choices = "".join(
        f'<option value="{k}">{esc(book.people[k]["name"])}</option>'
        for k in book.assets_by_person
    )
    blocks = [
        "<p>История прав и пользования по отдельным документам. В промежутках судьба имущества может оставаться неизвестной.</p>",
        f'<label class="screen">Выделить объекты по человеку <select id="holder"><option value="">Все участники</option>{choices}</select></label>',
    ]
    for i, (title, parts) in enumerate(zip(TITLES, groups), 1):
        if parts:
            blocks.append(
                f'<article class="long estate-part" data-part="{i}"><h3>{i:02} · {title}</h3>{"".join(parts)}</article>'
            )
    book.chapter("economy", "Чем жили наши предки", blocks)
