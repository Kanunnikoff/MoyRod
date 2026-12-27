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


def materials(book, refs, annotations, cache):
    from book import image, PICTURES

    out = []
    for i, row in enumerate(book.d.get("media", [])):
        keys = sorted(refs.intersection(row.get("refs", [])))
        if not keys or row.get("cleared") is not True:
            continue
        name = Path(row["file"])
        if name.suffix.lower() not in PICTURES:
            continue
        if i not in cache:
            root = book.base / "media"
            src = (root / name).resolve(strict=True)
            if (
                name.is_absolute()
                or root.is_symlink()
                or root.resolve() not in src.parents
                or not src.is_file()
            ):
                raise ValueError("Снимок за пределами media")
            cache[i] = image(src)
        out.append(
            dict(
                refs=keys,
                title=row["title"],
                text=row["transcript"],
                image=i,
                checksum=digest(cache[i]),
            )
        )
    for note in annotations:
        if note["source"] in refs:
            if (
                note["side"] not in ("за", "против", "неясно")
                or not note["quote"].strip()
            ):
                raise ValueError("Проверьте выдержку")
            out.append(
                dict(refs=[note["source"]], title=note["side"], text=note["quote"])
            )
    return out


def packet(book, previous=None, annotations=()):
    cache = {}
    if any(row["source"] not in book.sources for row in annotations):
        raise ValueError("Неизвестный источник")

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
        items = materials(book, set(edge.get("refs", [])), annotations, cache)
        key = digest([edge, people, refs] + ([items] if items else []))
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
                materials=items,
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
    return {
        "images": cache,
        "cards": cards,
        "stale": len(old.keys() - {c["key"] for c in cards}),
    }


def render(data, lang="ru"):
    from international import translate, terms

    template = TEMPLATE.read_text()
    if lang != "ru":
        # Переводим только статические подписи до вставки пользовательских данных.
        template = translate(template, lang)
        data = json.loads(json.dumps(data))
        words = terms(lang)
        for card in data["cards"]:
            for key in ("relation", "method"):
                card[key] = words.get(card[key], card[key])
            for item in card.get("materials", []):
                if "image" not in item:
                    item["title"] = words.get(item["title"], item["title"])

    literal = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    return template.replace("PLACEHOLDER_DATA", literal)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--out", required=True)
    p.add_argument("--resume")
    p.add_argument("--quotes")
    p.add_argument("--lang", default="ru", choices=["ru", "en", "uk", "pl", "de"])
    a = p.parse_args()
    book, _ = read_project(a.folder)
    save(
        a.out,
        render(
            packet(
                book,
                load(a.resume) if a.resume else None,
                load(a.quotes) if a.quotes else [],
            ),
            lang=a.lang,
        ),
    )


if __name__ == "__main__":
    main()
