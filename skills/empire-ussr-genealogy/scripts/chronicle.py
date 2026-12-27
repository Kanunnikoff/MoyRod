"""Раздел книги по проверенным выпискам. Частный индекс сюда не подключается."""

from collections import defaultdict
from pathlib import Path

from evidence import require, valid_id
from workspace import safe

SECTIONS = (
    "Газетные публикации",
    "Книги и воспоминания",
    "Образование и трудовой путь",
    "Профессии семьи",
    "Имущество и хозяйство",
    "Фотографии из публикаций",
    "История родных мест",
)
PROPERTY = {
    "собственность",
    "аренда",
    "работа",
    "налог",
    "страхование",
    "наследство",
    "спор",
    "конфискация",
    "национализация",
    "раскулачивание",
    "упоминание",
}


def validate(book, text):
    rows = book.d.get("research", {}).get("press", [])
    require(isinstance(rows, list), "Раздел прессы должен быть списком")
    by_person = defaultdict(list)
    known = set()
    for r in rows:
        key = r["id"]
        require(
            valid_id(key) and key not in known and r["section"] in SECTIONS,
            "Проверьте код и рубрику публикации",
        )
        known.add(key)
        for k in ("title", "date", "locator", "text"):
            text(r[k])
        require(
            isinstance(r["people"], list) and set(r["people"]) <= book.people.keys(),
            "Неизвестный человек в публикации",
        )
        book.audit.fact(r)
        for pid in r["people"]:
            by_person[pid].append(key)
        if r.get("file") or r.get("excerpt"):
            require(
                r.get("cleared") is True and r.get("rights"),
                "Проверьте права и обезличивание выписки",
            )
            text(r["rights"])
            text(r["excerpt"])
        if r.get("file"):
            path = safe(book.base, "media/" + r["file"])
            require(
                not Path(r["file"]).is_absolute()
                and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                and path.is_file(),
                "Проверьте изображение публикации",
            )
        if r["section"] == "Имущество и хозяйство":
            require(r.get("history"), "Нужна история объекта")
            for step in r["history"]:
                kind = step["role"]
                require(
                    kind in PROPERTY and set(step["people"]) <= book.people.keys(),
                    "Проверьте вид имущественной записи и действующих лиц",
                )
                for field in ("date", "text", "locator"):
                    text(step[field])
                book.audit.fact(step)
                if kind == "собственность":
                    require(
                        step["people"]
                        and step["category"] in {"record", "lead", "conflict"}
                        and step.get("basis"),
                        "Для владельца нужны основание и связанный человек",
                    )
                    text(step["basis"])
                    if step["category"] == "record":
                        require(
                            step.get("explicit") is True,
                            "В документе должна прямо называться принадлежность имущества",
                        )
                for pid in step["people"]:
                    if key not in by_person[pid]:
                        by_person[pid].append(key)
        else:
            require(
                "history" not in r,
                "Историю имущества заполняют в соответствующей рубрике",
            )
    links = {r["id"]: r.get("following") for r in rows}
    for start in links:
        seen = set()
        node = start
        while node is not None:
            require(
                node in links and node not in seen,
                "Цикл или неизвестное продолжение публикации",
            )
            seen.add(node)
            node = links[node]
    return by_person


def add(book, text, image):
    rows = book.d.get("research", {}).get("press", [])
    if not rows:
        return
    by_person = book.press

    def link(k, label):
        return f'<a href="#press-{k}">{label}</a>'

    def selector(key, label, items):
        return (
            f'<label>{label}<select id="press-{key}"><option value="">Все</option>'
            + "".join(f'<option value="{text(k)}">{text(v)}</option>' for k, v in items)
            + "</select></label>"
        )

    subjects = [
        section
        for section in SECTIONS
        if any(row["section"] == section for row in rows)
    ]
    controls = '<div id="press-tools" class="screen"><label>Поиск<input type="search" id="press-find" placeholder="Имя, место или слово"></label>'
    controls += selector(
        "who", "Человек", [(pid, book.people[pid]["name"]) for pid in by_person]
    )
    controls += selector("topic", "Рубрика", [(s, s) for s in subjects])
    controls += '<button id="press-clear">Сбросить</button><output id="press-count" aria-live="polite"></output></div>'
    blocks = [controls]
    citations = defaultdict(list)
    for section in subjects:
        for row in rows:
            if row["section"] != section:
                continue
            uid = row["id"]
            people = " ".join(k for k, refs in by_person.items() if uid in refs)
            label = text(row["title"])
            mark = (
                " (?)"
                if row.get("category") in {"lead", "conflict"} or row.get("uncertain")
                else ""
            )
            content = f"<small>{text(section)}　·　{text(row['date'])}</small><h3>{label}{mark}</h3>"
            content += book.related(row) + book.fact(row)
            if row.get("excerpt"):
                content += '<div class="press-cut">'
                if row.get("file"):
                    visual = image(safe(book.base, "media/" + row["file"]))
                    content += f'<img loading="eager" alt="{label}" src="{visual}">'
                content += f"<div><b>Расшифровка</b><p>{text(row['excerpt'])}</p><small>{text(row['rights'])}</small></div></div>"
            for step in row.get("history", []):
                basis = " · " + text(step["basis"]) if step.get("basis") else ""
                content += f'<div class="press-step"><b>{text(step["date"])}　·　{text(step["role"])}</b>{basis}　{book.related(step)}{book.fact(step)}<small>{text(step["locator"])}</small></div>'
                for code in step["refs"]:
                    citations[code].append(uid)
            if row.get("following"):
                content += link(row["following"], "Продолжение →") + "　"
            content += "<small>" + text(row["locator"]) + "</small>"
            blocks.append(
                f'<article class="press-row" id="press-{uid}" data-people="{people}" data-topic="{text(section)}">{content}</article>'
            )
            for code in row["refs"]:
                citations[code].append(uid)
    blocks.append('<h3 id="press-index">Библиография семьи</h3>')
    names = {r["id"]: text(r["title"]) for r in rows}
    for code in sorted(citations, key=lambda k: book.sources[k]["title"]):
        src = book.sources[code]
        refs = " · ".join(link(k, names[k]) for k in dict.fromkeys(citations[code]))
        blocks.append(
            f'<article class="press-ref"><b>{text(src["title"])}</b> {book.refs({"refs": [code]})}<p>{text(src["locator"])}</p>{refs}</article>'
        )
    book.chapter("press", "На страницах истории", blocks)
