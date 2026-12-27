"""Военные записи. События подразделения не удостоверяют присутствия бойца."""

from evidence import require
from units import bounds

LABELS = {
    "draft": "Призыв",
    "service": "Служба",
    "unit": "Путь части",
    "wound": "Ранение",
    "hospital": "Лечение",
    "discharge": "Демобилизация",
    "transfer": "Перевод",
    "death": "Смерть",
    "burial": "Первичное захоронение",
    "reburial": "Перезахоронение",
    "memorial": "Упоминание на мемориале",
    "photo": "Военная фотография",
}
FIELDS = {
    "name": "Имя в документе",
    "birth": "Рождение",
    "birthplace": "Место рождения",
    "office": "Военкомат",
    "draftplace": "Место призыва",
    "relative": "Родственник",
    "locality": "Населённый пункт семьи",
    "rank": "Звание",
    "specialty": "Специальность",
    "branch": "Род войск",
    "unit": "Часть",
    "mail": "Полевая почта",
    "ship": "Корабль",
    "hospital": "Госпиталь",
    "plot": "Могила",
    "insignia": "Знаки различия",
    "uniform": "Обмундирование",
    "reverse": "Оборот",
    "caption": "Подпись",
}
# Даже в оригинале дата распоряжения или регистрации не означает личного участия.
PRESENCE = {"draft", "service", "wound", "hospital", "discharge", "transfer"}
GRAVES = {"burial", "reburial", "memorial"}


def path(row, previous):
    # Связь задаётся явно. Между двумя разрозненными точками мог быть иной путь.
    require(
        previous
        and previous["person"] == row["person"]
        and previous.get("place")
        and row.get("place")
        and previous["place"] != row["place"],
        "Проверьте точки одного пути",
    )
    require(row.get("at") and previous.get("at"), "Для пути нужны даты обеих точек")
    require(
        bounds(previous["at"]).last < bounds(row["at"]).first,
        "Порядок точек пути не установлен",
    )
