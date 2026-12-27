"""Проверка утверждений, независимости источников, версий и полноты просмотра."""

import re
import unicodedata
from collections import Counter
from datetime import date

from chronology import UNKNOWN, Limits, check_lifetime, check_parent, parse_estimate

SCHEMA = "1.2"
CATEGORIES = {
    "record": "Документ",
    "family": "Семейное свидетельство",
    "lead": "Гипотеза",
    "context": "Исторический контекст",
    "conflict": "Противоречие",
}
DECISIONS = {
    "open": "Проверяется",
    "rejected": "Опровергнуто",
    "confirmed": "Подтверждено",
}
STATES = {
    "read": "Прочитано",
    "partial": "Частично",
    "blocked": "Нет доступа",
    "unreadable": "Неразборчиво",
    "blank": "Пустой кадр",
}
ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def valid_id(value):
    return isinstance(value, str) and ID.fullmatch(value)


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def parts(numbers):
    """Сжимаем пробелы в нумерации без вывода тысяч отдельных номеров."""
    ranges = []
    for n in sorted(numbers):
        if ranges and ranges[-1][1] + 1 == n:
            ranges[-1][1] = n
        else:
            ranges.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in ranges)


class Coverage:
    """Одна серия кадров. Номера считаются от единицы в пределах серии."""

    def __init__(self, row, sources):
        self.source = row["source"]
        require(self.source in sources, "Неизвестный источник кадров")
        self.total = row["total"]
        require(
            type(self.total) is int and 0 < self.total <= 1_000_000,
            "Недопустимое число кадров",
        )
        roles = row["roles"]
        require(
            isinstance(roles, list)
            and roles
            and all(isinstance(r, str) and r.strip() for r in roles)
            and len(set(roles)) == len(roles),
            "Задайте проверяемые графы без повторов",
        )
        self.roles = dict.fromkeys(roles, 0)
        self.counts = Counter()
        self.frames = {}
        done = set()
        for frame in row["frames"]:
            n, status = frame["n"], frame["status"]
            require(
                type(n) is int and 1 <= n <= self.total and n not in self.frames,
                f"{self.source} · повтор или неверный номер кадра",
            )
            require(status in STATES, f"Кадр {n} · неизвестный статус")
            require(
                isinstance(frame["result"], str) and frame["result"].strip(),
                f"Кадр {n} · укажите результат",
            )
            read = frame.get("roles", [])
            require(
                isinstance(read, list)
                and len(read) == len(set(read))
                and set(read) <= self.roles.keys(),
                f"Кадр {n} · неверный перечень граф",
            )
            if status in {"read", "partial"}:
                require(
                    all(
                        isinstance(frame.get(k), str) and frame[k].strip()
                        for k in ("leaf", "section")
                    ),
                    f"Кадр {n} · укажите лист и раздел",
                )
            else:
                require(not read, f"Кадр {n} · нет подтверждения чтения граф")
            if status == "read":
                require(
                    set(read) == self.roles.keys(), f"Кадр {n} · проверены не все графы"
                )
            if status in {"read", "blank"}:
                done.add(n)
            self.frames[n] = frame
            self.counts[status] += 1
            for role in read:
                self.roles[role] += 1
        self.pending = set(range(1, self.total + 1)).difference(done)
        self.missing = self.total - len(self.frames)
        require(
            "complete" not in row or row["complete"] is (not self.pending),
            f"{self.source} · заявленная полнота расходится с ведомостью кадров",
        )

    def summary(self):
        counts = [f"{STATES[k]} — {self.counts[k]}" for k in STATES if self.counts[k]]
        if self.missing:
            counts.append(f"Без отметки — {self.missing}")
        return (
            f"{self.source} · всего {self.total}. "
            + ". ".join(counts)
            + ". "
            + (
                "Осталось проверить — " + parts(self.pending)
                if self.pending
                else "Все кадры проверены"
            )
        )


class Evidence:
    def __init__(self, data, people, sources):
        self.sources = sources
        self.strict = (
            "schema" in data
            or any("origin" in src for src in sources.values())
            or any("method" in edge for edge in data["links"])
        )
        require(
            not self.strict or data.get("schema") in {"1.1", SCHEMA},
            "Неизвестная версия формата",
        )
        self.warnings = []
        self.origins = {}
        self.latest = {}
        if not self.strict:
            self.warnings.append(
                "Формат 1.0. У старых записей нет обязательных категорий и обоснований. Проверьте их вручную."
            )
        self.check_sources()
        errors = []
        dates = {}
        limits = Limits(**data.get("limits", {}))
        require(
            all(type(v) is int and v >= 0 for v in vars(limits).values())
            and limits.min_parent_age <= limits.max_parent_age,
            "Проверьте пороги хронологии",
        )
        for pid, person in people.items():
            self.fact(person)
            for fact in person.get("facts", []):
                self.fact(fact)
            for field in ("name", "born", "died", "married"):
                if person.get(field):
                    item = person.get("evidence", {}).get(field, person)
                    if item is not person:
                        self.fact(item)
                    if item.get("category") in {"lead", "conflict"}:
                        require(
                            field in person.get("uncertain", []),
                            f"{pid} · отметьте сомнительное поле {field}",
                        )
            require(
                all(
                    k in {"name", "born", "died", "married"} and person.get(k)
                    for k in person.get("evidence", {})
                ),
                f"{pid} · неизвестное поле оценки",
            )
            spans = []
            for key in ("born", "died"):
                raw = person.get(key, "")
                value = (
                    UNKNOWN
                    if key in person.get("uncertain", [])
                    else parse_estimate(raw)
                )
                if raw and value == UNKNOWN:
                    self.warnings.append(f"{pid} · {key} требует ручной сверки")
                spans.append(value)
            dates[pid] = spans
            check_lifetime(pid, *spans, limits, errors, self.warnings)
        for item in data["entries"]:
            self.fact(item)
        for link in data["links"]:
            self.proof(link)
            # В книге parent обозначает прямое происхождение. Для усыновления
            # и опеки используются самостоятельные типы связей.
            if link["kind"] == "parent":
                a, b = link["a"], link["b"]
                check_parent(
                    f"{a} → {b}", *dates[a], dates[b][0], limits, errors, self.warnings
                )
        require(not errors, "\n".join(errors))
        self.history(data.get("hypotheses", []), people)
        self.series = {}
        for row in data.get("coverage", []):
            group = Coverage(row, sources)
            require(group.source not in self.series, "Повтор серии кадров")
            self.series[group.source] = group

    def check_sources(self):
        seen = {}
        locations = set()
        for key, src in self.sources.items():
            group = src.get("origin")
            if self.strict or group is not None:
                require(valid_id(group), f"{key} · нужен код происхождения")
                require(
                    src.get("kind") in {"record", "family", "context", "index", "copy"},
                    f"{key} · укажите вид источника",
                )
            self.origins[key] = group
            # Один снимок и его указатель могут называться по-разному.
            # Равенство заголовка и шифра выявляет точный повтор, а зависимости
            # при разных описаниях задаёт исследователь через origin.
            signature = (norm(src["title"]), norm(src["locator"]))
            if not self.strict:
                continue
            require(
                signature not in seen, f"{key} · повтор источника {seen.get(signature)}"
            )
            seen[signature] = key
            if src.get("url"):
                location = (src["url"].strip(), norm(src["locator"]))
                require(location not in locations, f"{key} · повтор адреса и шифра")
                locations.add(location)

    def groups(self, item, kind=None):
        refs = item["refs"]
        require(
            isinstance(refs, list)
            and refs
            and all(r in self.sources for r in refs)
            and len(set(refs)) == len(refs),
            "Проверьте ссылки на источники и повторы",
        )
        return {
            self.origins[k]
            for k in refs
            if self.origins[k] and (kind is None or self.sources[k].get("kind") == kind)
        }

    def fact(self, item):
        self.groups(item)
        category = item.get("category")
        if not self.strict and category is None:
            return
        require(category in CATEGORIES, "Укажите категорию утверждения")
        if category in {"record", "family"}:
            require(
                self.groups(item, category),
                "Для категории нужен соответствующий источник",
            )
        if category == "conflict":
            require(len(item["refs"]) >= 2, "Приведите обе стороны противоречия")
        if category in {"lead", "conflict"}:
            require(
                isinstance(item.get("verify"), str) and item["verify"].strip(),
                "Укажите способ проверки версии или противоречия",
            )

    def proof(self, link):
        self.groups(link)
        if not self.strict and "method" not in link:
            return
        require(
            link.get("method") in {"direct", "indirect"}
            and isinstance(link.get("reason"), str)
            and link["reason"].strip(),
            "Укажите способ и обоснование родства",
        )
        required = 1 if link["method"] == "direct" else 2
        require(
            len(self.groups(link, "record")) >= required,
            f"{link['a']} → {link['b']} · недостаточно независимых документов ({required})",
        )

    def history(self, rows, people):
        seen = set()
        for row in rows:
            topic, key = row["topic"], row["id"]
            require(
                valid_id(topic) and valid_id(key) and key not in seen,
                "Неверный код версии или повтор",
            )
            seen.add(key)
            previous = self.latest.get(topic)
            require(
                row.get("supersedes") == (previous["id"] if previous else None),
                f"{key} · нужна ссылка на последнее решение по вопросу",
            )
            require(
                date.fromisoformat(row["date"]).isoformat() == row["date"],
                "Дата решения в формате ГГГГ-ММ-ДД",
            )
            require(
                not previous or row["date"] >= previous["date"],
                "Нарушен порядок пересмотра",
            )
            require(
                row["status"] in DECISIONS
                and set(row.get("people", [])) <= people.keys(),
                "Проверьте решение и участников",
            )
            require(
                all(
                    isinstance(row.get(k), str) and row[k].strip()
                    for k in ("text", "reason", "next")
                ),
                "Укажите версию, основания и следующий шаг",
            )
            self.groups(row)
            if row["status"] == "confirmed":
                self.proof(dict(row, a=topic, b=key))
            self.latest[topic] = row
