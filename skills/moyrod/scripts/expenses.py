"""История смет и фактических расходов. Суммы разных валют никогда не складываем."""

import re
from collections import defaultdict
from decimal import Decimal

from deadlines import iso
from evidence import require, valid_id

STAGES = {
    "оценка": {"счёт", "согласовано", "отменено"},
    "счёт": {"согласовано", "отменено"},
    "согласовано": {"оплачено", "отменено", "счёт"},
    "оплачено": {"результат"},
    "результат": set(),
    "отменено": set(),
}


def totals(history, requests):
    last = {}
    for item in history:
        bill = item["id"]
        stage = item["stage"]
        iso(item["date"])
        ids = item["requests"]
        require(
            valid_id(bill)
            and stage in STAGES
            and isinstance(ids, list)
            and ids
            and set(ids) <= requests.keys()
            and len(set(ids)) == len(ids),
            "Уточните номер расхода, стадию и вопросы",
        )
        require(
            re.fullmatch("[A-Z]{3}", item["currency"])
            and re.fullmatch(r"(0|[1-9]\d{0,11})(\.\d{1,4})?", item["amount"])
            and item["purpose"].strip(),
            "Укажите сумму строкой, код валюты и назначение",
        )
        previous = last.get(bill)
        if not previous:
            require(stage in {"оценка", "счёт"}, "Начните с оценки или счёта")
        else:
            require(
                stage in STAGES[previous["stage"]] and item["date"] >= previous["date"],
                "Недопустимый переход расхода или дата",
            )
            require(
                all(
                    previous[k] == item[k] for k in ("requests", "currency", "purpose")
                ),
                "Для другого объёма или валюты нужен новый номер",
            )
            if stage != "счёт":
                require(
                    Decimal(previous["amount"]) == Decimal(item["amount"]),
                    "Изменённая сумма требует нового счёта и решения",
                )
        if stage == "согласовано":
            require(
                valid_id(item.get("approval")),
                "Укажите местный код отдельного подтверждения",
            )
        if stage == "оплачено":
            require(
                valid_id(item.get("receipt")), "Нужна ссылка на подтверждение оплаты"
            )
        if stage == "результат":
            require(item.get("result", "").strip(), "Укажите фактический результат")
        last[bill] = item
    # Одна и та же смета может отвечать одновременно на несколько вопросов.
    by_currency = defaultdict(lambda: defaultdict(Decimal))
    for item in last.values():
        stage = item["stage"]
        if stage != "отменено":
            by_currency[item["currency"]][
                "оплачено" if stage == "результат" else stage
            ] += Decimal(item["amount"])
    return {
        cur: {k: format(v, "f") for k, v in amounts.items()}
        for cur, amounts in by_currency.items()
    }
