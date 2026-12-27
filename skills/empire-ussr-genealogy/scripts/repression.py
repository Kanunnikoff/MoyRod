"""Действия органов, обвинения и судьба членов семьи учитываются раздельно."""

LABELS = {
    "arrest": "Арест",
    "charge": "Формулировка обвинения по материалам следствия",
    "decision": "Решение органа",
    "sentence": "Приговор",
    "transport": "Этапирование",
    "prison": "Заключение",
    "exile": "Административная высылка",
    "settlement": "Спецпоселение",
    "release": "Освобождение",
    "rehab": "Реабилитация",
    "estate": "Имущество",
    "seizure": "Конфискация",
    "rights": "Лишение прав",
    "petition": "Ходатайство",
    "dispossession": "Раскулачивание",
    "tax": "Налоговая ведомость",
    "collective": "Вступление в колхоз",
}
PRESENCE = {"arrest", "transport", "prison", "settlement", "release"}
FIELDS = {
    "case": "Номер дела",
    "authority": "Орган",
    "article": "Статья в документе",
    "facility": "Учреждение",
    "property": "Опись имущества",
    "household": "Хозяйство",
    "decision": "Решение",
}


def next_steps(kinds):
    if (
        kinds & {"estate", "tax", "rights", "collective"}
        and "dispossession" not in kinds
    ):
        yield "Сверить протокол сельсовета, опись изъятия и жалобы. Владение имуществом не доказывает раскулачивания."
    if kinds & {"arrest", "charge", "decision", "sentence"}:
        if not kinds & {"transport", "prison", "release"}:
            yield "Искать исполнение решения и учётные документы места заключения."
        if "rehab" not in kinds:
            yield "Проверить отдельное производство о пересмотре дела."
    if kinds & {"exile", "dispossession", "settlement", "seizure"}:
        yield "Сопоставить поимённые списки на отправлении и прибытии по каждому члену семьи."
