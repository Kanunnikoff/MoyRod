"""Параллельное чтение строк и построение запросов без отправки материалов."""

import argparse
import json
import os
import re
import unicodedata
from html import escape
from pathlib import Path

from book import text
from borders import forms
from evidence import require
from menology import variants
from names import roman
from plates import read
from reading import MARK

LEX = read(Path(__file__).resolve().parents[1] / "assets/parallel.json")
TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)


def plain(value):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", value.casefold().replace("ł", "l"))
        if not unicodedata.combining(c)
    )


def gloss(line, code):
    exact = {
        v.casefold(): meaning for meaning, words in LEX[code].items() for v in words
    }
    result = []
    for match in TOKEN.finditer(line):
        token = match[0].casefold()
        meanings = (
            [exact[token]]
            if token in exact
            else sorted(
                {meaning for k, meaning in exact.items() if plain(k) == plain(token)}
            )
        )
        if meanings:
            result.append(
                {
                    "original": match[0],
                    "offset": match.start(),
                    "meanings": meanings,
                    "check": token not in exact or token == "geb" or len(meanings) > 1,
                }
            )
    return result


def search(name, place, kind, code, aliases=()):
    text(name)
    text(place)
    for alias in aliases:
        text(alias)
    # Церковные варианты имени применимы для поиска, а не замены оригинала.
    parts = name.split()
    names = [name, *aliases]
    if len(parts) > 1:
        for group in variants(parts[1]):
            names.extend(" ".join([parts[0], v, *parts[2:]]) for v in group)
    variants_out = list(
        dict.fromkeys(
            names
            + (
                [roman(n) for n in names]
                if code == "la"
                else forms(name, code, aliases)
            )
        )
    )
    words = LEX[code][kind]
    return {
        "forms": variants_out,
        "terms": words,
        "queries": [f'"{n}" "{place}" {word}' for n in variants_out for word in words],
    }


def compare(data):
    result = []
    for i, line in enumerate(data, 1):
        raw = line["literal"]
        text(raw)
        lang = line.get("language")
        if lang:
            require(lang in LEX, "Неизвестный язык")
        matches = {k: gloss(raw, k) for k in ([lang] if lang else LEX)}
        scores = {k: sum(1 for m in v if not m["check"]) for k, v in matches.items()}
        translation = line.get("translation", "")
        warnings = []
        if not lang:
            warnings.append("Уточнить язык по заголовку и соседним строкам")
        if not translation:
            warnings.append("Нет перевода")
        if MARK.search(raw + " " + translation) or line.get("alternatives"):
            warnings.append("Есть спорные чтения")
        if translation and re.findall(r"\d+", raw) != re.findall(r"\d+", translation):
            warnings.append("Сверить числа и порядок дат")
        if any(m["check"] for v in matches.values() for m in v):
            warnings.append("Сверить сокращения или диакритику")
        if not line.get("reviewed") is True:
            warnings.append("Требуется сверка с оригиналом")
        result.append(
            {
                "line": i,
                "source": line.get("locator", ""),
                "literal": raw,
                "translation": translation,
                "transliteration": line.get("transliteration", ""),
                "alternatives": line.get("alternatives", []),
                "glosses": {
                    k: matches[k]
                    for k in sorted(scores, key=scores.get, reverse=True)
                    if matches[k]
                },
                "check": warnings,
            }
        )
    require(result, "Нет строк")
    return result


def sheet(rows):
    def cell(v):
        return "<td>" + escape(str(v)) + "</td>"

    out = [
        """<!doctype html><html lang="ru"><meta charset="utf-8"><title>Мой Род · Параллельное чтение</title>
<style>body{margin:4%;color:#173b34;font:18px/1.5 Georgia,serif}table{width:100%;border-collapse:collapse;table-layout:fixed}th{background:#173b34;color:white}td,th{padding:12px;overflow-wrap:anywhere;white-space:pre-wrap;vertical-align:top;border:1px solid #cec6b4}tr:nth-child(even){background:#faf6ea}tr{break-inside:avoid}td:last-child{color:#853320}@page{size:A4 landscape}</style>
<h1>Мой Род · Параллельное чтение</h1><p>Рабочая копия. Сверьте чтение по снимку.</p><table><thead><tr><th>Строка и оригинал</th><th>Транслитерация и перевод</th><th>Подсказки</th><th>Проверить</th></tr></thead><tbody>"""
    ]
    for r in rows:
        terms = [
            f"{lang} · {x['original']} — {', '.join(x['meanings'])}"
            for lang, ms in r["glosses"].items()
            for x in ms
        ]
        out.append(
            "<tr>"
            + cell(f"{r['line']} · {r['source']}\n{r['literal']}")
            + cell(r["transliteration"] + "\n" + r["translation"])
            + cell("\n".join(terms))
            + cell("\n".join(r["check"] + r["alternatives"]))
            + "</tr>"
        )
    return "".join(out) + "</tbody></table></html>"


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    q = sub.add_parser("search")
    q.add_argument("language", choices=LEX)
    q.add_argument("name")
    q.add_argument("place")
    q.add_argument("kind")
    q.add_argument("--alias", action="append", default=[])
    r = sub.add_parser("read")
    r.add_argument("file", type=Path)
    r.add_argument("--html", type=Path)
    a = cli.parse_args()
    try:
        if a.mode == "read":
            result = compare(read(a.file))
            if a.html:
                content = sheet(result)
                with a.html.open("x", encoding="utf8") as f:
                    f.write(content)
        else:
            result = search(a.name, a.place, a.kind, a.language, a.alias)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as e:
        cli.error(str(e))


if __name__ == "__main__":
    main()
