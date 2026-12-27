"""Закрытая страница для проверки доказательств. Не изменяет проект."""

import argparse, json, hashlib
from pathlib import Path
from deskio import load, save
from book import read_project

TEMPLATE = Path(__file__).resolve().parents[1] / "assets/proofs.htm"
LABELS = {
    "parent": "родитель → ребёнок",
    "sibling": "братья и сёстры",
    "spouse": "супруги",
}
STATES = {"open", "checked", "doubt", "reject"}


def digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def packet(book, previous=None):
    old = {} if previous is None else previous["marks"]
    if (
        previous is not None
        and previous.get("version") != 1
        or not isinstance(old, dict)
    ):
        raise ValueError("Проверьте формат решений")
    cards = []
    for edge in book.d["links"]:
        people = [book.people[edge[k]] for k in ("a", "b")]
        refs = [book.sources[k] for k in edge.get("refs", [])]
        # Решение не переносится на изменённое обоснование, даже при прежних кодах.
        key = digest([edge, people, refs])
        mark = old.get(key, {"state": "open", "note": ""})
        if (
            mark["state"] not in STATES
            or not isinstance(mark["note"], str)
            or len(mark["note"]) > 2000
        ):
            raise ValueError("Проверьте решение")
        cards.append(
            dict(
                key=key,
                names=[p["name"] for p in people],
                relation=LABELS.get(edge["kind"], edge["kind"]),
                reason=edge.get("reason", "Проверьте обоснование"),
                method={"direct": "прямое", "indirect": "косвенное"}.get(
                    edge.get("method"), "без классификации"
                ),
                refs=[
                    " · ".join(
                        str(r.get(k, "")) for k in ("id", "title", "locator", "origin")
                    )
                    for r in refs
                ],
                mark={"state": mark["state"], "note": mark["note"]},
            )
        )
    return {"cards": cards, "stale": len(old.keys() - {c["key"] for c in cards})}


def render(data):
    literal = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    return TEMPLATE.read_text().replace("PLACEHOLDER_DATA", literal)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--out", required=True)
    p.add_argument("--resume")
    a = p.parse_args()
    book, _ = read_project(a.folder)
    save(a.out, render(packet(book, load(a.resume) if a.resume else None)))


if __name__ == "__main__":
    main()
