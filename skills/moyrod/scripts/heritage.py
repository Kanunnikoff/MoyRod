"""Семейные материалы. Все операции местные, сеть не требуется."""

import argparse
import json
import os
import shutil
from pathlib import Path
from zipfile import BadZipFile

import keepsakes
import voices
from plates import read, write


def demo(root):
    from press import demo as prepare

    prepare(root)
    data = read(root / "family.json")
    demo = read(voices.ASSETS / "memories-example.json")
    data["sources"].extend(demo["sources"])
    data["research"]["memories"] = demo["memories"]
    for file in ("lesson.wav", "school.png", "inscription.png"):
        for directory in ("media", "originals"):
            shutil.copyfile(voices.ASSETS / file, root / directory / file)
    write(root / "family.json", data)
    return {"items": len(demo["memories"])}


def run(o):
    root = o.folder.expanduser().resolve()
    c = o.action
    if c == "demo":
        return demo(root)
    if c == "ask":
        return voices.ask(root, read(o.profile), o.answer, o.count, o.save)
    if c == "ingest":
        return voices.ingest(root, o.name, o.thread, o.models)
    if c == "speech":
        return voices.transcribe(root, o.name, o.model, o.speakers)
    if c == "compare":
        return voices.compare(read(o.file))
    if c == "photo":
        return keepsakes.photo_copy(root, o.name, o.mode, o.angle, o.mask, o.palette)
    if c == "similar":
        return keepsakes.similar(root, o.names)
    if c == "album":
        return keepsakes.catalogue(root, read(o.file))
    if c == "studio":
        return keepsakes.studio(read(o.file))
    if c == "date":
        return keepsakes.date_photo(read(o.file))
    if c == "audit":
        return keepsakes.audit(root, o.save)
    if c == "backup":
        return keepsakes.backup(root, o.file)
    if c == "verify":
        return keepsakes.verify(o.file)
    if c == "restore":
        return keepsakes.verify(o.file, root)
    if c == "edition":
        from share_book import edition

        return edition(root, o.mode, o.people, o.browser, o.approve, o.dest)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    subs = cli.add_subparsers(dest="action", required=True)
    subs.add_parser("demo")
    ask = subs.add_parser("ask")
    ask.add_argument("profile", type=Path)
    ask.add_argument("--answer", default="")
    ask.add_argument("--count", type=int, default=4)
    ask.add_argument("--save", action="store_true")
    imp = subs.add_parser("ingest")
    imp.add_argument("name")
    imp.add_argument("--thread", required=True)
    imp.add_argument("--models", type=Path)
    voice = subs.add_parser("speech")
    voice.add_argument("name")
    voice.add_argument("--model", required=True, type=Path)
    voice.add_argument("--speakers", type=Path)
    for cmd in ("album", "studio", "compare", "date", "backup", "verify", "restore"):
        subs.add_parser(cmd).add_argument("file", type=Path)
    picture = subs.add_parser("photo")
    picture.add_argument("name")
    picture.add_argument("mode", choices=["archive", "technical", "restore", "art"])
    picture.add_argument("--angle", type=int, default=0)
    picture.add_argument("--mask")
    picture.add_argument("--palette", type=Path)
    subs.add_parser("similar").add_argument("names", nargs="+")
    subs.add_parser("audit").add_argument("--save", action="store_true")
    ed = subs.add_parser("edition")
    ed.add_argument("mode", choices=["public", "family"])
    ed.add_argument("people", nargs="+")
    ed.add_argument("--browser")
    ed.add_argument("--approve")
    ed.add_argument("--dest", type=Path)
    opts = cli.parse_args()
    try:
        print(json.dumps(run(opts), ensure_ascii=False, indent=2))
    except (
        ValueError,
        TypeError,
        ImportError,
        OSError,
        KeyError,
        IndexError,
        StopIteration,
        BadZipFile,
        RuntimeError,
    ) as exc:
        cli.error(f"Проверьте данные, зависимости и пути · {exc}")


if __name__ == "__main__":
    main()
