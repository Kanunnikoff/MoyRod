"""Повторный поиск после уточнения сведений. Совпадения сохраняют статус подсказок."""

import json
import re
from copy import deepcopy

from evidence import require, valid_id
from names import fold
from workspace import safe


def scan(folder, data, terms):
    # Возвращаем указатели вместо содержимого частных расшифровок.
    require(
        isinstance(terms, list)
        and terms
        and all(isinstance(x, str) and x.strip() for x in terms),
        "Укажите поисковые формы",
    )
    forms = {s: re.compile(r"(?<!\w)" + re.escape(fold(s)) + r"(?!\w)") for s in terms}

    def visit(item, where):
        if isinstance(item, str):
            text = fold(item)
            for term, pattern in forms.items():
                if pattern.search(text):
                    yield {"term": term, "at": where}
        elif isinstance(item, list):
            for i, v in enumerate(item):
                yield from visit(v, f"{where}/{i}")
        elif isinstance(item, dict):
            for k, v in item.items():
                yield from visit(v, f"{where}/{k}")

    yield from visit(data, "family")
    for path in sorted(safe(folder, "notes/scans").glob("*.json")):
        require(not path.is_symlink(), "Ссылка среди расшифровок")
        yield from visit(json.loads(path.read_bytes()), "scans/" + path.name)


def changes(data, proposal):
    """Копируем только разрешённые поля из проверенной выписки. Родство автоматом не меняем."""
    source = proposal["source"]
    code = source["id"]
    require(
        valid_id(code) and code not in {s["id"] for s in data["sources"]},
        "Источник уже внесён или указан неверно",
    )
    require(
        source["kind"] == "record"
        and valid_id(source["origin"])
        and set(source) == {"id", "title", "origin", "kind", "locator"},
        "Нужна обезличенная ссылка на документ",
    )
    new = deepcopy(data)
    new["sources"].append(source)
    people = {p["id"]: p for p in new["people"]}
    delta = []
    for item in proposal["findings"]:
        pid, field, value = item["person"], item["field"], item["value"]
        require(
            pid in people
            and field in {"name", "born", "died", "married", "fact"}
            and value.strip(),
            "Проверьте человека, поле и значение",
        )
        person = people[pid]
        old = person.get(field)
        current = person.get("evidence", {}).get(field, person)
        refs = [code]
        fact = {"category": "record", "refs": refs}
        if field == "fact":
            person.setdefault("facts", []).append({**fact, "text": value})
            action = "сведение"
        elif old and old != value:
            refs.extend(current["refs"])
            person.setdefault("facts", []).append(
                {
                    "category": "conflict",
                    "text": item["explanation"] + " · " + old + " / " + value,
                    "refs": list(dict.fromkeys(refs)),
                    "verify": item["verify"],
                }
            )
            action = "противоречие"
        elif old:
            person.setdefault("facts", []).append(
                {**fact, "text": item["explanation"] + " · " + value}
            )
            action = "дополнительное свидетельство"
        else:
            person[field] = value
            person.setdefault("evidence", {})[field] = fact
            action = "добавление"
        delta.append(
            {
                "person": pid,
                "field": field,
                "before": old,
                "after": value,
                "action": action,
            }
        )
    new["log"].append(
        {
            "date": proposal["date"],
            "title": source["title"],
            "text": proposal["summary"],
            "category": "record",
            "refs": [code],
            "next": proposal["next"],
        }
    )
    return new, delta
