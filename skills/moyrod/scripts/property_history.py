"""История прав и хозяйств. Факт упоминания не определяет роль человека."""

import re
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from chronology import parse_estimate
from evidence import require
from names import fold
from old_measures import MONEY, compare, compare_farms, measure
from plates import read
from settlement import keyed

FILE = "economy.json"
ASSETS = Path(__file__).resolve().parents[1] / "assets"
GUIDE = read(ASSETS / "economy-guide.json")
TABLES = ("objects", "events", "ranks", "surveys", "prices")
KINDS = {
    "land": "Земля",
    "home": "Недвижимость",
    "mill": "Мельница",
    "shop": "Торговля",
    "enterprise": "Предприятие",
    "farm": "Хозяйство",
    "collective": "Колхоз или совхоз",
}
ROLES = {
    "владелец",
    "совладелец",
    "арендатор",
    "управляющий",
    "работник",
    "приказчик",
    "продавец",
    "плательщик",
    "наследник",
    "член",
    "председатель",
    "директор",
    "упоминание",
}
ACTIONS = {
    "учёт",
    "владение",
    "аренда",
    "налог",
    "страхование",
    "работа",
    "основание",
    "переименование",
    "реорганизация",
    "закрытие",
    "продажа",
    "дарение",
    "наследование",
    "завещание",
    "приданое",
    "опека",
    "раздел",
    "спор",
    "изъятие",
    "национализация",
    "муниципализация",
    "конфискация",
    "раскулачивание",
    "высылка",
    "продналог",
    "продразвёрстка",
    "возврат",
    "компенсация",
    "обобществление",
    "приём",
    "избрание",
    "назначение",
    "трудодни",
    "помощь",
} | {"лишение прав", "передел земли", "натуральная выдача"}
LOSS = {
    "изъятие",
    "национализация",
    "муниципализация",
    "конфискация",
    "раскулачивание",
    "высылка",
    "продналог",
    "продразвёрстка",
    "возврат",
    "компенсация",
    "обобществление",
} | {"лишение прав", "передел земли"}
DEEDS = {"продажа", "дарение", "наследование", "раздел", "приданое"}
INHERIT = DEEDS | {"завещание", "опека", "спор"}
FEATURES = {
    "address": "место",
    "parcel": "участок",
    "neighbor": "сосед",
    "engine": "двигатель",
    "material": "материал",
    "mark": "клеймо",
}
STAGES = {"упоминание", "решение", "исполнение", "жалоба", "пересмотр"}
RELATIVE = re.compile(
    r"(?<!\w)(сын(?:а|у|ом|овья)?|доч(?:ь|ери|ерью)|жен[аеуы]|вдов[аеуы]|сестр[аеуы]|брат[ау]?|внук[ау]?|внучк[аеу]|отец|отца|матери|мать|племянни[кц][ауы]?)(?!\w)",
    re.IGNORECASE,
)


def preserve(before, after):
    for table in TABLES:
        old, new = keyed(before.get(table, [])), keyed(after.get(table, []))
        require(old.keys() <= new.keys(), "Утрачены записи хозяйства · " + table)
        if table == "surveys":
            for k, r in old.items():
                require(
                    keyed(r["rows"]).keys() <= keyed(new[k]["rows"]).keys(),
                    "Утрачены строки подворного списка",
                )


def visible(data):
    # Скрытое свидетельство не участвует даже в вычислении хронологии и медианы.
    out = {k: [r for r in data.get(k, []) if r.get("include") is True] for k in TABLES}
    objects = keyed(out["objects"])
    for k in ("events", "prices", "surveys"):
        out[k] = [r for r in out[k] if not r.get("object") or r["object"] in objects]
    # Для скрытого преемника не показываем ни ссылку, ни название.
    out["events"] = [
        {k: v for k, v in r.items() if k != "successor" or v in objects}
        for r in out["events"]
    ]
    return {"format": 1, **out}


def validate(data, book, clean):
    require(
        isinstance(data, dict)
        and type(data.get("format")) is int
        and data["format"] == 1
        and set(data) <= {"format", *TABLES},
        "Проверьте формат economy.json",
    )

    def scan(v):
        if isinstance(v, str):
            clean(v)
        elif isinstance(v, dict):
            for k, x in v.items():
                clean(k)
                scan(x)
        elif isinstance(v, list):
            for x in v:
                scan(x)
        else:
            require(v is None or type(v) in (int, bool, float), "Проверьте значение")

    scan(data)
    objects = keyed(data.get("objects", []))
    press = keyed(book.d.get("research", {}).get("press", []))
    for table in TABLES:
        items = data.get(table, [])
        require(isinstance(items, list), "Нужен список записей")
        for r in keyed(items).values():
            require(
                type(r.get("include", False)) is bool
                and r.get("category")
                in {"record", "context", "lead", "family", "conflict"},
                "Проверьте категорию и видимость",
            )
            book.audit.fact(r)
            if r["category"] == "record":
                require(book.audit.groups(r, "record"), "Требуется первичный источник")
            if table != "events":
                require(
                    "role" not in r and "recipient" not in r,
                    "Роли задаются только в событиях",
                )
            if "share" in r:
                clean(r["share"])
            if "standard" in r:
                require(
                    type(r["standard"]) is bool,
                    "Подтверждение меры задаётся логическим значением",
                )
            clean(r["locator"])
            if table != "events":
                require(r["place"] in book.study.places, "Неизвестное место")
            if table != "objects":
                require(
                    type(r["year"]) is int and 1000 <= r["year"] <= 2100,
                    "Проверьте год",
                )
                clean(r["text"])
            if "object" in r:
                require(
                    r["object"] in objects
                    and r.get("place", objects[r["object"]]["place"])
                    == objects[r["object"]]["place"],
                    "Неизвестный объект или другое место",
                )
            for key in ("person", "recipient"):
                if key in r:
                    require(r[key] in book.people, "Человек отсутствует в книге")
            if "media" in r:
                require(
                    type(r["media"]) is int and 0 <= r["media"] < len(book.d["media"]),
                    "Неизвестная иллюстрация",
                )
            if "press" in r:
                require(r["press"] in press, "Неизвестная публикация")
            if table == "objects":
                clean(r["title"])
                require(r["kind"] in KINDS, "Вид имущества не определён")
                for k in FEATURES:
                    if k in r:
                        clean(r[k])
            elif table == "events":
                require(
                    "object" in r and r["action"] in ACTIONS and r["stage"] in STAGES,
                    "Проверьте событие и стадию",
                )
                require(
                    ("person" not in r and "role" not in r)
                    or ("person" in r and r.get("role") in ROLES),
                    "Укажите человека и его роль",
                )
                if r["action"] == "владение":
                    require(
                        r.get("role") in {"владелец", "совладелец"},
                        "Укажите владельца и основание",
                    )
                if r["action"] in DEEDS and "recipient" in r:
                    require(
                        r.get("role") in {"владелец", "совладелец"},
                        "Укажите лицо, от которого переходит право",
                    )
                if "successor" in r:
                    successor = r["successor"]
                    require(
                        successor in objects
                        and successor != r["object"]
                        and r["action"] == "реорганизация",
                        "Проверьте правопреемника",
                    )
                require(
                    type(r.get("explicit", False)) is bool,
                    "Проверьте отметку о прямом указании",
                )
                if "recipient" in r:
                    require(
                        r["action"] in DEEDS | {"завещание"}
                        and "person" in r
                        and r["person"] != r["recipient"],
                        "Проверьте обе стороны передачи",
                    )
                if r.get("role") in {"владелец", "совладелец"} or "recipient" in r:
                    require(
                        r["category"] in {"record", "lead", "conflict"}
                        and r.get("basis"),
                        "Нужно основание владения или передачи",
                    )
                    clean(r["basis"])
                    if r["category"] == "record":
                        require(
                            r.get("explicit") is True
                            and book.audit.groups(r, "record"),
                            "Требуется прямое указание документа",
                        )
                if "quantity" in r:
                    q = r["quantity"]
                    measure(
                        q["amount"],
                        q["unit"],
                        r["year"],
                        q.get("system"),
                        q.get("standard", False),
                    )
            elif table == "ranks":
                require(
                    "person" in r and r["topic"] in GUIDE,
                    "Укажите человека и направление",
                )
                clean(r["literal"])
                if re.search(
                    r"\b(?:кулак|бедняк|середняк|кулацк\w*|бедняцк\w*|середняцк\w*)\b",
                    fold(r["literal"]),
                ):
                    require(
                        r["category"] == "record" and r.get("authority"),
                        "Для административной характеристики нужен документ и его составитель",
                    )
                    clean(r["authority"])
                if r["category"] == "record":
                    require(
                        r.get("explicit") is True, "Не выводите сословие из имущества"
                    )
            elif table == "surveys":
                require(
                    r["category"] == "record" and isinstance(r["rows"], list),
                    "Нужны первичные строки дворов",
                )
                clean(r["scope"])
                for line in r["rows"]:
                    clean(line["locator"])
                compare_farms(r)
            else:
                require(
                    r["unit"] in MONEY and r["category"] == "record",
                    "Проверьте цену и основание",
                )
                clean(r["scale"])
                clean(r["label"])
                measure(r["amount"], r["unit"], r["year"], r["system"])
    for price in data.get("prices", []):
        if "compare" in price:
            index = keyed(data["prices"])
            require(
                price["compare"] in index and price["compare"] != price["id"],
                "Нужна отдельная цена сравнения",
            )
            compare(price, index[price["compare"]])


def matches(objects):
    # Один адрес способен обозначать и лавку, и дом. Не сливаем объекты.
    groups = defaultdict(list)
    for r in objects:
        groups[r["place"], r["kind"]].append(r)
    for rows in groups.values():
        for a, b in combinations(rows, 2):
            same = []
            different = []
            for k, label in {"title": "название", **FEATURES}.items():
                if a.get(k) and b.get(k):
                    (same if fold(a[k]) == fold(b[k]) else different).append(label)
            if same:
                yield {
                    "a": a["id"],
                    "b": b["id"],
                    "same": same,
                    "different": different,
                    "check": "Сопоставить планы, границы и соседей по обоим источникам",
                }


def relation_clues(sentence):
    # Личные имена после обозначений родства сохраняем в исходном падеже.
    # Фрагмент «дочь Нина» не подтверждает, чья она дочь.
    for m in RELATIVE.finditer(sentence):
        part = sentence[m.end() :]
        candidate = re.match(
            r"\s*[,—:–-]?\s*([А-ЯЁІѢ][а-яёіѣъ-]+(?:\s+[А-ЯЁІѢ][а-яёіѣъ-]+){0,2})",
            part + " ",
        )
        yield m[0], candidate[1].strip() if candidate else None


def analyze(data, book):
    events = sorted(data.get("events", []), key=lambda r: r["year"])
    issues = []
    owners = []
    inheritance = []
    kin = []
    quantities = []
    exclusive = defaultdict(set)
    closed = {}
    for r in events:
        obj = r["object"]
        year = r["year"]
        pid = r.get("person")

        def warn(reason, row=r):
            issues.append(
                {"event": row["id"], "object": row["object"], "reason": reason}
            )

        if r["category"] in ("lead", "conflict"):
            warn(r["verify"])
        if r["action"] in INHERIT:
            # Грамматическое родство может относиться к другому участнику документа.
            # Сохраняем предложение целиком и не назначаем людей по встреченному слову.
            for sentence in re.split(r"(?<=[.!?])\s+|\n", r["text"]):
                for term, candidate in relation_clues(sentence):
                    kin.append(
                        {
                            "event": r["id"],
                            "term": term,
                            "name": candidate,
                            "fragment": sentence,
                            "check": "Установить обоих участников, проверить по метрике",
                        }
                    )
        if "quantity" in r:
            q = r["quantity"]
            quantities.append(
                dict(
                    event=r["id"],
                    **measure(
                        q["amount"],
                        q["unit"],
                        year,
                        q.get("system"),
                        q.get("standard", False),
                    ),
                )
            )
        if r["category"] != "record":
            continue
        # Год смерти не уточняет порядок событий внутри этого года.
        # Наследство может перейти после смерти наследодателя. Его нельзя
        # представлять действующим владельцем на дату ввода наследника.
        impossible = False
        estate_after_death = False
        for key in ("person", "recipient"):
            if key not in r:
                continue
            p = book.people[r[key]]
            born = parse_estimate(p.get("born", "")).first
            died = parse_estimate(p.get("died", "")).last
            if born and born.year > year:
                warn(
                    "Получатель родился позднее передачи"
                    if key == "recipient"
                    else "Человек родился позднее события"
                )
                impossible = True
            if died and died.year < year:
                if key == "person" and r["action"] == "наследование":
                    estate_after_death = True
                elif (
                    key == "recipient"
                    or r["action"]
                    in {
                        "работа",
                        "избрание",
                        "назначение",
                        "аренда",
                        "приём",
                        "владение",
                        "завещание",
                        *DEEDS,
                    }
                    or r.get("role") in {"владелец", "совладелец"}
                ):
                    warn(
                        "Проверьте дату смерти получателя"
                        if key == "recipient"
                        else "Личная деятельность после смерти"
                    )
                    impossible = True
        if impossible:
            continue
        if r["stage"] not in {"исполнение", "упоминание"}:
            continue
        if (
            obj in closed
            and r["action"] in {"работа", "приём", "аренда", "налог", "назначение"}
            and closed[obj] < year
        ):
            warn(
                "Деятельность после закрытия, проверить возобновление или другой объект"
            )
        if r["action"] == "закрытие" and r["stage"] == "исполнение":
            closed[obj] = year
        if r["action"] == "основание" and r["stage"] == "исполнение":
            closed.pop(obj, None)
        if not estate_after_death and r.get("role") in {"владелец", "совладелец"}:
            owners.append(
                {
                    "object": obj,
                    "event": r["id"],
                    "year": year,
                    "person": pid,
                    "role": r["role"],
                }
            )
            if r["role"] == "владелец":
                exclusive[obj, year].add(pid)
                if len(exclusive[obj, year]) > 1:
                    warn("Разные владельцы за год, проверить доли и даты перехода")
        if r["action"] in DEEDS and "recipient" in r and r["stage"] == "исполнение":
            inheritance.append(
                {
                    "event": r["id"],
                    "object": obj,
                    "year": year,
                    "action": r["action"],
                    "giver": pid,
                    "recipient": r["recipient"],
                    "share": r.get("share", "Доля не указана"),
                }
            )
    prices = keyed(data.get("prices", []))
    # Доход или торговля не дают основания повышать сословие.
    last = {}
    ranks = []
    for r in sorted(data.get("ranks", []), key=lambda r: r["year"]):
        if r["category"] != "record":
            continue
        p = r["person"]
        if p in last and fold(last[p]["literal"]) != fold(r["literal"]):
            ranks.append(
                {
                    "person": p,
                    "previous": last[p]["id"],
                    "record": r["id"],
                    "year": r["year"],
                    "check": "Разные формулировки. Проверить акт перечисления и дату.",
                }
            )
        last[p] = r
    return {
        "matches": list(matches(data.get("objects", []))),
        "owners": owners,
        "rank_changes": ranks,
        "transfers": inheritance,
        "kin": kin,
        "issues": issues,
        "measures": quantities,
        "comparisons": [
            v for batch in data.get("surveys", []) for v in compare_farms(batch)
        ],
        "equivalents": [
            {
                "price": r["id"],
                "base": r["compare"],
                "ratio": compare(r, prices[r["compare"]]),
            }
            for r in prices.values()
            if r.get("compare") in prices
        ],
        "timeline": [
            {
                "object": r["object"],
                "event": r["id"],
                "year": r["year"],
                "action": r["action"],
                "stage": r["stage"],
                "successor": r.get("successor"),
                "category": r["category"],
                "refs": r["refs"],
            }
            for r in events
        ],
    }
