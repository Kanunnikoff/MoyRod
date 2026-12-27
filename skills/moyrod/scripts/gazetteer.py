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


def search(term, year, event):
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
    out = []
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
    a = p.parse_args()
    if a.list:
        emit([name for name, _, _ in directory()])
    elif a.year and a.place:
        emit(search(a.place, a.year, a.event))
    else:
        p.error("Нужны место и --year")


if __name__ == "__main__":
    main()
