"""Исторические названия и перемещения для двух автономных изданий."""

import json
from collections import defaultdict
from html import escape

from dating import period
from geography import distance
from holdings import ACCESS, IMAGES, PRIORITY, guide, signature


def routes_svg(routes, places, group, lat, lon, scale, aspect, page, prefix=""):
    def point(p):
        return (480 + (p["lon"] - lon) * scale * aspect, 174 - (p["lat"] - lat) * scale)

    paths = []
    for i, row in enumerate(routes):
        a, b = places[row["a"]], places[row["b"]]
        if a not in group or "lat" not in b:
            continue
        x, y = point(a)
        u, v = point(b)
        style = "confirmed" if row["category"] == "record" else "possible"
        midx, midy = (x + u) / 2, (y + v) / 2
        # Стрелка в середине линии остаётся видна, даже если край закрыт меткой места.
        marker = f"arrow{prefix}{page}"
        style_name = prefix + "journey"
        flags = (
            f'data-start="{row["start"]}" data-end="{row["end"]}"'
            if prefix
            else f'data-trip="{i}"'
        )
        paths.append(
            f'<path {flags} class="{style_name} {style}" d="M{x} {y}L{midx} {midy}L{u} {v}" marker-mid="url(#{marker})"><title>{escape(row["text"])}</title></path>'
        )
    if not paths:
        return ""
    return (
        f'<defs><marker id="{marker}" markerWidth="6" markerHeight="6" refX="3" refY="3" orient="auto"><polygon points="0,0 6,3 0,6" fill="#793313"/></marker></defs>'
        + "".join(paths)
    )


def controls(study):
    names = defaultdict(list)
    for pid, p in study.people.items():
        for name in (p["name"].split()[0], p.get("married")):
            if name:
                names[name].append(pid)
    events = []
    for e in study.raw.get("events", []):
        if not e.get("place"):
            continue
        span = period(e)
        events.append(
            {
                "id": e["id"],
                "site": e["place"],
                "a": span.first.year,
                "b": span.last.year,
                "people": [e["person"], *[r["person"] for r in e.get("roles", [])]],
                "kind": e.get("kind", "Упоминание"),
                "text": e["date"] + " · " + e["text"],
            }
        )

    def choices(k, all_label, groups):
        if not groups:
            return ""
        rows = "".join(
            f'<option value="{escape(" ".join(ids))}">{escape(label)}</option>'
            for label, ids in groups
        )
        return f'<label>{all_label}<select id="{k}"><option value="">Все</option>{rows}</select></label>'

    data = {
        "events": events,
        "sites": {
            k: {"name": v["name"], "history": v.get("history", [])}
            for k, v in study.places.items()
        },
        "routes": study.raw.get("routes", []),
    }
    return (
        '<div class="screen maptools" data-atlas="'
        + escape(json.dumps(data, ensure_ascii=False))
        + '">'
        '<label>Год <input id="map-year" type="number" min="1" max="9999" placeholder="Все годы"></label>'
        + choices("map-name", "Фамилия", sorted(names.items()))
        + choices(
            "map-branch",
            "Ветвь",
            [(r["name"], r["people"]) for r in study.raw.get("branches", [])],
        )
        + choices(
            "map-kind",
            "Событие",
            [(x, [x]) for x in sorted({e["kind"] for e in events})],
        )
        + '<button type="button" id="map-reset">Сбросить</button></div><div class="screen" id="map-list" aria-live="polite"></div>'
    )


def site_link(study, key):
    return f'<a href="#place-{key}">{escape(study.places[key]["name"])}</a>'


def years(row):
    start, end = row["from"], row["to"]
    return str(start) if start == end else f"{start}–{end}"


def trips(c):
    rows = c.study.raw.get("routes", [])
    if not rows:
        return []
    result = [
        '<p class="route-key">Сплошная линия · переезд по документу. Пунктир · версия (?). Стрелка показывает направление, расстояние указано по прямой.</p>'
    ]
    for i, r in enumerate(rows):
        km = distance(c.study.places[r["a"]], c.study.places[r["b"]])
        label = f" · ≈ {km:g} км" if km is not None else ""
        result.append(
            f'<article class="route-card" data-trip="{i}"><small>{years(r)}{label}</small><h3>{site_link(c.study, r["a"])} → {site_link(c.study, r["b"])}</h3>{c.person(r["person"])}{c.book.fact(r)}</article>'
        )
    return result


def heritage(c):
    blocks = []
    for key, site in c.study.places.items():
        details = site.get("details", [])
        parishes = [r for r in c.study.raw.get("parishes", []) if key in r["places"]]
        adjacent = [
            r for r in c.study.raw.get("connections", []) if key in {r["a"], r["b"]}
        ]
        if not (details or parishes or adjacent):
            continue
        lines = [
            f'<article class="village" id="home-{key}"><small>История поселения · {c.refs(site)}</small><h3>{site_link(c.study, key)}</h3>'
        ]
        for r in sorted(details, key=lambda r: r["from"]):
            label = years(r)
            lines.append(
                f'<div class="feature"><b>{label} · {escape(r["topic"])}</b>{c.book.fact(r)}'
            )
            if r.get("media"):
                i, m = next(
                    (i, m)
                    for i, m in enumerate(c.book.d["media"])
                    if m["file"] == r["media"]
                )
                lines.append(
                    f'<a href="#media{i}">К материалу · {escape(m["title"])}</a>'
                )
            lines.append("</div>")
        for r in parishes:
            line = " · ".join(
                escape(r[k])
                for k in ("name", "faith", "diocese", "temple", "copies")
                if r.get(k)
            )
            sites = " · ".join(site_link(c.study, p) for p in r["places"])
            lines.append(f"<p><b>{years(r)}</b> · {line}<br>{sites}　{c.source(r)}</p>")
        for r in adjacent:
            other = r["b"] if key == r["a"] else r["a"]
            km = distance(site, c.study.places[other])
            label = f" · ≈ {km:g} км" if km is not None else ""
            lines.append(
                f"<b>{site_link(c.study, other)}{label} · {years(r)}</b>"
                + c.book.fact(r)
            )
        for e in c.study.raw.get("events", []):
            if e.get("place") == key:
                people = [e["person"], *[r["person"] for r in e.get("roles", [])]]
                lines.append(
                    f'<p><a href="#event-{e["id"]}">{escape(e["date"])} · {escape(e.get("kind", "Упоминание"))}</a>　'
                    + " · ".join(c.person(p) for p in dict.fromkeys(people))
                    + "</p>"
                )
        blocks.append("".join(lines) + "</article>")
    return blocks


def repositories(c):
    blocks = []
    for archive in sorted(
        c.study.repositories.values(), key=lambda a: list(PRIORITY).index(a["priority"])
    ):
        key = archive["id"]
        sites = " · ".join(site_link(c.study, k) for k in archive["places"])
        fonds = " · ".join(escape(s) for s in archive.get("fonds", []))
        blocks.append(
            f'<article class="store" id="repo-{key}"><small>{PRIORITY[archive["priority"]]} приоритет · {ACCESS[archive["access"]]} · {years(archive)}</small><h3>{escape(archive["name"])}</h3>{sites}　{c.refs(archive)}<p>{escape(archive["why"])} {fonds}</p><p>Ищем · {escape(archive["expected"])}</p><p>Далее · {escape(archive["next"])}</p></article>'
        )
        for h in c.study.raw.get("holdings", []):
            if h["repository"] != key:
                continue
            notes = [
                f'<article class="case"><small><a href="#repo-{key}">{escape(archive["name"])}</a> · {escape(signature(h))}</small><h3>{escape(h["title"])}</h3>'
            ]
            if h.get("former"):
                notes.append(
                    "<p>Прежние шифры · " + ", ".join(map(escape, h["former"])) + "</p>"
                )
            notes.append(
                "<p>"
                + ", ".join(map(str, h["years"]))
                + " · "
                + ", ".join(map(escape, h["kinds"]))
                + " · "
                + ", ".join(site_link(c.study, k) for k in h["places"])
                + "</p>"
            )
            for item in [h, *h.get("copies", [])]:
                status = (
                    "Снимок открыт"
                    if item.get("opened")
                    else "Открытие не подтверждено"
                )
                notes.append(
                    f"<p>{escape(item.get('name', 'Опись'))} · {IMAGES[item['images']]} · {ACCESS[item['access']]} · {status}　{c.refs(item)}</p>"
                )
            blocks.append("".join(notes) + "</article>")
    seen = set()
    for t in c.study.raw.get("targets", []):
        key = (t["kind"], t["year"], t.get("estate", ""))
        if key in seen or t.get("status", "active") != "active":
            continue
        seen.add(key)
        data = guide(t["year"], t["kind"], t.get("estate", ""))
        blocks.append(
            f"<article><small>Варианты поиска · {t['year']}</small><h3>{escape(t['kind'])}</h3><p>{escape(data['era'])} {escape(data['estate'])}</p>"
            + "".join(
                f"<p><b>{escape(s)}</b> · {escape(reason)}</p>"
                for s, reason in data["alternatives"]
            )
            + "</article>"
        )
    return blocks
