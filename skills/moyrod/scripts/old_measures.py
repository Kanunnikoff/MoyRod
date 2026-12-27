"""Именованные меры. Отдельные шкалы для сухих тел, жидкостей и денежных систем."""

import re
from decimal import Decimal
from statistics import median

from evidence import require

# Нормированные русские меры поздней империи. Сохраняем обозначение
# и коэффициент, чтобы округлённый результат можно было пересчитать.
SAGEN = Decimal("2.1336")
POUND = Decimal("0.409512")
CHETVERIK = Decimal("3.27984") * 8
UNITS = {
    "верста": ("длина", "м", SAGEN * 500),
    "сажень": ("длина", "м", SAGEN),
    "аршин": ("длина", "м", SAGEN / 3),
    "вершок": ("длина", "м", SAGEN / 48),
    "квадратная сажень": ("площадь", "м²", SAGEN**2),
    "десятина": ("площадь", "м²", SAGEN**2 * 2400),
    "пуд": ("масса", "кг", POUND * 40),
    "фунт": ("масса", "кг", POUND),
    "золотник": ("масса", "кг", POUND / 96),
    "четверть": ("сыпучие", "л", CHETVERIK * 8),
    "четверик": ("сыпучие", "л", CHETVERIK),
    "гарнец": ("сыпучие", "л", CHETVERIK / 8),
    "ведро": ("жидкость", "л", Decimal("12.299")),
    "га": ("площадь", "м²", Decimal(10000)),
    "м²": ("площадь", "м²", Decimal(1)),
    "шт": ("счёт", "шт", Decimal(1)),
    "кг": ("масса", "кг", Decimal(1)),
}
MONEY = {
    "рубль": "100",
    "копейка": "1",
    "алтын": "3",
    "деньга": "0.5",
    "полушка": "0.25",
}
CURRENCY = {
    "серебро",
    "ассигнации",
    "кредитные билеты",
    "имперский рубль",
    "советский рубль",
}
MODERN = {"га", "м²", "шт", "кг"}


def number(value):
    raw = str(value).strip().replace(",", ".")
    require(
        re.fullmatch(r"[0-9]{1,12}(?:[.][0-9]{1,9})?", raw),
        "Нужно неотрицательное число без разделителей разрядов",
    )
    return Decimal(raw)


def show(v):
    return format(v.normalize(), "f")


def measure(amount, unit, year, system=None, custom=False):
    require(type(year) is int and 1000 <= year <= 2100, "Проверьте год")
    v = number(amount)
    if unit in MONEY:
        require(system in CURRENCY, "Укажите денежную систему")
        if system == "советский рубль":
            require(
                1917 <= year <= 1991 and unit in ("рубль", "копейка"),
                "Проверьте советскую денежную единицу и год",
            )
        else:
            require(
                1704 <= year <= 1917,
                "Для этого года проверьте местную денежную систему",
            )
            if system == "ассигнации":
                require(
                    1769 <= year <= 1843,
                    "Вне основной шкалы ассигнаций. Сверьте дату реформы и условия обмена",
                )
            if system == "кредитные билеты":
                require(year >= 1843, "Проверьте дату введения кредитных билетов")
        dimension, base, factor = system, "коп.", Decimal(MONEY[unit])
    else:
        require(unit in UNITS and system is None, "Проверьте меру и систему")
        require(
            unit in MODERN or 1836 <= year <= 1917 or custom is True,
            "Вне выбранного периода подтвердите применимость поздней русской меры",
        )
        dimension, base, factor = UNITS[unit]
        require(
            unit != "шт" or v == v.to_integral_value(), "Количество должно быть целым"
        )
    return {
        "amount": str(amount),
        "unit": unit,
        "year": year,
        "dimension": dimension,
        "base": base,
        "factor": show(factor),
        "result": show(v * factor),
        "manual": custom,
    }


def compare(cost, base):
    # Денежная реформа способна изменить цену в пределах одного года.
    # Для пары явно указывают общую шкалу на обеих страницах документа.
    for k in ("year", "place", "system", "scale"):
        require(
            cost[k] == base[k], "Нельзя смешивать места, периоды или денежные шкалы"
        )
    values = []
    for r in (cost, base):
        require(r["unit"] in MONEY, "Для цены требуется денежная единица")
        values.append(
            Decimal(measure(r["amount"], r["unit"], r["year"], r["system"])["result"])
        )
    require(values[1] > 0, "Нулевая цена сравнения")
    return show(round(values[0] / values[1], 4))


def compare_farms(batch):
    # В одной пачке один лист сопоставимых дворов. Пустая графа
    # остаётся пропуском, явно записанный ноль участвует в медиане.
    from settlement import keyed

    rows = keyed(batch["rows"])
    focus = batch["target"]
    total = batch["total"]
    require(
        focus in rows and type(total) is int and len(rows) <= total,
        "Проверьте двор и охват",
    )
    columns = batch["units"]
    require(isinstance(columns, dict) and columns, "Укажите единицы для граф")
    for r in rows.values():
        require(
            isinstance(r["values"], dict) and set(r["values"]) <= set(columns),
            "Неизвестные графы ведомости",
        )
    result = []
    for metric, unit in columns.items():
        require(unit in UNITS, "Проверьте единицу графы")
        values = {}
        for k, r in rows.items():
            v = r["values"].get(metric)
            if v is not None:
                measure(v, unit, batch["year"], custom=batch.get("standard", False))
                values[k] = number(v)
        value = values.get(focus)
        # Отдельно сохраняем размер осмотренной части, число непустых
        # строк и число дворов во всём источнике. Доли не означают сословие.
        others = [v for k, v in values.items() if k != focus]
        result.append(
            {
                "batch": batch["id"],
                "metric": metric,
                "unit": unit,
                "target": focus,
                "value": show(value) if value is not None else None,
                "n": len(values),
                "read": len(rows),
                "total": total,
                "median": show(median(values.values())) if len(values) > 1 else None,
                "peers": show(median(others)) if others else None,
                "lower": sum(v < value for v in others) if value is not None else None,
                "equal": sum(v == value for v in others) if value is not None else None,
            }
        )
    return result
