"""Наблюдения из источников и проверяемые вопросы. Анализ никогда не меняет дерево."""

from collections import defaultdict, deque
from datetime import date
from math import isfinite

from chronology import Span, parse_estimate
from dating import birth_window, period
from evidence import require, valid_id
from geography import check_geography
from holdings import verify
from names import Names, fold
from planner import schedule

TYPES = (
    "memories",
    "press",
    "formations",
    "theories",
    "fates",
    "places",
    "events",
    "spellings",
    "households",
    "survey",
    "questions",
    "compare",
    "dictionary",
    "surnames",
    "gap_years",
    "branches",
    "routes",
    "connections",
    "parishes",
    "repositories",
    "holdings",
    "targets",
)
MATRIX = {
    "read": "Проверено",
    "partial": "Частично",
    "blocked": "Нет доступа",
    "lost": "Утрата подтверждена",
    "unknown": "Не выяснено",
    "listed": "В описи",
    "available": "Доступны снимки",
    "disputed": "Сверить утрату",
}
FAMILY = {"parent": ("дети", "родители"), "partner": ("супруги", "супруги")}
FIELD_LABELS = (
    "родители",
    "супруги",
    "дети",
    "место",
    "приход",
    "двор",
    "сословие",
    "профессия",
    "окружение",
    "соседи",
)
ROLES = {
    "отец": "родители",
    "мать": "родители",
    "ребенок": "дети",
    "супруг": "супруги",
    "супруга": "супруги",
    "сосед": "соседи",
    "соседка": "соседи",
}
CHECKS = {
    "родители": "сведения об обоих родителях",
    "супруги": "запись о браке",
    "дети": "состав семьи по годам",
    "двор": "переход между ревизиями",
    "место": "место жительства в год события",
    "приход": "приходскую принадлежность",
    "имя": "полное имя",
    "фамилия": "фамилию до брака",
    "отчество": "полное отчество",
    "рождение": "дату рождения по подлиннику",
    "окружение": "поручителей и восприемников",
    "соседи": "соседние дворы",
    "профессия": "приказ о назначении",
    "сословие": "сословие и переходы",
}
HEADINGS = (
    "name",
    "parish",
    "faith",
    "volost",
    "district",
    "province",
    "council",
    "region",
    "republic",
    "country",
    "archive",
    "note",
    "stan",
    "territory",
    "municipality",
)


def interval(spans):
    left = max((s.first for s in spans if s.first), default=None)
    right = min((s.last for s in spans if s.last), default=None)
    return None if left and right and left > right else Span(left, right)


class Research:
    def __init__(self, book, clean):
        self.book = book
        self.people = book.people
        self.clean = clean
        self.raw = book.d.get("research", {})
        require(
            isinstance(self.raw, dict) and set(self.raw) <= set(TYPES),
            "Неизвестный раздел исследования",
        )
        self.life = defaultdict(list)
        self.events = defaultdict(list)
        self.traits = defaultdict(lambda: defaultdict(set))
        self.network = defaultdict(lambda: defaultdict(list))
        self.homes = defaultdict(list)
        self.windows = defaultdict(list)
        self.notes = defaultdict(list)
        self.matrix = defaultdict(dict)
        self.tasks = []
        self.pairs = []
        self.places = {}
        self.references = defaultdict(set)
        self.names = None
        if book.d.get("schema") != "1.2":
            require(not self.raw, "Для исследования используйте формат 1.2")
            return
        self.validate()
        self.names = Names(
            self.people,
            self.raw.get("spellings", []),
            self.raw.get("dictionary", []),
            self.raw.get("surnames", []),
        )
        self.catalogue()
        self.observations()
        self.audit()
        self.survey()
        check_geography(self)
        verify(self)
        self.pairs = [
            self.compare(a, b) for a, b in self.names.pairs(self.raw.get("compare", []))
        ]
        self.pairs.sort(key=lambda r: -r["order"])
        self.tasks = self.priorities()

    def validate(self):
        def check_text(x):
            if isinstance(x, str):
                self.clean(x)
            elif isinstance(x, list):
                for value in x:
                    check_text(value)
            elif isinstance(x, dict):
                for value in x.values():
                    check_text(value)

        check_text(self.raw)
        require(
            all(isinstance(v, list) for k, v in self.raw.items() if k != "gap_years"),
            "Разделы исследования должны быть списками",
        )
        for name in TYPES:
            if name not in {"gap_years", "dictionary", "compare", "surnames"}:
                for row in self.raw.get(name, []):
                    if name in {"events", "spellings", "households"}:
                        self.book.audit.fact(row)
                    elif (
                        name != "survey"
                        or row.get("state") != "unknown"
                        or row.get("refs")
                    ):
                        self.book.audit.groups(row)
                    if name in {"events", "spellings", "questions"}:
                        require(row["person"] in self.people, "Неизвестный участник")
                    if name in {"spellings", "events", "questions"}:
                        self.clean(row["text"])
        self.gap = self.raw.get("gap_years", 10)
        require(
            type(self.gap) is int and self.gap > 0,
            "Задайте положительный интервал для пробелов",
        )

    def catalogue(self):
        for place in self.raw.get("places", []):
            key = place["id"]
            require(
                valid_id(key) and key not in self.places,
                "Повтор или неверный код места",
            )
            self.clean(place["name"])
            require(
                isinstance(place.get("aliases", []), list),
                "Названия места должны быть списком",
            )
            if "lat" in place or "lon" in place:
                for dim, limit in (("lat", 90), ("lon", 180)):
                    value = place[dim]
                    require(
                        type(value) in {float, int}
                        and isfinite(value)
                        and abs(value) <= limit,
                        "Проверьте координаты",
                    )
                self.clean(place["precision"])
            for era in place.get("history", []):
                self.book.audit.groups(era)
                require(
                    type(era["from"]) is int
                    and type(era["to"]) is int
                    and 1 <= era["from"] <= era["to"] <= 9999,
                    "Проверьте границы периода",
                )
                self.clean(era["name"])
                require(
                    set(era) <= set(HEADINGS) | {"from", "to", "refs"},
                    "Неизвестное поле истории места",
                )
            self.places[key] = place

    def locate(self, pid, row, span):
        site = row.get("place")
        if not site:
            return
        require(site in self.places, "Неизвестное место события")
        self.traits[pid]["место"].add(site)
        for era in self.places[site].get("history", []):
            if (
                era["from"] <= span.first.year
                and era["to"] >= span.last.year
                and era.get("parish")
            ):
                self.traits[pid]["приход"].add(fold(era["parish"]))
                self.references[pid].update(era["refs"])

    def observe(self, pid, row, info):
        self.references[pid].update(row["refs"])
        for attr, label in (("occupation", "профессия"), ("estate", "сословие")):
            if attr in info:
                self.traits[pid][label].add(fold(info[attr]))
        if "age" in info:
            self.windows[pid].append((birth_window(row, info["age"]), row, info["age"]))

    def observations(self):
        for pid, p in self.people.items():
            self.references[pid].update(p["refs"])
            for info in p.get("evidence", {}).values():
                self.references[pid].update(info["refs"])
        for r in self.raw.get("spellings", []):
            self.references[r["person"]].update(r["refs"])
        for edge in self.book.d["links"]:
            if edge["kind"] in FAMILY:
                a, b = edge["a"], edge["b"]
                x, y = FAMILY[edge["kind"]]
                self.traits[a][x].add(b)
                self.traits[b][y].add(a)
                for who in (a, b):
                    self.references[who].update(edge["refs"])
        seen = set()
        for row in self.raw.get("events", []):
            pid = row["person"]
            require(
                valid_id(row["id"]) and row["id"] not in seen,
                "Повтор или неверный код события",
            )
            seen.add(row["id"])
            span = period(row)
            require(
                type(row.get("presence", False)) is bool, "Укажите присутствие явно"
            )
            self.events[pid].append((span, row))
            self.life[pid].append((span.first, row, ""))
            self.locate(pid, row, span)
            self.observe(pid, row, row)
            recorded = set()
            for role in row.get("roles", []):
                other, label = role["person"], role["role"]
                require(
                    other in self.people
                    and other != pid
                    and (other, label) not in recorded,
                    "Проверьте роль участника",
                )
                self.clean(label)
                recorded.add((other, label))
                self.life[other].append((span.first, row, label))
                self.network[pid][other].append((label, row))
                self.network[other][pid].append(("Основное лицо записи", row))
                self.references[other].update(row["refs"])
                self.traits[pid]["окружение"].add(other)
                self.traits[other]["окружение"].add(pid)
                if fold(label) in ROLES:
                    self.traits[pid][ROLES[fold(label)]].add(other)
        for row in self.raw.get("households", []):
            span = period(row)
            group = row["series"]
            require(
                valid_id(group) and row["place"] in self.places and row["members"],
                "Укажите серию, место и состав двора",
            )
            self.clean(row["number"])
            members = {}
            for member in row["members"]:
                pid = member["person"]
                require(
                    pid in self.people and pid not in members, "Проверьте состав двора"
                )
                self.clean(member["name"])
                members[pid] = member
                self.life[pid].append(
                    (span.first, row, "Двор " + row["number"] + " · " + member["name"])
                )
                self.observe(pid, row, member)
                self.locate(pid, row, span)
                # Совпадение номера в другой год или другой деревне не доказывает преемственность.
                self.traits[pid]["двор"].add((row["place"], span.first, row["number"]))
            self.homes[group].append((span, row, members))
        for rows in self.homes.values():
            rows.sort(key=lambda el: el[0].first)

    def birth(self, pid):
        person = self.people[pid]
        spans = [w for w, _, _ in self.windows.get(pid, [])]
        if "born" not in person.get("uncertain", []):
            spans.append(parse_estimate(person.get("born", "")))
        return interval(spans)

    def audit(self):
        from journeys import direct

        # Учитываем личные отметки атласа в проверке хронологии без
        # размножения событий и раскрытия закрытых записей в замечаниях.
        visits = defaultdict(list)
        for mark in (self.book.journal or {}).get("marks", []):
            if mark.get("include") is True and direct(mark):
                visits[mark["person"]].append(
                    (period(mark), {**mark, "id": "migration/" + mark["id"]})
                )
        for pid, person in self.people.items():
            if self.birth(pid) is None:
                self.notes[pid].append(
                    "Интервалы рождения не пересекаются. Проверить возраст, календарь и возможных тёзок."
                )
            for k, description in (("born", "Рождение"), ("died", "Смерть")):
                if person.get(k):
                    mark = " (?)" if k in person.get("uncertain", []) else ""
                    item = person.get("evidence", {}).get(k, person)
                    r = {
                        "date": person[k],
                        "refs": item["refs"],
                        "category": item["category"],
                        "verify": item.get("verify"),
                    }
                    stamp = parse_estimate(person[k]).first or (
                        date.min if k == "born" else date.max
                    )
                    self.life[pid].append((stamp, r, description + mark))
            if pid in self.life:
                self.life[pid].sort(key=lambda s: (s[0], s[2].startswith("Смерть")))
            # Учитываем также упоминания участника в чужих записях и дворах.
            # Они помогают заполнить пробел, но не означают личного присутствия.
            sequence = [
                (period(r), r)
                for _, r, _ in self.life.get(pid, [])
                if "id" in r or "series" in r
            ]
            sequence.extend(visits[pid])
            sequence.sort(key=lambda el: el[0].first)
            born, died = (
                parse_estimate(person.get(k, ""))
                if k not in person.get("uncertain", [])
                else Span()
                for k in ("born", "died")
            )
            active = []
            covered = None
            for span, row in sequence:
                if row.get("person") == pid and (
                    born.first
                    and born.first > span.last
                    or died.last
                    and died.last < span.first
                ):
                    self.notes[pid].append(
                        f"{row['id']} · событие за пределами жизни. Сверить личность и дату."
                    )
                if covered and span.first.year - covered.year > self.gap:
                    self.notes[pid].append(
                        f"Пробел между событиями · {covered.year}–{span.first.year}."
                    )
                covered = max(covered or span.last, span.last)
                active = [(s, r) for s, r in active if s.last >= span.first]
                if (
                    row.get("person") == pid
                    and row.get("place")
                    and row.get("presence") is True
                ):
                    for old, other in active:
                        if other["place"] != row["place"]:
                            self.notes[pid].append(
                                f"{other['id']} и {row['id']} · пересекающиеся даты в разных местах. Проверить точность и возможность поездки."
                            )
                    active.append((span, row))

    def compare(self, a, b):
        matches, issues, missing = [], [], []
        for key in ("фамилия", "имя", "отчество"):
            result = self.names.compare(a, b, key)
            if result == "нет данных":
                missing.append(key)
            elif result == "различается":
                issues.append(key)
            else:
                matches.append(key + " · " + result)
        left, right = self.birth(a), self.birth(b)
        if left is None or right is None:
            issues.append("рождение")
        elif not all(s.first or s.last for s in (left, right)):
            raw = [self.people[p].get("born") for p in (a, b)]
            if (
                all(raw)
                and all(parse_estimate(v).first for v in raw)
                and interval([parse_estimate(v) for v in raw]) is None
            ):
                issues.append("рождение")
            else:
                missing.append("рождение")
        elif interval([left, right]) is None:
            issues.append("рождение")
        else:
            matches.append("интервалы рождения совместимы")
        for key in FIELD_LABELS:
            x, y = self.traits[a][key], self.traits[b][key]
            if not x or not y:
                missing.append(key)
            elif x & y:
                matches.append(f"{key} · общих значений {len(x & y)}")
            else:
                issues.append(key)
        # Расхождение супругов или занятий совместимо с повторным браком или сменой работы.
        todo = list(dict.fromkeys(issues + missing + ["родители", "рождение"]))
        # Порядок проверки зависит от силы совпавших признаков. Число
        # служит только для сортировки, это не оценка вероятности родства.
        weights = {
            "родители": 5,
            "супруги": 5,
            "дети": 5,
            "имя": 3,
            "отчество": 3,
            "место": 3,
            "приход": 3,
            "двор": 3,
            "окружение": 2,
            "профессия": 2,
            "сословие": 2,
            "интервалы": 3,
        }
        order = sum(
            1 if "инициалы" in label else weights.get(label.split()[0], 1)
            for label in matches
        )
        return {
            "a": a,
            "order": order,
            "b": b,
            "matches": matches,
            "issues": issues,
            "missing": missing,
            "next": "Сверить " + " и ".join(CHECKS[k] for k in todo[:2]) + ".",
            "refs": sorted(self.references[a] | self.references[b]),
        }

    def survey(self):
        used = set()
        for row in self.raw.get("survey", []):
            site, year, kind = row["place"], row["year"], row["kind"]
            self.clean(kind)
            require(
                site in self.places and type(year) is int and 1 <= year <= 9999,
                "Проверьте место и год матрицы",
            )
            key = (year, kind)
            require(key not in self.matrix[site], "Повтор ячейки матрицы")
            state = row.get("state")
            if row.get("series"):
                require(
                    row["series"] not in used, "Для разных ячеек нужны отдельные серии"
                )
                used.add(row["series"])
                group = self.book.audit.series.get(row["series"])
                require(
                    group and group.source in row["refs"],
                    "Нет связанной ведомости кадров",
                )
                actual = (
                    "partial"
                    if group.pending or not row.get("full_scope") is True
                    else "read"
                )
                require(
                    state is None or state == actual,
                    "Полнота матрицы расходится с просмотром",
                )
                state = actual
            else:
                require(
                    state in MATRIX
                    and state not in {"read", "listed", "available", "disputed"},
                    "Для полного просмотра нужна ведомость кадров",
                )
            if state == "lost":
                require(
                    self.book.audit.groups(row, "record"), "Утрата требует документа"
                )
            if state != "unknown":
                self.clean(row["scope"])
            self.matrix[site][key] = (state, row)

    def priorities(self):
        # Сначала считаем минимальную дистанцию от корня по проверенным связям.
        depth = {self.book.root: 0}
        queue = deque(depth)
        while queue:
            pid = queue.popleft()
            for other, _, _ in self.book.kin[pid]:
                if other not in depth:
                    depth[other] = depth[pid] + 1
                    queue.append(other)
        tasks = []

        def add(pid, question, step, refs, opens=0, importance=1):
            distance = depth.get(pid, len(depth) + 1)
            rank = importance + min(3, opens) - min(distance, 4)
            priority = (
                "Очень высокий"
                if rank >= 4
                else "Высокий"
                if rank >= 2
                else "Средний"
                if rank >= 0
                else "Последующий"
            )
            why = (
                f"Связей до корня — {distance}"
                if pid in depth
                else "Кандидат вне дерева"
            )
            if opens:
                why += f" · следующих направлений — {opens}"
            tasks.append(
                {
                    "person": pid,
                    "text": question,
                    "step": step,
                    "why": why,
                    "rank": rank,
                    "priority": priority,
                    "refs": refs,
                }
            )

        for row in self.raw.get("questions", []):
            targets = row.get("unlocks", [])
            require(
                isinstance(targets, list) and len(set(targets)) == len(targets),
                "Укажите разные направления",
            )
            self.clean(row["next"])
            add(row["person"], row["text"], row["next"], row["refs"], len(targets), 3)
        for pid, p in self.people.items():
            if p["status"] == "candidate":
                add(
                    pid,
                    p["question"],
                    "Проверить личность отдельно от родства.",
                    p["refs"],
                )
                continue
            if len(self.book.parents[pid]) < 2:
                add(
                    pid,
                    "Не установлены оба родителя."
                    if not self.book.parents[pid]
                    else "Один из родителей неизвестен.",
                    "Проверить графу родителей в записи о рождении и сопоставить с браком.",
                    p["refs"],
                    2 - len(self.book.parents[pid]),
                    3,
                )
            if not p.get("born") or "born" in p.get("uncertain", []):
                add(
                    pid,
                    "Уточнить время рождения.",
                    "Сверить возраст по нескольким записям и найти запись о рождении.",
                    p["refs"],
                    1,
                )
            if "[" in p["name"] or len(p["name"].split()) < 3 or "." in p["name"]:
                add(
                    pid,
                    "Уточнить полное имя и фамилию при рождении.",
                    "Сопоставить записи о рождении и браке.",
                    p["refs"],
                    1,
                    2,
                )
            for issue in self.notes[pid]:
                add(
                    pid,
                    issue,
                    "Сопоставить даты и места в подлинниках.",
                    sorted(self.references[pid]),
                    0,
                    3,
                )
        for pair in self.pairs:
            if pair["issues"]:
                who = min(
                    (pair["a"], pair["b"]), key=lambda k: depth.get(k, len(depth) + 1)
                )
                add(
                    who,
                    f"Сверить записи {pair['a']} и {pair['b']}. Расхождения · "
                    + ", ".join(pair["issues"])
                    + ".",
                    pair["next"],
                    pair["refs"],
                    0,
                    2,
                )
        for item in self.book.audit.latest.values():
            if item["status"] == "open" and item.get("people"):
                add(item["people"][0], item["text"], item["next"], item["refs"], 0, 2)
        schedule(self, add)
        return sorted(tasks, key=lambda r: -r["rank"])
