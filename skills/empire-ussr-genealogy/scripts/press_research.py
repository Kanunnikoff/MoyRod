"""Поисковые подсказки и разбор упоминания. Не устанавливает родство."""

import re
from pathlib import Path

from evidence import require, valid_id
from names import fold, roman
from plates import read
from press_library import normalize

ASSETS = Path(__file__).resolve().parents[1] / "assets"
JOBS = read(ASSETS / "professions.json")
LIBRARIES = read(ASSETS / "press-catalog.json")
GUIDES = read(ASSETS / "handbooks.json")
NAMES = read(ASSETS / "name-variants.json")
TOPICS = {
    "возраст": r"\b\d{1,3}\s*(?:лет|год[а]?|[-‐]летн\w*)\b",
    "образование": r"окончи|выпуск|училищ|университет|институт|диплом",
    "стаж": r"стаж|работает с|служит с|трудится|проработал",
    "награда": r"награ|орден|медал|грамот|удостоен",
    "достижение": r"побед|рекорд|первое место|выполнил|успех",
    "семья": r"\b(?:отец|мать|сын|жена|муж|дочь|брат|сестр\w*|вдова)\b",
    "коллеги": r"коллег|бригад|коллектив|вместе с",
    "исторический адрес учреждения": r"улиц|ул\.|переул|проспект|площадь",
    "событие": r"открыт|поступил|назнач|перевед|избран|скончал|юбил|родил",
    "фотография": r"снимк|фото|слева|справа|на портрете",
    "организация": r"завод|школ|предприяти|артел|училищ|колхоз|институт|совхоз|фабрик",
    "имущество": r"владел|арендо|мельниц|лавк|налог|конфиск|надел|скот|наслед|домовлад",
    "продолжение": r"продолжени|окончани[ея] на|начало (?:на|в)",
}
NAME = r"[А-ЯЁІѢѲ][а-яёіѣѳъ-]{2,}"
INITIAL = r"[А-ЯЁІѢѲ]\.\s*"
PERSON = re.compile(
    rf"\b(?:(?:{INITIAL}){{1,2}}{NAME}|{NAME}\s+(?:{INITIAL}){{1,2}}|{NAME}(?:\s+{NAME}){{1,2}})"
)
DATE = re.compile(
    r"\b(?:(?:\d{1,2}[./-]\d{1,2}[./-]|\d{1,2} [а-яё]+ ))?(?:1[4-9]|20)\d\d\b"
)
RELATIONS = {"переименование", "слияние", "разделение", "продолжение", "смена редакции"}


def jobs(context):
    rows = []
    for name, pattern, records, where, press, words, ask in JOBS:
        if re.search(r"\b(?:" + pattern + ")", fold(context)):
            rows.append(
                {
                    "profession": name,
                    "records": records,
                    "holder": where,
                    "press": press,
                    "queries": words.split("|"),
                    "request": "Прошу помочь уточнить сведения о работе или учёбе. "
                    + ask,
                }
            )
    return rows


def profile(data, pid):
    person = next((p for p in data["people"] if p["id"] == pid), None)
    require(person, "Неизвестный код человека")
    research = data.get("research", {})
    places = {p["id"]: p["name"] for p in research.get("places", [])}
    events = [e for e in research.get("events", []) if e["person"] == pid]
    spellings = [v["text"] for v in research.get("spellings", []) if v["person"] == pid]
    texts = [
        x["text"]
        for x in [
            *events,
            *person.get("facts", []),
            *(e for e in data.get("entries", []) if pid in e.get("people", [])),
        ]
        if x.get("category") not in {"lead", "conflict"}
    ]
    return {
        **person,
        "context": " ".join(texts),
        "spellings": spellings,
        "places": list(
            dict.fromkeys(
                places[e["place"]] for e in events if e.get("place") in places
            )
        ),
    }


def forms(person, context):
    parts = person["name"].split()
    surname = parts[0]
    initials = [s[0].upper() + "." for s in parts[1:3]]
    names = [surname, *person.get("aliases", [])]
    if person.get("married"):
        names.extend(
            v.strip() for v in re.split("[;,]", person["married"]) if v.strip()
        )
    result = {
        "имя": [person["name"], " ".join(parts[1:] + parts[:1])],
        "исторические": list(person.get("spellings", [])),
        "склонения": [],
        "инициалы": [],
        "варианты имени": [],
        "контекст": [],
        "транслитерация": [],
        "гипотезы звучания": person.get("phonetic", []),
    }
    for name in names:
        result["имя"].extend([name, " ".join([name, *parts[1:]])])
        if name.endswith(("ский", "цкий")):
            result["склонения"] += [
                name[:-2] + suffix for suffix in ("ого", "ому", "им", "ом")
            ]
        if name.endswith(("ская", "цкая")):
            result["склонения"] += [name[:-2] + suffix for suffix in ("ой", "ую")]
        result["транслитерация"].append(roman(name))
        if name.endswith(("ов", "ев", "ёв", "ин", "ын")):
            result["склонения"] += [name + k for k in ("а", "у", "ым", "е")]
            result["исторические"].append(name + "ъ")
        elif name.endswith(("ова", "ева", "ёва", "ина", "ына")):
            result["склонения"] += [name[:-1] + k for k in ("ой", "у", "ою")]
        if initials:
            for pair in ("".join(initials), " ".join(initials), initials[0]):
                result["инициалы"] += [pair + " " + name, name + " " + pair]
        if len(parts) > 1:
            for group in NAMES:
                if parts[1] in group:
                    result["варианты имени"] += [
                        x + " " + name for x in group if x != parts[1]
                    ]
        result["контекст"] += [
            "тов. " + name,
            *[name + " " + k for k in context if k],
            *[k + " " + name for k in context if k],
        ]
    return {k: list(dict.fromkeys(v)) for k, v in result.items() if v}


def title_plan(rows, places, context, years):
    # Названия и даты берём из проверенной пользователем картотеки. Циклы
    # в истории слияний не должны порождать бесконечную очередь.
    index = {}
    ranked = []
    for r in rows:
        require(
            valid_id(r["id"])
            and r["id"] not in index
            and r["title"].strip()
            and r["source"].strip(),
            "Проверьте шифр и основание названия",
        )
        require(r["from"] <= r["to"], "Проверьте годы выпуска")
        for h in r.get("holdings", []):
            require(
                h["where"].strip()
                and h["years"].strip()
                and h["access"].strip()
                and h["source"].strip(),
                "Нужна ссылка на сведения о подшивке",
            )
        index[r["id"]] = r
    for r in index.values():
        for edge in r.get("links", []):
            require(
                edge["kind"] in RELATIONS
                and edge["source"].strip()
                and edge["to"] in index
                and edge["to"] != r["id"],
                "Неясное изменение издания",
            )
    for key, r in index.items():
        near = [s for s in r["places"] if fold(s) in {fold(p) for p in places}]
        topic = [
            s
            for s in r["topics"]
            if re.search(r"\b" + re.escape(fold(s)), fold(context))
        ]
        if not near and not topic:
            continue
        if years and (years[0] > r["to"] or years[1] < r["from"]):
            continue
        pending = [key]
        links = []
        while pending:
            code = pending.pop(0)
            if code in links:
                continue
            links.append(code)
            for edge in index[code].get("links", []):
                pending.append(edge["to"])
            pending.extend(
                i
                for i, item in index.items()
                if any(e["to"] == code for e in item.get("links", []))
            )
        ranked.append(
            {
                "priority": 1 if near and topic else 2 if near else 3,
                "why": near + topic,
                "edition": r,
                "related": [index[i] for i in links[1:]],
                "goal": r["goal"],
            }
        )
    return sorted(ranked, key=lambda x: x["priority"])


def plan(person, extra, editions):
    context = " ".join(
        [person.get("context", ""), extra.get("context", ""), extra.get("job", "")]
    )
    matches = jobs(context)
    for item in matches:
        item["priority"] = 2
        item["goal"] = item["records"]
    places = list(dict.fromkeys(person.get("places", []) + extra.get("places", [])))
    terms = [*places, *extra.get("keywords", [])]
    for job in matches:
        terms.extend(job["queries"])
        if job["profession"] == "Учителя":
            terms.extend(["учитель", "учительница", "школа"])
    years = extra.get("years", [])
    # Ограничиваем подсказки только при двух однозначных датах. Запрос по
    # юбилейной статье после смерти выполняют с явно заданными годами выпуска.
    lifetime = [str(person.get(k, "")) for k in ("born", "died")]
    if "years" not in extra and all(
        re.fullmatch(r"\d{4}(?:-\d{2}-\d{2})?", d) for d in lifetime
    ):
        years = [int(d[:4]) for d in lifetime]
    require(
        not years or (len(years) == 2 and years[0] <= years[1]),
        "Укажите начало и конец периода",
    )
    for key in ("phonetic", "aliases"):
        if key in extra:
            person = {**person, key: extra[key]}
    titles = title_plan(editions, places, context, years)
    if "наград" in fold(context):
        terms.extend(["награждён", "грамота", "указ"])
        matches.append(
            {
                "priority": 2,
                "goal": "Указ и дата награждения",
                "profession": "Упоминание награды",
                "press": "Ведомственные издания и публикации указов",
                "holder": "Издавший приказ орган",
                "records": "Указ, приказ и поимённый список",
                "queries": ["награждён", "указ"],
                "request": "Прошу уточнить дату, номер и вид награды по именному списку.",
            }
        )
    return {
        "years": years,
        "queries": forms(person, terms),
        "editions": titles,
        "directions": matches,
        "discovery": [
            f"{p} {q} {' '.join(map(str, years))}".strip()
            for p in places or [""]
            for q in [
                "районная газета подшивка",
                "краеведческая картотека",
                "история газеты прежнее название",
                *[j["press"] for j in matches],
            ]
        ],
        "next": "Сверить заглавия и годы с каталогом и выходными данными, проверить пропуски",
    }


def fragments(body):
    # Заголовки, инициалы и конец фамилии нередко попадают на разные строки.
    # Храним точную исходную цитату, а склеиваем только копию для анализа.
    lines = body.splitlines()
    i = 0
    while i < len(lines):
        start = i
        joined = lines[i]
        while i + 1 < len(lines) and lines[i + 1].strip():
            if re.search(r"[А-Яа-яЁёІіѣѢ][-‐\u00ad]\s*$", joined):
                joined = joined.rstrip()[:-1] + lines[i + 1].lstrip()
            elif re.search(r"\b[А-ЯЁІѢ]\.\s*$", joined):
                joined += " " + lines[i + 1].lstrip()
            else:
                break
            i += 1
        yield start + 1, i + 1, joined, "\n".join(lines[start : i + 1])
        i += 1


def named(line):
    # Оставляем прежде всего имена с инициалами перед фамилией. Слово
    # «Учительница» в начале предложения нельзя считать фамилией.
    before = rf"(?:{INITIAL}){{1,2}}{NAME}"
    matches = list(re.finditer(before, line))
    masked = list(line)
    for hit in matches:
        masked[hit.start() : hit.end()] = " " * len(hit[0])
    for hit in PERSON.finditer("".join(masked)):
        first = hit[0].split()[0]
        if jobs(first):
            # В сочетании «Учительница Нина Ветрова» профессия занимает
            # место первого слова. Повторно распознаём только оставшуюся часть.
            tail = PERSON.match(line, hit.start() + len(first) + 1)
            if tail and tail.end() <= hit.end():
                matches.append(tail)
        else:
            matches.append(hit)
    return [m[0].strip() for m in sorted(matches, key=lambda x: x.start())]


def leads(page):
    result = []
    for layer in ("literal", "revised"):
        if page.get(layer) is None:
            continue
        for i, end, line, literal in fragments(page[layer]):
            fields = {
                k: m[0]
                for k, pattern in TOPICS.items()
                if (m := re.search(pattern, line, re.IGNORECASE))
            }
            for label, v in (
                ("ФИО", named(line)),
                ("дата", DATE.findall(line)),
                ("профессия", [j["profession"] for j in jobs(line)]),
            ):
                if v:
                    fields[label] = v
            if fields:
                result.append(
                    {
                        "issue": page["issue"],
                        "source": page["source"],
                        "page": page["position"],
                        "layer": layer,
                        "line": i,
                        "last_line": end,
                        "fragment": literal,
                        "possible": fields,
                        "review": True,
                    }
                )
    return result


def compare(person, mention):
    rows = []
    for key in (
        "surname",
        "name",
        "patronymic",
        "job",
        "place",
        "institution",
        "born",
        "age",
        "year",
        "relatives",
    ):
        a, b = person.get(key), mention.get(key)
        result = "нет данных"
        if a is not None and b is not None:
            x, y = normalize(str(a)), normalize(str(b))
            if not x or not y:
                continue
            if (
                key in {"name", "patronymic"}
                and min(len(x), len(y)) == 1
                and x[0] == y[0]
            ):
                result = "только инициал"
            else:
                result = "совпадает" if x == y else "расхождение"
        rows.append({"field": key, "known": a, "printed": b, "result": result})
    if all(
        str(v).isdigit()
        for v in (mention.get("year"), mention.get("age"), person.get("born"))
    ):
        year = int(mention["year"]) - int(mention["age"])
        rows.append(
            {
                "field": "расчёт по возрасту",
                "known": person["born"],
                "printed": [year - 1, year],
                "result": "совместимо"
                if int(person["born"]) in (year - 1, year)
                else "расхождение",
            }
        )
    conflict = any(r["result"] == "расхождение" for r in rows)
    return {
        "comparison": rows,
        "identity": "не установлена",
        "next": "Проверить тёзок, даты и первоисточник расхождения"
        if conflict
        else "Проверить полное имя, место и годы по независимому документу",
        "missing": [r["field"] for r in rows if r["result"] != "совпадает"],
    }
