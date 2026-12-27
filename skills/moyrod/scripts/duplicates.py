"""Сходство вопросов даёт подсказку. Автоматического объединения нет."""

import re

from names import fold


def words(value):
    return set(re.findall(r"[а-яa-z0-9]+", fold(value)))


def suggest(target, history, details):
    found = []
    for key, old in history.items():
        if key == target.get("request_id"):
            continue
        meta = details.get(key, {})
        same = []
        different = []
        for field, label in (
            ("institution", "адресат"),
            ("place", "место"),
            ("document", "вид"),
            ("signature", "шифр"),
            ("period", "период"),
        ):
            a, b = target.get(field), old.get(field) or meta.get(field)
            if a and b:
                (same if fold(a) == fold(b) else different).append(label)
        if "период" in different:

            def years(text):
                return [int(n) for n in re.findall(r"\b[12]\d{3}\b", text)]

            left = years(target["period"])
            right = years(old.get("period") or meta["period"])
            if (
                left
                and right
                and max(min(left), min(right)) <= min(max(left), max(right))
            ):
                same.append("пересечение лет")
        if (
            set(re.split("[,; ]+", target.get("person_ids", "")))
            & set(re.split("[,; ]+", old.get("person_ids", "")))
        ) - {""}:
            same.append("человек")
        elif {fold(x) for x in target.get("names", [])} & {
            fold(x) for x in meta.get("names", [])
        }:
            same.append("вариант имени")
        a, b = words(target.get("question", "")), words(old["question"])
        if a and len(a & b) / len(a | b) >= 0.65:
            same.append("вопрос")
        if (
            not {"человек", "вариант имени", "шифр", "вопрос"}.intersection(same)
            and len(same) < 3
        ):
            continue
        status = fold(old["status"])
        if status == "отложено":
            step = "Отложено. Сверить ограничения"
        elif "адресат" in different:
            step = "Проверить ответ и полномочия другого учреждения"
        elif "адресат" not in same:
            step = "Уточнить адресата"
        elif different or "вопрос" not in same or "человек" not in same:
            step = "Сверить отличия и дополнить прежнюю цепочку"
        elif status in {
            "ожидаем ответ",
            "отправлено",
            "зарегистрировано",
            "доставлено",
        }:
            step = "Дождаться ответа"
        else:
            step = "Сначала проверить прежний результат"
        found.append(
            {
                "id": key,
                "matches": same,
                "differences": different,
                "step": step,
                "thread": old.get("thread_ref", ""),
                "answer": old.get("answer", ""),
            }
        )
    return sorted(found, key=lambda x: -len(x["matches"]))
