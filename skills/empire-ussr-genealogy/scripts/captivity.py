"""Раздельный учёт пленных, гражданских лиц и послевоенных перемещений."""

from datetime import date

from names import roman

LABELS = {
    "capture": "Пленение",
    "pow": "Военнопленный",
    "internment": "Интернирование",
    "camp": "Лагерная запись",
    "labour": "Принудительный труд",
    "deportation": "Угон",
    "evacuation": "Эвакуация",
    "liberation": "Освобождение из плена или лагеря",
    "dp": "Учёт перемещённых лиц",
    "repatriation": "Документы о репатриации",
    "screening": "Проверочно-фильтрационные материалы",
    "return": "Подтверждение прибытия",
    "migration": "Переселение",
    "registration": "Регистрация",
}
FIELDS = {
    "camp": "Лагерь",
    "number": "Номер узника",
    "team": "Рабочая команда",
    "employer": "Предприятие",
    "zone": "Зона",
    "route": "Этап",
    "maiden": "Девичья фамилия",
    "nationality": "Гражданство в документе",
}
PRESENCE = {
    "capture",
    "pow",
    "labour",
    "liberation",
    "return",
    "migration",
    "evacuation",
    "deportation",
}


def variants(names, birth):
    # Каждая замена даёт лишь поисковый запрос. Исходное чтение остаётся неизменным.
    queries = set()
    for name in names:
        word = roman(name)
        queries.update([name, word])
        for old, new in (
            ("sh", "sch"),
            ("zh", "sch"),
            ("v", "w"),
            ("kh", "ch"),
            ("ya", "ja"),
            ("yu", "ju"),
            ("ts", "z"),
            ("iy", "i"),
        ):
            if old in word:
                queries.add(word.replace(old, new))
    if birth:
        queries.add(birth)
        try:
            d = date.fromisoformat(birth)
            queries.add(d.replace(month=d.day, day=d.month).isoformat())
        except ValueError:
            pass
    return sorted(queries)


def next_steps(kinds):
    if kinds & {"camp", "pow", "capture"}:
        yield "Проверить оборот карточки, регистрацию в конкретном лагере, переводы, лазарет и выбытие."
    if kinds & {"labour", "deportation", "dp", "internment"}:
        yield "Сопоставить учёт труда, страхование, адресные книги города и послевоенные анкеты по вариантам имени."
    if "repatriation" in kinds and "return" not in kinds:
        yield "Проверить прибытие по месту назначения. Списка на отправку недостаточно."
