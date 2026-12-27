"""Предварительная проверка предложения. Никаких платёжных операций."""

import argparse, re
from decimal import Decimal
from pathlib import Path
from deskio import load, emit
from expenses import totals

EXAMPLE = {
    "limits": {"RUB": "1200"},
    "currency": "RUB",
    "amount": "350",
    "requests": ["Q1"],
    "evidence": ["S1"],
    "pending": [],
    "free": [],
    "version_a": "Семьи из одного двора",
    "version_b": "Два разных двора",
    "field": "Номер двора и состав семьи",
    "target": "Посемейный список, листы 2–6",
    "sections": ["двор 7", "двор 8"],
}


def money(s):
    if not isinstance(s, str) or not re.fullmatch(r"(0|[1-9]\d{0,11})(\.\d{1,4})?", s):
        raise ValueError("Нужна сумма строкой")
    return Decimal(s)


def acceptance(sections, delivery):
    needed = set(sections)
    issues = []
    for row in delivery:
        name = row["section"]
        result = row["outcome"]
        if name not in needed:
            raise ValueError("Неизвестная или повторная часть")
        needed.remove(name)
        if (
            result not in {"found", "absent", "missing", "unreadable"}
            or not row.get("scope", "").strip()
        ):
            issues.append([name, "уточнить объём"])
        if result == "found" and not all(
            row.get(k, "").strip() for k in ("locator", "copy")
        ):
            issues.append([name, "нужны шифр и копия либо выписка"])
        if result in {"missing", "unreadable"}:
            issues.append([name, "проверить заменяющий источник"])
    return issues + [[k, "нет отчёта"] for k in sorted(needed)]


def evaluate(q, history=None, registry=None, sources=None):
    cur = q["currency"]
    price = money(q["amount"])
    limits = q["limits"]
    if not re.fullmatch("[A-Z]{3}", cur) or cur not in limits or price <= 0:
        raise ValueError("Уточните валюту, лимит и цену")
    limit = money(limits[cur])
    reasons = []
    for key in ("pending", "free", "requests", "evidence", "sections"):
        if (
            not isinstance(q.get(key), list)
            or not all(isinstance(x, str) and x.strip() for x in q[key])
            or len(set(q[key])) != len(q[key])
        ):
            raise ValueError("Проверьте список " + key)
    for key in ("pending", "free"):
        if q[key]:
            reasons.append(
                "дождаться ответа"
                if key == "pending"
                else "остались бесплатные источники"
            )
    if (
        not q["evidence"]
        or sources is not None
        and not set(q["evidence"]) <= sources.keys()
    ):
        reasons.append("проверить основания")
    if (
        not all(
            q.get(k, "").strip() for k in ("version_a", "version_b", "field", "target")
        )
        or q.get("version_a", "").strip().casefold()
        == q.get("version_b", "").strip().casefold()
    ):
        reasons.append("определить различающий факт")
    if not q["sections"]:
        reasons.append("определить объём работ")
    ids = set(q["requests"])
    if history is None or registry is None:
        reasons.append("нет сверки с реестром")
    registry = registry or {}
    history = history or []
    if not ids or not ids <= registry.keys():
        reasons.append("сверить номера обращений")
    for id in ids & registry.keys():
        if registry[id]["status"].strip().lower() not in {
            "предложена платная работа",
            "ожидает решения об оплате",
            "получен отрицательный ответ",
            "закрыто",
        }:
            reasons.append("уточнить ход обращения " + id)
    amounts = totals(history, registry)
    currency = amounts.get(cur, {})
    # Учитываем и уже зарезервированные деньги, чтобы не расходовать их повторно.
    remaining = limit - sum(
        Decimal(currency.get(k, "0")) for k in ("согласовано", "оплачено")
    )
    last = {r["id"]: r for r in history}
    if q.get("bill") and q["bill"] not in last:
        reasons.append("смета не найдена")
    for bill, item in last.items():
        overlap = ids.intersection(item["requests"])
        if bill == q.get("bill"):
            if (
                item["stage"] not in ("оценка", "счёт")
                or cur != item["currency"]
                or price != money(item["amount"])
                or ids != set(item["requests"])
            ):
                reasons.append("смета требует сверки")
        elif overlap and item["stage"] != "отменено":
            reasons.append("сопоставить с расходом " + bill)
    if remaining < price:
        reasons.append("превышение лимита")
    return {
        "currency": cur,
        "remaining": str(remaining),
        "if_ordered": str(remaining - price),
        "status": "отложить" if reasons else "обсудить с пользователем",
        "reasons": reasons,
        "charges_authorized": False,
        "review": acceptance(q["sections"], q["delivery"]) if "delivery" in q else None,
    }


def with_project(q, folder):
    from book import read_project
    from correspondence import current

    book, _ = read_project(folder)
    if not (folder / "office.json").is_file():
        return evaluate(q, sources=book.sources)
    info = load(folder / "office.json")
    return evaluate(
        q, info["expenses"], current(book.registry, info["baseline"]), book.sources
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", nargs="?")
    p.add_argument("--project", type=Path)
    p.add_argument("--out")
    p.add_argument("--example", action="store_true")
    a = p.parse_args()
    if a.example:
        emit(EXAMPLE, a.out)
        return
    if not a.file:
        p.error("Укажите смету")
    q = load(a.file)
    emit(with_project(q, a.project) if a.project else evaluate(q), a.out)


if __name__ == "__main__":
    main()
