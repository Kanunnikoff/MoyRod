"""Отдельные издания для передачи. Новый набор разрешённых данных собирается с нуля."""

import hashlib
import re
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

from evidence import SCHEMA, require
from plates import read
from remembrance import approved
from workspace import DRAFT, OUTPUTS, editable_state, locked, safe


def selection(source, mode, ids):
    require(mode in {"family", "public"}, "Выберите вид издания")
    public = mode == "public"
    selected = set(ids)
    people = {
        r["id"]: r
        for r in source["people"]
        if r["id"] in selected and r["status"] == "family"
    }
    require(
        selected == set(people) and source["root"] in people,
        "Нужны участники подтверждённой ветви с корнем",
    )
    aliases = {key: f"P{i}" for i, key in enumerate(people, 1)}
    sources = {x["id"]: x for x in source["sources"]}
    mapping = {}
    groups = {}
    out = {
        "schema": SCHEMA,
        "title": "История семьи" if public else "Семейное издание",
        "root": aliases[source["root"]],
        "people": [],
        "links": [],
        "entries": [],
        "media": [],
        "log": [],
        "sources": [],
        "research": {"memories": []},
    }

    def refs(row):
        keys = []
        for old in row["refs"]:
            if old not in mapping:
                src = sources[old]
                key = f"S{len(mapping) + 1}"
                mapping[old] = key
                group = groups.setdefault(src["origin"], f"G{len(groups) + 1}")
                out["sources"].append(
                    {
                        "id": key,
                        "kind": src["kind"],
                        "origin": group,
                        "title": f"Источник {key}",
                        "locator": "Фонд семьи · " + group,
                    }
                )
            keys.append(mapping[old])
        return keys

    # Личные коды, описания источников, гипотезы и прежние вложения могут
    # содержать имена. Ничего из этих полей не копируется по умолчанию.
    for pid, p in people.items():
        alias = aliases[pid]
        name = "Участник " + alias[1:] if public else p["name"]
        item = {
            "id": alias,
            "name": name,
            "status": "family",
            "refs": refs(p),
            "category": p["category"],
        }
        if not public:
            for k in ("born", "died", "married", "uncertain"):
                if k in p:
                    item[k] = p[k]
            for k, f in p.get("evidence", {}).items():
                elem = {"category": f["category"], "refs": refs(f)}
                if f["category"] in {"lead", "conflict"}:
                    elem["verify"] = "Требуется сверка"
                item.setdefault("evidence", {})[k] = elem
        if p["category"] in {"lead", "conflict"}:
            item.update(
                verify="Требуется сверка",
                uncertain=[k for k in ("name", "born", "died", "married") if k in item],
            )
        out["people"].append(item)
    for edge in source["links"]:
        a, b = edge["a"], edge["b"]
        if {a, b} <= selected:
            out["links"].append(
                {
                    "a": aliases[a],
                    "b": aliases[b],
                    "kind": edge["kind"],
                    "verified": edge["verified"],
                    "method": edge["method"],
                    "reason": "Обоснование хранится у составителя",
                    "refs": refs(edge),
                }
            )
    for row in approved(source):
        if not set(row.get("people", [])) <= selected:
            continue
        if public:
            brief = row.get("public")
            if not brief or brief.get("approved") is not True:
                continue
            # В открытую версию идут только специально подготовленные выдержки.
            # Сохраняем категорию исходного утверждения даже в кратком пересказе.
            # Даже проверенная вручную выдержка может содержать забытое
            # полное имя. Простая проверка ловит точные совпадения, но
            # псевдонимы, склонения и косвенные признаки проверяет человек.
            excerpt_words = (
                " ".join((brief["title"], brief["text"])).casefold().replace("ё", "е")
            )
            for person in source["people"]:
                for name in (person["name"], person.get("married", "")):
                    words = re.findall(
                        r"[а-яa-z-]{4,}", name.casefold().replace("ё", "е")
                    )
                    for part in words:
                        require(
                            not re.search(
                                r"\b" + re.escape(part) + r"\b", excerpt_words
                            ),
                            "В публичной выдержке возможно имя. Обезличьте текст",
                        )
            require(
                type(brief["fact"]) is int and 0 <= brief["fact"] < len(row["facts"]),
                "Укажите номер утверждения от нуля",
            )
            fact = row["facts"][brief["fact"]]
            excerpt = {
                "category": fact["category"],
                "text": brief["text"],
                "refs": refs(fact),
            }
            if fact["category"] in {"lead", "conflict"}:
                excerpt["verify"] = "Сверить с подлинником"
            if fact.get("uncertain"):
                excerpt["uncertain"] = True
            item = {
                "kind": "life",
                "title": brief["title"],
                "facts": [excerpt],
                "cleared": True,
                "refs": refs(row),
            }
        else:
            if row.get("family") is not True:
                continue
            item = deepcopy(row)
            item.pop("public", None)
            item["refs"] = refs(row)
            for entry in item["facts"] + item.get("transfers", []):
                entry["refs"] = refs(entry)
            for mark in item.get("marks", []):
                if mark.get("person"):
                    mark["person"] = aliases[mark["person"]]
        item["id"] = f"M{len(out['research']['memories']) + 1}"
        item["people"] = [aliases[p] for p in row.get("people", [])]
        out["research"]["memories"].append(item)
    return out


def edition(root, mode, ids, browser=None, approval=None, dest=None):
    from book import Book, render

    require(
        bool(approval) == bool(dest),
        "Для выпуска нужны код просмотра и новый каталог вместе",
    )
    with locked(root), tempfile.TemporaryDirectory() as tmp:
        require(
            not safe(root, DRAFT).exists(),
            "Завершите черновик перед подготовкой издания",
        )
        original = safe(root, "family.json").read_bytes()
        source = read(root / "family.json")
        Book(root, source)
        data = selection(source, mode, ids)
        folder = Path(tmp)
        (folder / "notes").mkdir()
        from plates import write

        write(folder / "family.json", data)
        # Фон берётся из комплекта. Только отобранные копии из media.
        for row in data["research"]["memories"]:
            for key in ("file", "back"):
                if key in row:
                    name = row[key]
                    require(not Path(name).is_absolute(), "Проверьте путь")
                    src = safe(root, Path("media") / name)
                    new = safe(folder, Path("media") / name)
                    new.parent.mkdir(exist_ok=True, parents=True)
                    shutil.copyfile(src, new)
        book = Book(folder, data, abridged=True)
        page = book.html().encode()
        digest = hashlib.sha256(page).hexdigest()
        require((root / "family.json").read_bytes() == original, "Проект изменился")
        if not approval:
            path = safe(root, "vault/previews")
            path.mkdir(exist_ok=True, parents=True)
            view = safe(path, mode + "-" + digest + ".htm")
            if not view.exists():
                with view.open("xb") as f:
                    f.write(page)
            require(view.read_bytes() == page, "Изменился файл просмотра")
            return {
                "preview": str(view),
                "digest": digest,
                "records": len(data["research"]["memories"]),
            }
        require(
            digest == approval
            and safe(
                root, "vault/previews/" + mode + "-" + digest + ".htm"
            ).read_bytes()
            == page,
            "Просмотрите актуальное издание",
        )
        require(not dest.exists() and not dest.is_symlink(), "Нужен новый каталог")
        render(folder, book, "", browser, None, editable_state(folder))
        require(
            (folder / "book.htm").read_bytes() == page
            and (root / "family.json").read_bytes() == original,
            "Издание изменилось",
        )
        with tempfile.TemporaryDirectory(dir=dest.parent) as work:
            output = Path(work) / "books"
            output.mkdir()
            for name in OUTPUTS:
                shutil.copyfile(folder / name, output / name)
            output.rename(dest)
        return {"edition": mode, "digest": digest}
