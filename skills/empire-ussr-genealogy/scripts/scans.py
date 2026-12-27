"""Личная картотека листов. Выгрузка только в черновик и только после сверки."""

import argparse
import json
import subprocess
from pathlib import Path
from tempfile import mkdtemp

from evidence import Coverage, require, valid_id
from plates import Collection, read, region, variants, write
from reading import (
    MARK,
    add_pass,
    event,
    handwritten,
    recognize,
    score,
    validate_line,
    xml_lines,
)
from workspace import locked, safe, verify_base


def review(row, data):
    require(data["id"] == row["id"], "Другой оригинал")
    frame = data["frame"]
    require(
        data["source"].strip()
        and frame["status"] in {"blank", "read", "partial", "unreadable"},
        "Укажите источник и результат",
    )
    Coverage(
        {
            "source": data["source"],
            "roles": data["roles"],
            "total": data["total"],
            "frames": [frame],
        },
        [data["source"]],
    )
    lines = data.get("lines", [])
    if frame["status"] == "read":
        require(
            lines and all(line.get("reviewed") is True for line in lines),
            "Сверьте все строки",
        )
    if frame["status"] == "blank":
        require(not lines, "На пустом листе не должно быть строк")
    for line in lines:
        validate_line(line, row["size"])
    row.setdefault("reviews", []).append(dict(**data, after=len(row["passes"])))
    row["status"] = frame["status"]


def transfer(folder, row, im, cleared):
    """Передача только явно отобранных данных. Машинные чтения и пути остаются в личной картотеке."""
    from book import Book

    require(
        cleared,
        "Сначала проверьте права и отсутствие частных данных на всём листе и в расшифровках",
    )
    draft = safe(folder, "draft")
    verify_base(folder, draft)
    path = safe(draft, "family.json")
    data = read(path)
    require(row.get("reviews"), "Сначала выполните review")
    current = row["reviews"][-1]
    require(
        current["after"] == len(row["passes"]), "Новый проход требует повторной сверки"
    )
    src = current["source"]
    series = data.setdefault("coverage", [])
    cover = next((c for c in series if c["source"] == src), None)
    if cover is None:
        cover = {
            "source": src,
            "roles": current["roles"],
            "total": current["total"],
            "frames": [],
        }
        series.append(cover)
    require(
        cover["roles"] == current["roles"] and cover["total"] == current["total"],
        "Изменилась серия",
    )
    frame = current["frame"]
    prior = next((f for f in cover["frames"] if f["n"] == frame["n"]), None)
    if prior:
        require(
            prior == frame, "Уже есть другой результат. Согласуйте правку в черновике"
        )
    else:
        cover["frames"].append(frame)
    lines = current.get("lines", [])
    if lines:
        name = row["id"] + ".png"
        target = safe(folder, "media/" + name)
        if not target.exists():
            im.info.clear()
            with target.open("xb") as stream:
                im.save(stream, "PNG")
        else:
            from PIL import Image

            with Image.open(target) as existing:
                require(
                    existing.mode == im.mode
                    and existing.size == im.size
                    and existing.tobytes() == im.tobytes(),
                    "Другая копия в media",
                )
        people = set()
        for line in lines:
            people.update(
                m["person"] for m in line.get("mentions", []) if m.get("person")
            )
            if line.get("event"):
                require(data.get("schema") == "1.2", "Для событий нужен формат 1.2")
                result = event(line, [src])
                events = data.setdefault("research", {}).setdefault("events", [])
                if result not in events:
                    events.append(result)
        item = {
            "file": name,
            "title": current["title"],
            "cleared": True,
            "refs": [src],
            "people": sorted(people),
            "lines": lines,
            "transcript": frame["result"],
            "frame": frame["n"],
        }
        if item not in data["media"]:
            require(
                not any(entry["file"] == name for entry in data["media"]),
                "Уже есть другая расшифровка. Сверьте версии",
            )
            data["media"].append(item)
    Book(folder, data).html()
    write(path, data)
    return "Проверьте черновик и выполните book.py --check"


def sample(collection, row, im, options):
    require(
        options.confirmed
        and valid_id(options.hand)
        and options.label.strip()
        and not MARK.search(options.label),
        "Нужны проверенный образец, код руки и чтение",
    )
    folder = safe(collection.work, "hands/" + options.hand)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = safe(folder, "samples.json")
    samples = read(path) if path.exists() else []
    entry = {
        "id": row["id"],
        "box": options.box,
        "kind": options.kind,
        "label": options.label,
    }
    if entry not in samples:
        photo = im.crop(region(im.size, options.box))
        photo.info.clear()
        with safe(folder, f"{len(samples) + 1}.png").open("xb") as out:
            photo.save(out, "PNG")
        samples.append(entry)
        write(path, samples)
    return len(samples)


def index(c):
    out = []
    for r in c.records():
        if r.get("reviews"):
            v = r["reviews"][-1]
            for i, line in enumerate(v.get("lines", []), 1):
                for m in line.get("mentions", []):
                    out.append(
                        {
                            "source": v["source"],
                            "frame": v["frame"]["n"],
                            "line": i,
                            "role": m["role"],
                            "name": m["name"],
                            "place": m.get("place", ""),
                            "verified": line.get("reviewed") is True
                            and not validate_line(line, r["size"])
                            and len(r["passes"]) == v["after"],
                        }
                    )
    return sorted(out, key=lambda x: (x["place"], x["name"]))


def run(c, o):
    action = o.action
    if action == "inventory":
        return c.scan(o.limit)
    if action == "report":
        return c.report()
    if action == "index":
        return index(c)
    if action == "score":
        return score(read(o.input))
    if action == "batch":
        done = []

        # Повторные проходы не должны бесконечно попадать на первые N страниц.
        def pending():
            for row in c.records():
                if (
                    row["status"] in {"blank", "read"}
                    or (row["passes"] or row.get("failures"))
                    and not o.retry
                ):
                    continue
                yield (len(row["passes"]) + len(row.get("failures", [])), row["id"])

        for _, key in sorted(pending(), key=lambda pair: pair[0]):
            row = read(c.path(key))
            if len(done) >= o.limit:
                break
            try:
                execute(c, o, row["id"], "ocr")
                done.append([row["id"], "ok"])
            except (
                RuntimeError,
                ValueError,
                OSError,
                subprocess.SubprocessError,
            ) as err:
                row.setdefault("failures", []).append(str(err))
                write(c.path(key), row)
                done.append([row["id"], str(err)])
        return done
    return execute(c, o, o.key, action)


def execute(c, o, key, action):
    row, im = c.load(key)
    if action == "prepare":
        folder = Path(mkdtemp(dir=c.work, prefix="view-"))
        write(
            folder / "options.json",
            {
                "id": key,
                "deskew": o.deskew,
                "quad": o.quad,
                "box": o.box,
                "split": o.split,
                "zoom": o.zoom,
            },
        )
        for name, view in variants(im, o.box, o.quad, o.deskew, o.split, o.zoom):
            view.info.clear()
            view.save(folder / (name + ".png"))
        return str(folder)
    if action == "sample":
        return sample(c, row, im, o)
    if action == "transfer":
        return transfer(c.work.parents[1], row, im, o.cleared)
    if action == "review":
        review(row, read(o.input))
    else:
        if action == "ocr":
            box = getattr(o, "box", None)
            view = next(v for k, v in variants(im, box=box) if k == o.variant)
            view.info.clear()
            item = (
                handwritten(view, o.kraken)
                if o.kraken
                else recognize(view, o.models, o.lang)
            )
            item["variant"] = o.variant
            if box:
                # Вернём координаты из обрезанной копии в систему исходного листа.
                x, y, w, h = region(im.size, box)
                item["crop"] = box
                for line in item["lines"]:
                    if "box" in line:
                        left, top, width, height = line["box"]
                        line["box"] = [
                            (x + left * (w - x)) / im.width,
                            (y + top * (h - y)) / im.height,
                            width * (w - x) / im.width,
                            height * (h - y) / im.height,
                        ]
        elif action == "xml":
            item = xml_lines(o.input, im.size)
        else:
            item = {"engine": "visual", "lines": read(o.input)}
        add_pass(row, item)
    write(c.path(key), row)
    return str(c.path(key))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    sub = cli.add_subparsers(dest="action", required=True)
    for name in (
        "inventory",
        "report",
        "index",
        "score",
        "prepare",
        "batch",
        "ocr",
        "visual",
        "xml",
        "review",
        "sample",
        "transfer",
    ):
        p = sub.add_parser(name)
        if name not in ("inventory", "report", "index", "score", "batch"):
            p.add_argument("key")
        if name in ("score", "visual", "xml", "review"):
            p.add_argument("input", type=Path)
        if name in ("inventory", "batch"):
            p.add_argument("--limit", type=int, default=10 if name == "batch" else None)
        if name == "batch":
            p.add_argument("--retry", action="store_true")
        if name in ("ocr", "batch"):
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--models", type=Path)
            g.add_argument("--kraken", type=Path)
            p.add_argument("--lang", default="rus")
            p.add_argument(
                "--variant",
                choices=[
                    "base",
                    "gray",
                    "contrast",
                    "negative",
                    "clean",
                    "light",
                    "bleed",
                ],
                default="base",
            )
        if name in ("sample", "prepare", "ocr"):
            p.add_argument("--box", nargs=4, type=float, required=name == "sample")
        if name == "sample":
            p.add_argument("--hand", required=True)
            p.add_argument("--label", required=True)
            p.add_argument(
                "--kind",
                choices=["letter", "digit", "name", "word", "abbr", "fragment"],
                required=True,
            )
            p.add_argument("--confirmed", action="store_true")
        if name == "prepare":
            p.add_argument("--zoom", type=int, choices=range(1, 9), default=1)
            p.add_argument("--quad", type=float, nargs=8)
            p.add_argument("--deskew", action="store_true")
            p.add_argument("--split", action="store_true")
        if name == "transfer":
            p.add_argument("--cleared", action="store_true")
    o = cli.parse_args()
    folder = o.folder.expanduser().resolve(strict=True)
    with locked(folder):
        print(json.dumps(run(Collection(folder), o), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
