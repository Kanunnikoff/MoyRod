"""Ранжирование архивных направлений без подмены проверки описи."""

import argparse, re, json
from pathlib import Path
from lookup import fold
from deskio import emit

ROOT = Path(__file__).resolve().parents[1]
KINDS = {
    "birth": "рождение или крещение",
    "marriage": "брак или венчание",
    "death": "смерть или погребение",
    "household": "состав двора",
    "work": "личное дело и приказы",
    "war": "служба и призыв",
}


def directory():
    table = (ROOT / "references/regions.md").read_text()
    for line in table.splitlines():
        if line.startswith("| ") and "https://" in line:
            _, place, data, *_ = line.split("|")
            yield place.strip(), re.findall(r"\((https://[^)]+)\)", data), data
    for name, urls in json.loads(
        (ROOT / "assets/guide-links.json").read_text()
    ).items():
        yield name, urls, "Проверьте опись по путеводителю Росархива"


# Интервалы ниже ограничивают применимость поисковой подсказки.
# Они не задают дату основания и не гарантируют сохранность метрических книг.
KURSK = "https://archive.rkursk.ru/sites/default/files/Opisi/1_-_dorev/f483.pdf#page=19"
VITEBSK = "https://baza.vgd.ru/3/43570/"
TBILISI = (
    "https://tsu.ge/assets/media/files/8/Publications/SPEC-Sam-Jurn-2012.pdf#page=75"
)
PERIODS = [
    (
        ("Паники", "Новосельцово"),
        1870,
        1917,
        "Обоянский уезд · Богородицкая церковь",
        KURSK,
    ),
    (
        ("Пселецкое", "Пселец", "Пселецкий"),
        1870,
        1917,
        "Обоянский уезд · Богоявленская церковь",
        KURSK,
    ),
    (
        ("Обоянь", "Обоянский уезд", "Курская губерния", "Курск"),
        1870,
        1917,
        "Курская губерния · проверить уезд и приход",
        KURSK,
    ),
    (("Витебск", "Віцебск"), 1797, 1801, "Белорусская губерния", VITEBSK),
    (("Витебск", "Віцебск"), 1803, 1917, "Витебская губерния", VITEBSK),
    (
        ("Витебск", "Віцебск"),
        1938,
        1991,
        "Витебская область · проверить военные перемещения фондов",
        VITEBSK,
    ),
    (
        ("Тифлис", "Тбилиси", "Тфилиси"),
        1850,
        1936,
        "Тифлис · проверить название в языке документа",
        TBILISI,
    ),
    (("Тифлис", "Тбилиси", "Тфилиси"), 1936, 1991, "Тбилиси", TBILISI),
    (
        ("Санкт-Петербург", "Петроград", "Ленинград"),
        1800,
        1914,
        "Санкт-Петербург",
        "https://spbarchives.ru/",
    ),
    (
        ("Санкт-Петербург", "Петроград", "Ленинград"),
        1914,
        1924,
        "Петроград",
        "https://spbarchives.ru/",
    ),
    (
        ("Санкт-Петербург", "Петроград", "Ленинград"),
        1924,
        1991,
        "Ленинград",
        "https://spbarchives.ru/",
    ),
]


def historic(k, year, kind, sites):
    from geography import history

    for site in sites:
        variants = [
            site["name"],
            *site.get("aliases", []),
            *(r["name"] for r in site.get("history", [])),
        ]
        if k not in map(fold, variants):
            continue
        for era in history(site, year):
            yield dict(
                area=era["name"],
                rank=6,
                place=site["id"],
                check=kind,
                why=["Карточка проекта · сверьте источники"],
                period=era,
                links=[],
            )
    for variants, start, end, area, url in PERIODS:
        if start <= year <= end and k in map(fold, variants):
            yield dict(
                area=area,
                rank=5,
                check=kind,
                why=["Предварительное направление. Сверьте границы, год и приход"],
                names=list(variants),
                period={"from": start, "to": end},
                links=[url],
            )


def search(term, year, event, sites=()):
    if not 1500 <= year <= 2100 or len(fold(term)) < 3:
        raise ValueError("Уточните название или год")
    k = fold(term)
    related = {}
    for row in (ROOT / "references/gazetteer.md").read_text().splitlines():
        if not row.startswith("| "):
            continue
        _, terms, target, note, _ = row.split("|")
        if any(k in fold(t) or fold(t) in k for t in terms.split(",") if t.strip()):
            for country in target.split(","):
                related.setdefault(fold(country), []).append(note.strip())
    if event == "household":
        kind = (
            "ревизии и исповедные росписи"
            if year <= 1858
            else "посемейные списки и переписи"
            if year < 1934
            else "похозяйственные книги и домовые книги"
        )
    elif event in {"work", "war"}:
        kind = KINDS[event]
    else:
        kind = (
            (
                "метрики"
                if year < 1918
                else "акты гражданского состояния и переходные книги"
            )
            + " · "
            + KINDS[event]
        )
    out = list(historic(k, year, kind, sites))
    for place, urls, hint in directory():
        label = fold(place)
        notes = [n for part, notes in related.items() if part in label for n in notes]
        priority = (
            4
            if label == k
            else 3
            if k in label
            else 2
            if notes
            else 1
            if k in fold(hint)
            else 0
        )
        if priority:
            out.append(
                dict(
                    area=place,
                    rank=priority,
                    check=kind,
                    why=notes or [hint],
                    links=urls,
                )
            )
    return sorted(out, key=lambda r: -r["rank"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("place", nargs="?")
    p.add_argument("--list", action="store_true")
    p.add_argument("--year", type=int)
    p.add_argument("--event", choices=KINDS, default="birth")
    p.add_argument("--project", type=Path)
    a = p.parse_args()
    if a.list:
        emit([name for name, _, _ in directory()])
    elif a.year and a.place:
        sites = ()
        if a.project:
            from book import read_project

            sites = read_project(a.project)[0].study.places.values()
        emit(search(a.place, a.year, a.event, sites))
    else:
        p.error("Нужны место и --year")


if __name__ == "__main__":
    main()
