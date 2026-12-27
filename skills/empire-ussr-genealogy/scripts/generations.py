"""Исследовательская глава. В неё попадают только явно выбранные наблюдения."""

from collections import defaultdict
from html import escape as esc

from plates import read
from settlement import (
    ACCESS,
    KINDS,
    LISTS,
    ROLES,
    STATES,
    analyze,
    validate,
    visible,
)

TITLES = [
    "История фамилий",
    "Семейные дворы",
    "Ревизские сказки",
    "Приходская жизнь",
    "Духовное родство",
    "Женские линии",
    "Переселения",
    "Недостающие поколения",
    "Изученность источников",
]


def prepare(book, path, clean):
    data = read(path)
    validate(data, book.people, clean)
    book.population = visible(data)
    for r in book.population["records"]:
        for m in r["members"]:
            if m.get("person"):
                book.mentions[m["person"]].append(r["id"])


def table(labels, rows):
    head = "".join(f"<th>{c}</th>" for c in labels)
    body = "".join(
        "<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in rows
    )
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'
        if body
        else ""
    )


def source(r):
    return f'<a href="#vsrc-{r["ref"]}">[{r["ref"]}]</a>'


def refs(ids):
    return " · ".join(
        f'<a href="#vrow-{code}">{code}</a>' for code in dict.fromkeys(ids)
    )


def span(pair):
    return "–".join(str(n) for n in pair)


def label(row):
    return esc(row.get("literal", ROLES[row["role"]]))


def entry(book, r):
    lines = []
    for m in r["members"]:
        name = esc(m["name"])
        if m.get("person"):
            name += " ↗ " + book.person(m["person"])
        if "age" in m:
            a = m["age"]
            name += (
                f" · {a['value']} "
                + {"years": "л.", "months": "мес.", "weeks": "нед.", "days": "дн."}[
                    a.get("unit", "years")
                ]
            )
        lines.append(f"<li><small>{label(m)}</small> {name}</li>")
    house = f" · двор {esc(r['house'])}" if r.get("house") else ""
    rev = f" № {r['revision']}" if "revision" in r else ""
    return f'<div class="vcard" id="vrow-{r["id"]}" data-period="{r["year"]}"><small>{r["id"]} · {esc(r["place"])} {source(r)}</small><h4>{r["year"]} · {KINDS[r["kind"]]}{rev}{house}</h4><ul>{"".join(lines)}</ul></div>'


def matrix(data):
    groups = defaultdict(lambda: defaultdict(list))
    for r in data.get("coverage", []):
        groups[r["place"]][r["year"]].append(r)
    result = []
    for place, years in groups.items():
        kinds = list(dict.fromkeys(r["kind"] for rows in years.values() for r in rows))
        for i in range(0, len(kinds), 4):
            columns = kinds[i : i + 4]
            grid = []
            for year, rows in sorted(years.items()):
                cells = defaultdict(list)
                for r in rows:
                    scope = esc(r.get("scope", ""))
                    cells[r["kind"]].append(
                        f'<span data-access="{r["access"]}" class="vstate v-{r["state"]}">{STATES[r["state"]]} {source(r)}<br>{ACCESS[r["access"]]}<br>{scope}</span>'
                    )
                grid.append(
                    [str(year)]
                    + ["<br>".join(cells[k]) or "Нет сведений" for k in columns]
                )
            result.append(
                "<h4>"
                + esc(place)
                + "</h4>"
                + table(["Год"] + [KINDS[k] for k in columns], grid)
            )
    return "".join(result)


def add(book):
    d = book.population
    if not d or not d["sources"]:
        return
    report = analyze(d)
    groups = [[] for _ in TITLES]
    ordered = sorted(d["records"], key=lambda r: r["year"])
    names = {}
    for r in ordered:
        for m in r["members"]:
            if m.get("key"):
                names.setdefault(m["key"], esc(m["name"]))

    def who(key):
        return names[key] + f" <small>({key})</small>"

    groups[0].append(
        table(
            ["Написание", "Записи", "Созвучные формы в том же году"],
            (
                [
                    esc(r["literal"]),
                    refs(x["record"] for x in r["rows"]),
                    "<br>".join(
                        f"{x['year']} · {esc(x['place'])} · {esc(x['other'])} · {esc(', '.join(x['there']))}"
                        for x in r["coexists"]
                    )
                    or "—",
                ]
                for r in report["surnames"]
            ),
        )
    )
    for r in ordered:
        groups[1 if r["kind"] in LISTS else 3].append(entry(book, r))
    groups[1].append(
        table(
            ["Житель", "Поиск рождения · совпадение интервалов", "Сверить"],
            (
                [
                    who(r["key"]),
                    "<br>".join(
                        f"{w['from']} — {w['to']} · {w['support']} ист. {refs(w['records'])}"
                        for w in r["windows"]
                    ),
                    refs(r["outside"])
                    or ("Несколько чтений" if r["conflict"] else "—"),
                ]
                for r in report["births"]
            ),
        )
    )
    groups[1].append(
        table(
            ["Росписи", "Житель", "Изменения для проверки"],
            (
                [refs(x["records"]), who(x["key"]), esc(" · ".join(x["notes"]))]
                for x in report["annual"]
            ),
        )
    )
    for x in report["changes"]:
        groups[2].append(
            f"<p><strong>{x['kind']} (?)</strong> · {refs([x['record']])} и {refs(x['others'])}. {x['check']}.</p>"
        )
    if report["matches"]:
        groups[2].append(
            "<p>Сопоставление последовательных списков. Совпадения требуют проверки по листам, особенно при смене номера двора.</p>"
        )
        groups[2].append(
            table(
                ["Дворы", "За сопоставление", "Расхождения"],
                (
                    [
                        refs([x["a"], x["b"]]),
                        esc(" · ".join(x["for"])),
                        esc(" · ".join(x["against"])) or "—",
                    ]
                    for x in report["matches"]
                ),
            )
        )
    for lead in report["pair_leads"]:
        groups[3].append(
            "<p>Совпадение двух имён (?) · "
            + esc(" и ".join(lead["names"]))
            + " "
            + refs(lead["records"])
            + " · "
            + esc(lead["check"])
            + "</p>"
        )
    for x in report["families"]:
        children = " · ".join(
            esc(c["name"]) + " " + refs([c["record"]] + c["deaths"])
            for c in x["children"]
        )
        details = []
        if x["search_until"]:
            details.append(
                f"Проверить венчание до {x['search_until']} г. включительно и позднее"
            )
        if x["gaps"]:
            details.append("Пробелы для проверки · " + ", ".join(map(span, x["gaps"])))
        if x["repeated"]:
            details.append("Повтор имени · " + esc(", ".join(x["repeated"])))
        if x["other_pairs"]:
            details.append(
                "Другие сочетания · " + ", ".join(who(k) for k in x["other_pairs"])
            )
        groups[3].append(
            "<p>Возможная семья (?) · "
            + " и ".join(who(p) for p in x["parents"])
            + " "
            + refs(x["events"])
            + "<br>"
            + children
            + "<br>"
            + "<br>".join(details)
            + "</p>"
        )
    for x in report["network"]:
        a, b = x["parent"], x["other"]
        arrow = "↔" if x["reciprocal"] else "→"
        groups[4].append(
            f'<div class="vlink" data-keys="{a} {b}"><button data-neighbor="{a}">{who(a)}</button><span>{arrow} {ROLES[x["role"]]} · {refs(x["records"])}</span><button data-neighbor="{b}">{who(b)}</button></div>'
        )
    if groups[4]:
        groups[4].insert(
            0,
            '<p>От родителя или брачующегося к участнику обряда. ↔ обозначает встречное участие. Кровное родство требует отдельной проверки.</p><button class="screen" data-neighbor="">Все участники</button>',
        )
    groups[5].append(
        table(
            ["Запись", "Женщина", "Девичья фамилия", "Откуда"],
            (
                [
                    refs([x["record"]]),
                    esc(x["name"]),
                    esc(x["maiden"] or "Уточнить по браку"),
                    esc(x["from"] or "—"),
                ]
                for x in report["female"]
            ),
        )
    )
    for x in report["moves"]:
        path = " → ".join(esc(v) for v in [x["from"], x["to"]] if v)
        advice = (
            " · ".join(v["check"] for v in x["meaning"])
            or "Сверить с соседними записями"
        )
        groups[6].append(
            f"<p>{refs([x['record']])} · {esc(x['name'])} · {esc(x['text'])} · {path}<br>{advice}.</p>"
        )
    for g, x in zip(d["gaps"], report["gaps"]):
        groups[7].append(
            f"<p>{esc(g['place'])} · {span(g['years'])} {source(g)}. Допущение о возрасте родителей · {span(g['limits'])} лет. {esc(x['hint'])}<br>{esc(x['next'])}</p>"
        )
        groups[7].append(
            table(
                ["Пропущено поколений", "Расчётные окна рождения (?)"],
                (
                    [
                        str(v["missing"]),
                        " · ".join(map(span, v["windows"])) or "Прямой переход",
                    ]
                    for v in x["variants"]
                ),
            )
            or "<p>При заданных условиях решений нет.</p>"
        )
        if x["revisions"]:
            groups[7].append(
                "<p>Ревизии для проверки · "
                + ", ".join(map(str, x["revisions"]))
                + "</p>"
            )
    matrix_html = matrix(d)
    if matrix_html:
        options = "".join(
            f'<option value="{k}">{v}</option>' for k, v in ACCESS.items()
        )
        groups[8].append(
            f'<label class="screen">Доступ <select id="vAccess"><option value="">Все виды</option>{options}</select></label>'
            + matrix_html
        )
    years = "".join(
        f"<option>{year}</option>" for year in sorted({r["year"] for r in ordered})
    )
    blocks = [
        "<p>Сведения по населённому пункту. Сходство имён и совместное проживание сами по себе не доказывают родство.</p>",
        f'<div class="vbar screen"><label>Год записей <select id="vYear"><option value="">Все годы</option>{years}</select></label><span aria-live="polite" id="vCount"></span></div>',
    ]
    for i, (title, parts) in enumerate(zip(TITLES, groups), 1):
        parts = [p for p in parts if p]
        if parts:
            blocks.append(
                f'<article class="long vpart" data-section="{i}"><h3>{i:02} · {title}</h3>{"".join(parts)}</article>'
            )
    # Обратные ссылки позволяют от источника вернуться к каждому упоминанию
    # даже в печатной версии, где нет кнопок перехода браузера.
    by_source = defaultdict(list)
    for row in ordered:
        by_source[row["ref"]].append(row["id"])
    blocks.append(
        '<article class="long"><h3>Основания записей</h3>'
        + "".join(
            f'<p id="vsrc-{s["id"]}">[{s["id"]}] {esc(s["title"])} · {esc(s["locator"])} {refs(by_source[s["id"]])}</p>'
            for s in d["sources"]
        )
        + "</article>"
    )
    book.chapter("village", "Из поколения в поколение", blocks)
