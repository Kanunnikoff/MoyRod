"""Подсказки для чтения письма. Несколько разных выводов в одном сообщении допустимы."""

import re

from evidence import require

RULES = [
    (
        "не найдено",
        r"не (?:были )?(?:обнаруж|найден|выявлен)|no (?:records|results)|nicht gefunden",
        "Уточнить просмотренные годы, дела и варианты имени",
    ),
    (
        "не поступало",
        r"не (?:поступ|передавал|передан)",
        "Найти фактического хранителя",
    ),
    (
        "утрата",
        r"не сохрани|утрачен|уничтожен",
        "Проверить акт утраты, вторые экземпляры и заменяющие фонды",
    ),
    (
        "уточнение",
        r"уточн|недостаточно сведений|сообщите",
        "Подготовить уточнение в той же цепочке",
    ),
    (
        "документы",
        r"паспорт|подтвержд\w* родств|копи\w* свидетельства",
        "Уточнить требования и безопасный канал",
    ),
    (
        "другое учреждение",
        r"направлен\w* в |обратит[еь]|перенаправ",
        "Проверить адресата и факт регистрации",
    ),
    (
        "стоимость",
        r"(?<!бес)платн|стоимост|сч[её]т\b|\d\s*(?:руб|₽|eur|€|usd)",
        "Сверить объём, цену и альтернативы",
    ),
    ("регистрация", r"зарегистрирован|входящ\w+ №", "Сверить входящий номер"),
    (
        "вложение",
        r"прилага|приложен|во вложении",
        "Сверить наличие и прочитать документы",
    ),
]


def inspect_text(text):
    hints = []
    own = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(">"):
            continue
        own.append(line)
        for tag, pattern, step in RULES:
            if re.search(pattern, line, re.IGNORECASE):
                hints.append({"line": i, "possible": tag, "next": step})
    text = "\n".join(own)
    years = sorted(set(re.findall(r"\b(?:1[5-9]|20)\d\d\b", text)))
    codes = re.findall(
        r"\b(?:ф(?:онд[аеу]?)?|оп(?:ис[ьи])?|д(?:ел[оаеу])?|л(?:ист[аеу]?)?)\.?\s*№?\s*(?:[А-Яа-я]{1,3}-)?\d+(?:[/-]\d+)*[а-яА-Я]?\b",
        text,
        re.IGNORECASE,
    )
    return {"review": True, "hints": hints, "years": years, "references": codes}


def review(answers, current, sources):
    grouped = {}
    for r in answers:
        key = (r["message"].strip(), r["request"].strip())
        require(
            key not in grouped and key[1] in current and key[0].strip(),
            "Повтор или неизвестный вопрос ответа",
        )
        require(
            r["coverage"].strip() and r["result"].strip() and r["next"].strip(),
            "Опишите границы, вывод и следующий шаг",
        )
        require(set(r.get("refs", [])) <= sources.keys(), "Неизвестный источник ответа")
        grouped[key] = r
    return grouped
