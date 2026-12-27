"""Автономный атлас. Расчёты и разметка получают только допущенные заметки."""

from collections import defaultdict
from html import escape as esc
from math import cos, radians

from atlas import site_link
from dating import STYLES, period
from generations import table
from geography import history
from journeys import CAUSE, KINDS, ROLES, analyze, visible
from settlement import keyed
from workspace import safe

TITLES = (
    "География рода",
    "Родовые селения",
    "Откуда пришли наши предки",
    "Переселенцы Российской империи",
    "В поисках заработка",
    "Из деревни в город",
    "Война, эвакуация и разлука",
    "Ссылки и вынужденные переселения",
    "Родственники за границей",
    "Утраченные ветви семьи",
    "Возвращение на родину",
    "География семьи по поколениям",
)
PARTS = dict(zip(KINDS, [2, 3, 4, 5, 6, 7, 8, 10], strict=True))
COLORS = {"forced": "#9d3924", "voluntary": "#165c52", "unknown": "#58566a"}


def link(r):
    return f'<a href="#road-{r}">{r}</a>'


def evidence(book, r):
    sign = "" if r["category"] == "record" else " (?)"
    return f"{book.badge(r)}{esc(r['text'])}{sign}<small>{esc(r['locator'])}　{book.refs(r)}</small>{book.verification(r)}"


def attrs(row, first, last):
    return f'data-road="{row["id"]}" data-first="{first}" data-last="{last}"'


def scheme(sites, marks, paths):
    geo = [s for s in sites.values() if "lat" in s]
    if not geo:
        return "<p>Для схемы пока нет координат. См. записи ниже.</p>"
    # Разрез долгот по наибольшему свободному промежутку сохраняет
    # соседство пунктов по разные стороны 180-го меридиана.
    lons = sorted(s["lon"] for s in geo)
    cut = max(
        zip(lons, lons[1:] + [lons[0] + 360]), key=lambda pair: pair[1] - pair[0]
    )[1]
    xs = [(x["lon"] - cut) % 360 for x in geo]
    ys = [x["lat"] for x in geo]
    mid = (max(ys) + min(ys)) / 2
    aspect = max(0.01, cos(radians(mid)))
    scale = min(
        810 / max(0.01, (max(xs) - min(xs)) * aspect),
        260 / max(0.01, max(ys) - min(ys)),
    )
    coords = {
        s["id"]: (
            480 + (x - (min(xs) + max(xs)) / 2) * aspect * scale,
            180 - (y - mid) * scale,
        )
        for s, x, y in zip(geo, xs, ys)
    }
    out = [
        '<div class="road-map"><svg viewBox="0 0 960 360" role="img" aria-label="Схема связей между местами. Номера раскрыты в таблице"><defs><pattern id="graticule" width="60" height="60" patternUnits="userSpaceOnUse"><path d="M60 0H0V60" fill="none" stroke="#d4c8ae"/></pattern><marker id="roadArrow" markerWidth="6" markerHeight="6" refX="4" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#573722"/></marker></defs><rect width="960" height="360" fill="url(#graticule)"/><text x="912" y="30" font-size="17">С ↑</text>'
    ]
    offsets = defaultdict(int)
    for m in paths:
        a, b = [marks[m[k]]["place"] for k in ("a", "b")]
        if a not in coords or b not in coords:
            continue
        x, y = coords[a]
        u, v = coords[b]
        # Встречные направления идут по разным сторонам хорды.
        bend = min(0.32, 0.065 + offsets[(a, b)] * 0.075)
        offsets[(a, b)] += 1
        cx, cy = (x + u) / 2 + (v - y) * bend, (y + v) / 2 - (u - x) * bend
        cx = min(932, max(28, cx))
        cy = min(330, max(30, cy))
        dash = ' stroke-dasharray="10 7"' if m["category"] != "record" else ""
        out.append(
            f'<a href="#road-{m["id"]}" data-path="{m["id"]}"><title>{esc(m["text"])}</title><path fill="none" stroke="{COLORS[m["cause"]]}" stroke-width="4"{dash} d="M{x} {y} L{cx} {cy} L{u} {v}" marker-mid="url(#roadArrow)"/></a>'
        )
    for i, k in enumerate(sites, 1):
        if k not in coords:
            continue
        x, y = coords[k]
        out.append(
            f'<a data-stop="{k}" href="#place-{k}"><title>{esc(sites[k]["name"])}</title><circle cx="{x}" cy="{y}" r="18" fill="#213d38" stroke="#f9e9ba" stroke-width="3"/><text x="{x}" y="{y + 6}" text-anchor="middle" fill="white" font-size="17">{i}</text></a>'
        )
    return (
        "".join(out)
        + "</svg><small>По своей воле — зелёный, вынужденно — терракотовый, причина неизвестна — серый. Пунктиром показаны версии. Точки могут совпадать. Схема не восстанавливает дорогу, расстояния даны по прямой.</small></div>"
    )


def controls(book, marks, paths):
    def select(label, name, options):
        opts = "".join(
            f'<option value="{esc(str(k))}">{esc(str(v))}</option>' for k, v in options
        )
        return f'<label>{label}<select name="{name}"><option value="">Все</option>{opts}</select></label>'

    pp = sorted({r["person"] for r in marks})
    gen = sorted({r["generation"] for r in marks if "generation" in r})
    lo = min(period(r).first.year for r in marks)
    hi = max(period(r).last.year for r in marks)
    return (
        '<form class="screen road-controls">'
        + select("Человек", "person", [(k, book.people[k]["name"]) for k in pp])
        + select(
            "Ветвь",
            "branch",
            [
                (" ".join(b["people"]), b["name"])
                for b in book.study.raw.get("branches", [])
            ],
        )
        + select("Поколение", "gen", [(g, g) for g in gen])
        + select(
            "След или путь",
            "kind",
            [
                (k, v)
                for k, v in {**ROLES, **KINDS}.items()
                if any(r.get("kind", r.get("role")) == k for r in marks + paths)
            ],
        )
        + select(
            "Статус", "status", [("record", "Документ"), ("other", "Требует проверки")]
        )
        + select("Обстоятельства", "cause", CAUSE.items())
        + f'<label>До года <input type="range" name="until" min="{lo}" max="{hi}" value="{hi}"></label><output aria-live="polite"></output><button type="reset">Сбросить</button></form>'
    )


def add(book, image):
    if not book.journal or book.abridged:
        return
    data = visible(book.journal)
    if not any(data.values()):
        return
    marks = keyed(data["marks"])
    report = analyze(data, book, existing=False)
    paths = report["moves"]
    sites = {r["place"]: book.study.places[r["place"]] for r in marks.values()}
    groups = [[] for _ in TITLES]
    generations = defaultdict(list)

    def place(k):
        return site_link(book.study, k)

    def label(k):
        return link(k) + " · " + place(marks[k]["place"])

    if marks:
        groups[0].extend(
            [controls(book, data["marks"], paths), scheme(sites, marks, paths)]
        )
        groups[0].append(
            '<div class="road-key">'
            + "".join(
                f"<span>{i} · {place(k)}</span>"
                for i, k in enumerate(sites, 1)
                if "lat" in sites[k]
            )
            + "</div>"
        )
    for r in data["maps"]:
        src = image(safe(book.base, "media/" + r["file"]))
        groups[0].append(
            f'<figure><img class="road-plate" src="{src}" alt="{esc(r["text"])}"><figcaption>{r["year"]} · {evidence(book, r)}<small>{esc(r["rights"])}</small></figcaption></figure>'
        )
    groups[1].append(
        table(
            ["№ · Место", "Название в документах эпохи", "Точность"],
            [
                [
                    f"{i} · {place(k)}",
                    "<br>".join(
                        f"{era['from']}–{era['to']} · {esc(era['name'])} {book.refs(era)}"
                        for era in s.get("history", [])
                    )
                    or "—",
                    esc(s.get("precision", "Нет координат")) + " " + book.refs(s),
                ]
                for i, (k, s) in enumerate(sites.items(), 1)
            ],
        )
    )
    for r in sorted(marks.values(), key=lambda r: period(r).first):
        span = period(r)
        gen = r.get("generation", "")
        generations[gen].append(r)
        loc = r["place"]
        names = {e["name"] for e in history(sites[loc], span.first.year)} - {
            sites[loc]["name"]
        }
        then = " · " + esc(", ".join(sorted(names))) if names else ""
        style = STYLES[r["calendar"]] if "calendar" in r else ""
        sign = (
            "личное присутствие" if r.get("presence") else "без отметки о присутствии"
        )
        groups[1].append(
            f'<div class="road-entry" id="road-{r["id"]}" {attrs(r, span.first.year, span.last.year)} data-person="{r["person"]}" data-gen="{gen}" data-kind="{r["role"]}" data-status="{r["category"]}" data-site="{loc}"><b>{r["id"]} · {esc(r["date"])} {style}</b>　{book.person(r["person"])} · {place(loc)}{then}<small>{ROLES[r["role"]]} · {sign}</small>{evidence(book, r)}</div>'
        )
    for m in paths:
        a, b = m["a"], m["b"]
        km = f" · ≈ {m['km']} км" if m["km"] is not None else ""
        first, last = m["from"][:4], m["to"][:4]
        dates = first if first == last else f"{first}–{last}"
        groups[PARTS[m["kind"]]].append(
            f'<div class="road-entry road-trip" id="road-{m["id"]}" {attrs(m, first, last)} data-person="{m["person"]}" data-ends="{a} {b}" data-gen="{marks[a].get("generation", "")}" data-kind="{m["kind"]}" data-status="{m["category"]}" data-cause="{m["cause"]}"><b>{dates}</b>　{book.person(m["person"])} · {CAUSE[m["cause"]]}<br>{label(a)} → {label(b)}{km}<br>{evidence(book, m)}</div>'
        )
    for r in report["gaps"]:
        steps = "".join(
            f"<li>{esc(k)} (?) · {esc(v)}</li>" for k, v in r["options"].items()
        )
        last = " ".join(map(link, r["last"])) or "не установлены"
        groups[9].append(
            f'<div class="road-gap">{book.person(r["person"])} · {label(r["anchor"])}<br>{evidence(book, r)}<small>Последние личные отметки · {last}</small><ul>{steps}</ul></div>'
        )
    for r in report["issues"]:
        groups[9].append(
            f'<p class="caution">{label(r["a"])} · {label(r["b"])} · {r["reason"]} (?) · {r["check"]}</p>'
        )
    for gen, rows in sorted(generations.items(), key=lambda x: (x[0] == "", x[0])):
        personal = {
            r["place"] for r in rows if r.get("presence") and r["category"] == "record"
        }
        title = f"Поколение {gen}" if gen != "" else "Поколение не указано"
        groups[11].append(
            f'<div class="road-entry"><b>{title}</b> · мест личного присутствия по документам — {len(personal)}<meter min="0" max="{len(sites)}" value="{len(personal)}"></meter>'
            + "　".join(label(r["id"]) for r in rows)
            + "</div>"
        )
    blocks = [
        f'<article class="long road-part"><h3>{i:02} · {title}</h3>{"".join(parts)}</article>'
        for i, (title, parts) in enumerate(zip(TITLES, groups), 1)
        if any(parts)
    ]
    book.chapter("roads", "Дорогами предков", blocks)
