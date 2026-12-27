"""Глава из разрешённых выписок. Пустые рубрики не печатаются."""

from collections import defaultdict
from html import escape as esc

from atlas import site_link
from dating import STYLES
from generations import table
from holdings import ACCESS
from parish_analysis import analyze
from parish_data import DATES, PEOPLE, SECTIONS, STATUS, visible
from settlement import STATES, keyed

TITLES = (
    "Вероисповедание и традиции семьи",
    "Храмы наших предков",
    "История приходов",
    "Метрические книги",
    "Рождения и крещения",
    "Венчания и семейные союзы",
    "Восприемники и поручители",
    "Духовное родство",
    "Исповедные росписи",
    "Священнослужители и прихожане",
    "Утраченные и восстановленные записи",
    "Сохранность документов и дальнейшие поиски",
)
PARTS = {
    "birth": 4,
    "marriage": 5,
    "banns": 5,
    "death": 3,
    "confession": 8,
    "clergy": 9,
    "other": 3,
}
SERIES = {
    "months": "Месяцы",
    "leaves": "Листы",
    "male": "Мужской ряд",
    "female": "Женский ряд",
    "numbers": "Номера",
}
QUESTIONS = {
    "birth": "Рождение",
    "death": "Смерть",
    "marriage": "Брак",
    "parents": "Родители",
    "maiden": "Девичья фамилия",
    "volume": "Книга",
}
DETAILS = {
    "origin": "Происхождение",
    "estate": "Сословие",
    "residence": "Место",
    "side": "Сторона",
    "status": "Состояние",
    "absence": "Отсутствие",
    "house": "Двор",
    "order": "Брак по счёту",
    "title": "Сан",
    "note": "Помета",
    "parents": "Родители",
    "maiden": "Фамилия при рождении",
}


def link(k, label=None):
    return f'<a href="#par-{k}">{esc(label or k)}</a>'


def links(ids):
    return " · ".join(map(link, ids)) or "—"


def loc(book, r):
    photo = f'　<a href="#media{r["media"]}">Снимок ↗</a>' if "media" in r else ""
    return f"<small>{esc(r['locator'])} · {book.refs(r)}{photo}</small>"


def value(v):
    if isinstance(v, dict):
        units = {"years": "г.", "months": "мес.", "weeks": "нед.", "days": "дн."}
        return (
            esc(str(v["value"]))
            + " "
            + units[v.get("unit", "years")]
            + (" ± " + esc(str(v["tolerance"])) if v.get("tolerance") else "")
        )
    return esc(str(v)) if v is not None else "—"


def participant(book, m):
    name = esc(m["name"])
    if "person" in m:
        person = book.person(m["person"])
        name = (
            person
            if book.people[m["person"]]["name"] == m["name"]
            else name + " · " + person
        )
    details = [title + " · " + esc(m[k]) for k, title in DETAILS.items() if k in m]
    if "age" in m:
        details.append("Возраст · " + value(m["age"]))
    return (
        f'<li data-p-role="{m["role"]}"><b>{PEOPLE[m["role"]]}</b> · {name}'
        + (" · " + " · ".join(details) if details else "")
        + "</li>"
    )


def card(book, e, vol):
    dates = " · ".join(f"{DATES[k]} {esc(v)}" for k, v in e["dates"].items())
    fields = " · ".join(
        f"{esc(DETAILS.get(k, k))} — {esc(v)}" for k, v in e.get("fields", {}).items()
    )
    members = "".join(participant(book, m) for m in e["members"])
    mark = "" if e["reviewed"] else " · не сверено (?)"
    num = f" · № {e['number']}" if "number" in e else ""
    return (
        f'<div class="par-entry" data-p-entry id="par-{e["id"]}"><h4>{e["id"]} · {dates} {STYLES[e["calendar"]]}{mark}</h4>'
        f"{link(vol['id'], vol['copy'])}{num} · {esc(vol['signature'])}"
        f"<p>{esc(e['text'])}</p>{fields}<ul>{members}</ul>{loc(book, e)}</div>"
    )


def grid(volumes, groups):
    result = []
    for group, c in groups.items():
        matrix = defaultdict(lambda: defaultdict(list))
        used = set()
        for v in volumes.values():
            if v["community"] != group:
                continue
            used.add(v["section"])
            matrix[v["year"]][v["section"]].append(v)
        if not matrix:
            continue
        columns = [k for k in SECTIONS if k in used]

        def cell(rows):
            return (
                "<br>".join(
                    f'<span class="par-{v["state"]}">{link(v["id"], v["id"] + " · " + STATES[v["state"]])}</span>'
                    for v in rows
                )
                or "Нет сведений"
            )

        result.append(f"<h4>{esc(c['name'])}</h4>")
        # Не сжимаем больше четырёх частей на одном печатном листе.
        for n in range(0, len(columns), 4):
            keys = columns[n : n + 4]
            result.append(
                table(
                    ["Год", *[SECTIONS[k] for k in keys]],
                    [
                        [str(y), *[cell(matrix[y][k]) for k in keys]]
                        for y in sorted(matrix)
                        if any(matrix[y][k] for k in keys)
                    ],
                )
            )
    return "".join(result)


def label(path):
    prefix, _, key = path.rpartition("/")
    labels = {
        **DETAILS,
        **DATES,
        "age": "Возраст",
        "name": "Имя",
        "role": "Роль",
        "number": "Номер",
        "series": "Ряд",
        "calendar": "Календарь",
        "text": "Текст",
    }
    return esc(
        (f"Участник {prefix} · " if prefix.isdigit() else "") + labels.get(key, key)
    )


def cell_value(field, v):
    if field.split("/")[-1] == "role":
        return value(PEOPLE.get(v, v))
    return value(v)


def add(book):
    if not book.parish or book.abridged:
        return
    data = visible(book.parish)
    if not any(data.values()):
        return
    report = analyze(data, book)
    sections = [[] for _ in TITLES]
    groups = keyed(data["communities"])
    volumes = keyed(data["volumes"])
    claims = keyed(data["claims"])
    for r in groups.values():
        community = esc(r["name"])
        status = "" if r["category"] == "record" else " (?)"
        sites = " · ".join(site_link(book.study, k) for k in r["places"])
        sections[0].append(
            f"<p>{book.badge(r)}{community} · {esc(r['faith'])}{status} · {sites}{loc(book, r)}{book.verification(r)}</p>"
        )
        temple = " · ".join(esc(r[k]) for k in ("temple", "chapels", "now") if r.get(k))
        if temple:
            sections[1].append(f"<p>{temple}{status}{loc(book, r)}</p>")
        district = " · ".join(esc(r[k]) for k in ("diocese", "district") if r.get(k))
        sections[2].append(
            f'<div id="par-{r["id"]}"><b>{r["from"]}–{r["to"]} · {community}{status}</b> · {district}<p>{esc(r["history"])}</p>{loc(book, r)}</div>'
        )
    if data["entries"]:
        roles = sorted({r["role"] for r in report["mentions"]}, key=PEOPLE.get)
        options = "".join(f'<option value="{k}">{PEOPLE[k]}</option>' for k in roles)
        sections[3].append(
            '<div class="screen p-filter"><label>Текст выписки или имя <input type="search"></label><label>Роль <select><option value="">Все</option>'
            + options
            + '</select></label><button type="button">Сбросить</button><output aria-live="polite"></output><div class="p-jump"></div></div>'
        )
    for e in data["entries"]:
        v = volumes[e["volume"]]
        sections[PARTS[v["section"]]].append(card(book, e, v))
    for row in report["copies"]:
        changes = table(
            ["Поле", row["a"], row["b"]],
            [
                [
                    label(d["field"]),
                    cell_value(d["field"], d["left"]),
                    cell_value(d["field"], d["right"]),
                ]
                for d in row["differences"]
            ],
        )
        sections[3].append(
            f"<h4>Два экземпляра · {link(row['a'])} и {link(row['b'])}</h4>"
            + (changes or "<p>В сравниваемых полях различий нет.</p>")
        )
    for r in report["issues"]:
        sections[3].append(
            f'<p class="caution">{link(r["entry"])} · {r["issue"]} (?)</p>'
        )
    if report["links"]:
        sections[6].append(
            table(
                ["Участник", "Роль и сторона", "Семья", "События", "Всего семей"],
                [
                    [
                        esc(r["name"]),
                        PEOPLE[r["role"]] + " " + esc(r["side"]),
                        r["family"],
                        links(r["entries"]),
                        str(r["families"]),
                    ]
                    for r in report["links"]
                ],
            )
        )
    sponsors = report["links"]
    if sponsors:
        sections[7].append(
            "<p>Стрелка ведёт от участника к семье. Поручительство показано отдельно от восприемничества. Варианты имени требуют сверки. Повторение связи помогает выбрать документы для проверки. Кровное родство требует самостоятельного обоснования.</p>"
        )
        for r in sponsors:
            extra = (
                " · взаимная связь с " + ", ".join(r["reciprocal"])
                if r["reciprocal"]
                else ""
            )
            sections[7].append(
                f'<div class="p-tie"><b>{esc(r["name"])}</b> → {r["family"]}<small>{PEOPLE[r["role"]]} · событий {r["count"]} · {links(r["entries"])}{extra}</small></div>'
            )
    for row in report["changes"]:
        sections[8].append(
            f"<h4>{link(row['a'])} → {link(row['b'])} · двор {esc(str(row['houses'][0] or '—'))} → {esc(str(row['houses'][1] or '—'))}</h4>"
        )
        changes = []
        for m in row["people"]:
            diff = "<br>".join(
                f"{label(k)} · {cell_value(k, a)} → {cell_value(k, b)}"
                for k, (a, b) in m["changes"].items()
            )
            changes.append([esc(" / ".join(m["names"])), m["state"], diff or "—"])
        sections[8].append(table(["Человек", "Сопоставление", "Изменения"], changes))
        if row["unlinked"]:
            sections[8].append(
                "<p>Без сопоставления · " + esc(", ".join(row["unlinked"])) + "</p>"
            )
    clergy = [
        m for m in report["mentions"] if m["role"] in ("clergy", "reader", "deacon")
    ]
    if clergy:
        sections[9].append(
            table(
                ["Год", "Служитель", "Запись"],
                [[str(m["year"]), esc(m["name"]), link(m["entry"])] for m in clergy],
            )
        )
    for item in report["results"]:
        q = claims[item["claim"]]
        dates = ""
        if item["conflict"]:
            dates = "Несовместимые границы (?)"
        elif item["first"] and item["first"] == item["last"]:
            dates = "По новому стилю · " + item["first"]
        elif item["first"] or item["last"]:
            dates = (
                "По новому стилю · "
                + (item["first"] or "…")
                + " — "
                + (item["last"] or "…")
            )
        sections[10].append(
            f'<div class="par-entry" id="par-{q["id"]}"><h4>{book.person(q["person"])} · {QUESTIONS[q["field"]]}</h4><b>{STATUS[q["status"]]}</b> · {esc(q["value"])}<br>{dates}<p>{esc(q["reason"])}</p>За · {links(q["support"])}　Против · {links(q.get("against", []))}{loc(book, q)}<small>Проверить · {esc(q["next"])}</small></div>'
        )
    sections[11].append(grid(volumes, groups))
    for v in volumes.values():
        notes = []
        for r in report["coverage"]:
            if r["volume"] == v["id"]:
                notes.append(
                    SERIES[r["series"]]
                    + " · пропуски "
                    + (r["missing"] or "—")
                    + " · повторы "
                    + (r["duplicates"] or "—")
                )
        ids = [e["id"] for e in data["entries"] if e["volume"] == v["id"]]
        records = "<small>Выписки · " + links(ids) + "</small>" if ids else ""
        sections[11].append(
            f'<div class="par-entry" id="par-{v["id"]}"><h4>{v["id"]} · {v["year"]} · {SECTIONS[v["section"]]} · {esc(v["copy"])}</h4>{link(v["community"], groups[v["community"]]["name"])} · {esc(v["signature"])} · {STATES[v["state"]]} · {ACCESS[v["access"]]}<br>{esc(v["scope"])}<small>{"<br>".join(notes)}</small>{loc(book, v)}{records}<small>Далее · {esc(v["next"])}</small></div>'
        )
    blocks = [
        f'<article class="long par-part"><h3>{i:02} · {title}</h3>{"".join(rows)}</article>'
        for i, (title, rows) in enumerate(zip(TITLES, sections), 1)
        if any(rows)
    ]
    book.chapter("parish", "Под сводами храмов", blocks)
