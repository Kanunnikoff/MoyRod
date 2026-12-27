"""Поиск переходов между ранними дворами. Каждое поколение проверяется отдельно."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from evidence import require
from menology import variants
from names import fold
from plates import read
from settlement import keyed

WAVES = read(Path(__file__).resolve().parents[1] / "assets/revisions.json")[
    "revisions"
][:5]
EARLY = [
    (1646, 1648, "Подворная перепись"),
    (1676, 1678, "Подворная перепись"),
    (1710, 1710, "Перепись"),
    (1715, 1717, "Ландратские книги"),
]
STOPS = {
    "сын",
    "сынъ",
    "дочь",
    "дети",
    "жена",
    "вдовец",
    "вдова",
    "брат",
    "его",
    "он",
    "лет",
    "у",
    "него",
    "имя",
    "старший",
    "младший",
    "да",
    "тот",
    "же",
}


def waypoints(first, last):
    require(1600 <= first <= last <= 1811, "Период 1600–1811")
    windows = EARLY + [
        (
            w["period"][0],
            1748 if w["number"] == 2 else w["period"][1],
            f"Ревизия {w['number']} · {w['method']}",
        )
        for w in WAVES
    ]
    return [
        {"years": [a, b], "look": t} for a, b, t in windows if a <= last and b >= first
    ]


def tokens(m):
    words = re.findall(r"[а-яa-z]+", fold(m["name"]))
    return set(words) - STOPS - {fold(m.get("surname", ""))}


def lifespan(m, year):
    age = m.get("age")
    if not age or age.get("unit", "years") != "years":
        return None
    n = age["value"]
    pad = age.get("tolerance", 0)
    require(
        type(n) is int and type(pad) is int and min(n, pad) >= 0, "Уточните возраст"
    )
    return year - n - pad - 1, year - max(0, n - pad)


def compare(a, b):
    signals = []
    warnings = []
    for key, label in [
        ("place", "селение"),
        ("district", "уезд или стан"),
        ("owner", "владелец"),
        ("estate", "сословие"),
    ]:
        if a.get(key) and b.get(key):
            (signals if fold(a[key]) == fold(b[key]) else warnings).append(label)
    neighbors = sorted(
        set(map(fold, a.get("neighbors", []))) & set(map(fold, b.get("neighbors", [])))
    )
    pairs = []
    by_side = defaultdict(list)
    for i, m in enumerate(a["members"], 1):
        words = tokens(m)
        forms = {fold(x) for word in words for row in variants(word) for x in row}
        for j, n in enumerate(b["members"], 1):
            exact = words & tokens(n)
            aliases = (forms & tokens(n)) - exact
            if not (exact or aliases):
                continue
            x, y = lifespan(m, a["year"]), lifespan(n, b["year"])
            age = "нет данных"
            if x and y:
                age = "согласуется" if x[0] <= y[1] and y[0] <= x[1] else "расходится"
            info = {
                "rows": [i, j],
                "readings": [m["name"], n["name"]],
                "same": sorted(exact),
                "variants": sorted(aliases),
                "age": age,
                "birth_years": [x, y],
                "roles": [m.get("role"), n.get("role")],
            }
            pairs.append(info)
            by_side[0, i].append(info)
            by_side[1, j].append(info)
    # Два одноимённых сына не должны давать четыре совпадения. Учитываем
    # только взаимно однозначные сопоставления с дополнительной опорой.
    count = 0
    for row in pairs:
        i, j = row["rows"]
        row["ambiguous"] = max(len(by_side[0, i]), len(by_side[1, j])) > 1
        if (
            not row["ambiguous"]
            and row["age"] != "расходится"
            and (len(row["same"]) >= 2 or row["age"] == "согласуется")
        ):
            count += 1
    return {
        "earlier": a["id"],
        "later": b["id"],
        "sources": [a["ref"], b["ref"]],
        "same": signals,
        "different": warnings,
        "neighbors": neighbors,
        "pairs": pairs,
        "anchors": count,
        "rank": count * 3 + len(signals) + min(len(neighbors), 2) - len(warnings),
        "interval": [a["year"], b["year"]],
        "check": "Проверить разночтения и конкурирующие дворы по подлинникам. Родство не установлено.",
    }


def trace(data, start, limit=8):
    rows = keyed(data["records"])
    require(
        1 <= limit <= 100 and start in rows,
        "Проверьте число вариантов и код последнего двора",
    )
    current = rows[start]
    require(1600 <= current["year"] <= 1811, "Укажите двор за 1600–1811 годы")
    groups = defaultdict(list)
    for r in rows.values():
        if 1600 <= r["year"] < current["year"] and r["kind"] in (
            "revision",
            "census",
            "confession",
            "household",
            "land",
            "muster",
            "other",
        ):
            pair = compare(r, current)
            if (
                pair["pairs"]
                or pair["neighbors"]
                or r["id"] in current.get("previous", [])
            ):
                groups[r["year"]].append(pair)
    levels = []
    for year in sorted(groups, reverse=True):
        candidates = sorted(
            groups[year], key=lambda item: (-item["rank"], item["earlier"])
        )
        levels.append(
            {"year": year, "total": len(candidates), "alternatives": candidates[:limit]}
        )
    route = waypoints(1600, current["year"])
    for r in route:
        r["present"] = [
            v["id"]
            for v in rows.values()
            if r["years"][0] <= v["year"] <= r["years"][1]
            and fold(v["place"]) == fold(current["place"])
        ]
    return {
        "start": start,
        "earlier": levels,
        "itinerary": list(reversed(route)),
        "warning": "Наличие строк за годы окна не подтверждает сохранность нужной переписи. Сверьте территорию и категорию населения.",
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file", type=Path)
    cli.add_argument("house")
    cli.add_argument("--limit", type=int, default=8)
    a = cli.parse_args()
    try:
        print(
            json.dumps(
                trace(read(a.file), a.house, a.limit), ensure_ascii=False, indent=2
            )
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        cli.error(str(e))


if __name__ == "__main__":
    main()
