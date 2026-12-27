"""Представление, приказ и вручение фиксируются отдельными свидетельствами."""

from units import bounds

LABELS = {
    "deed": "Подвиг",
    "nomination": "Представление к награде",
    "award": "Приказ о награждении",
    "delivery": "Вручение награды",
}
FIELDS = {
    "award": "Награда",
    "order": "Приказ",
    "citation": "Описание подвига",
    "certificate": "Удостоверение",
    "posthumous": "Посмертно",
}
PRESENCE = {"deed", "delivery"}


def review(row, death):
    fields = row.get("fields", {})
    if (
        row["kind"] in {"award", "nomination"}
        and death
        and row.get("at")
        and death.last
        and bounds(row["at"]).first > death.last
        and fields.get("posthumous") != "да"
    ):
        return "Поздний наградной документ. Сверить дату подвига, приказ, посмертность и личность."
