"""От адресов поиска к воспроизводимой проверке локальных фрагментов."""

import argparse, csv, hashlib, io, json, re, unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
from watch import NoRedirect
from deskio import emit, read_bytes, MAX

SITES = {
    "vgd": "https://forum.vgd.ru/439/",
    "fs": "https://www.familysearch.org/search/record/results/",
    "ww1": "https://gwar.mil.ru/heroes/",
    "ww2": "https://pamyat-naroda.ru/heroes/",
    "obd": "https://obd-memorial.ru/html/",
}


def fold(x):
    return " ".join(
        re.findall(
            r"\w+",
            unicodedata.normalize("NFC", x)
            .casefold()
            .translate(str.maketrans("ёѣі", "ееи"))
            .replace("ъ", ""),
        )
    )


def routes(names=(), place="", unit="", dgs="", source=None):
    result = []
    for code, base in SITES.items():
        if source and code != source:
            continue
        for name in dict.fromkeys(names or [""]):
            terms = [name, place]
            fields = {}
            if code == "fs":
                fields = {
                    "q.surname": name,
                    "q.birthLikePlace": place,
                    "q.filmNumber": dgs,
                }
                terms.append(dgs)
            if code in ("ww1", "ww2", "obd"):
                terms.append(unit)
                if code == "ww1":
                    fields = {
                        "last_name": name,
                        "birth_place": place,
                        "military_unit_name": unit,
                    }
                if code == "ww2":
                    fields = {"last_name": name}
            if not any(terms):
                continue
            params = urlencode({k: v for k, v in fields.items() if v})
            result.append(
                {
                    "source": code,
                    "url": base + ("?" + params if params else ""),
                    "query": " ".join(
                        ["site:" + urlsplit(base).hostname] + [t for t in terms if t]
                    ),
                    "state": "planned",
                }
            )
    return result


class Fragments(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.rows = []
        self.pending = []

    def flush(self):
        line = " ".join(" ".join(self.pending).split())
        if line:
            self.rows.append(line)
        self.pending = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.hidden += 1
        if tag in ("br", "p", "li", "tr", "div", "article", "h1", "h2"):
            self.flush()

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.hidden = max(0, self.hidden - 1)
        if tag in ("p", "li", "tr", "div", "article", "h1", "h2"):
            self.flush()

    def handle_data(self, data):
        if not self.hidden:
            self.pending.append(data)


def records(raw, ext, encoding):
    text = raw.decode(encoding)
    if ext == ".json":
        obj = json.loads(text)
        rows = (
            obj
            if isinstance(obj, list)
            else obj.get("entries")
            if isinstance(obj, dict)
            else None
        )
        if not isinstance(rows, list):
            raise ValueError("Нужен список результатов")
        return [json.dumps(r, ensure_ascii=False) for r in rows]
    if ext == ".csv":
        return [" ".join(row) for row in csv.reader(io.StringIO(text))]
    if ext in (".html", ".htm"):
        doc = Fragments()
        doc.feed(text)
        doc.close()
        doc.flush()
        return doc.rows
    return text.splitlines()


def forms(name):
    """Только регулярные модели. Обратный вывод мужской формы неоднозначен."""
    if " " in name:
        return set()
    if name.endswith(("ский", "цкий", "ская", "цкая")):
        return {
            name[:-2] + x
            for x in (
                "ий",
                "ого",
                "ому",
                "им",
                "ом",
                "ая",
                "ой",
                "ую",
                "ие",
                "их",
                "ими",
            )
        }
    base = name[:-1] if name.endswith(("ова", "ева", "ина", "ына")) else name
    if len(base) >= 4 and base.endswith(("ов", "ев", "ин", "ын")):
        return {
            base + x
            for x in ("", "а", "у", "ым", "е", "ой", "ою", "ых", "ыми", "ы", "ым", "у")
        }
    return set()


# Одно визуально близкое начертание. Не приравниваем похожие фамилии.
LOOKALIKES = (
    "ип",
    "пн",
    "ле",
    "о0o",
    "з3",
    "в8b",
    "аa",
    "рp",
    "хx",
    "кk",
    "уy",
    "тt",
    "нh",
    "сc",
    "еe",
    "шщ",
    "ьъ",
)


def similar(a, b):
    if len(a) < 5 or len(a) != len(b):
        return False
    changes = [(x, y) for x, y in zip(a, b) if x != y]
    return len(changes) == 1 and any(
        all(c in group for c in changes[0]) for group in LOOKALIKES
    )


def scan(
    raw, ext, names, place="", unit="", encoding="utf-8-sig", *, mode="forms", window=0
):
    variants = list(filter(None, map(fold, names)))
    filters = list(filter(None, map(fold, [place, unit])))
    if not (variants or filters):
        raise ValueError("Задайте имя, часть или место")
    if (
        mode not in {"exact", "forms", "ocr"}
        or window not in range(4)
        or (window and ext != ".txt")
    ):
        raise ValueError("Соседние строки допустимы только для текста, от 0 до 3")
    patterns = {n: n for n in variants}
    if mode != "exact":
        for v in variants:
            for form in sorted(forms(v)):
                patterns.setdefault(form, v)
    rows = records(raw, ext, encoding)
    keys = [fold(row) for row in rows]
    hits = []
    for i, key in enumerate(keys):
        lo = max(0, i - window)
        hi = min(len(rows), i + 1 + window)
        context = " " + " ".join(keys[lo:hi]) + " "
        if not all(" " + f + " " in context for f in filters):
            continue
        item = None
        for form, v in patterns.items():
            if " " + form + " " in " " + key + " ":
                item = (v, "exact" if form == v else "form")
                break
        if not item and mode == "ocr":
            item = next(
                (
                    (v, "ocr")
                    for token in key.split()
                    for f, v in patterns.items()
                    if similar(f, token)
                ),
                None,
            )
        if variants and not item:
            continue
        v, reason = item or (None, "filter")
        hits.append(
            dict(
                row=i + 1,
                variant=v,
                status="candidate",
                match=reason,
                span=[lo + 1, hi],
                context_only=any(" " + f + " " not in " " + key + " " for f in filters),
            )
        )
    return {
        "state": "fragments" if rows else "unread",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "count": len(rows),
        "hits": hits,
    }


def page(url):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.netloc != "forum.vgd.ru"
        or not re.fullmatch(r"/[0-9]+/(?:[0-9]+/)?(?:\d+\.htm)?", parts.path)
        or parts.query
        or parts.fragment
    ):
        raise ValueError("Только открытый раздел или тема ВГД")
    with build_opener(NoRedirect()).open(
        Request(url, headers={"User-Agent": "MoyRod/3 (single public page)"}),
        timeout=18,
    ) as resp:
        raw = resp.read(MAX + 1)
        if len(raw) > MAX or resp.headers.get_content_type() != "text/html":
            raise ValueError("Проверьте размер и формат")
        if re.search(
            rb"(?i)<title>[^<]*(captcha|access denied|just a moment|login)", raw
        ):
            raise ValueError("Страница недоступна")
        return raw, resp.headers.get_content_charset() or (
            "cp1251" if b"windows-1251" in raw[:4096].lower() else "utf-8-sig"
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", choices=list(SITES))
    p.add_argument("--name", action="append", default=[])
    for f in ("place", "unit", "dgs", "url"):
        p.add_argument("--" + f, default="")
    p.add_argument("--mode", choices=["exact", "forms", "ocr"], default="forms")
    p.add_argument("--window", type=int, default=0)
    p.add_argument("--encoding")
    p.add_argument("--out", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--online", action="store_true")
    g.add_argument("--file", type=Path)
    a = p.parse_args()
    result = {"routes": routes(a.name, a.place, a.unit, a.dgs, a.source)}
    if a.online or a.file:
        if a.online:
            if a.source != "vgd":
                p.error("Для этой базы используйте браузер и --file")
            try:
                raw, enc = page(a.url)
            except (OSError, ValueError) as e:
                p.error(f"Доступ не подтверждён. {e}")
            ext = ".html"
            result["page"] = a.url
        else:
            raw, ext, enc = read_bytes(a.file), a.file.suffix.lower(), "utf-8-sig"
            if ext in (".htm", ".html") and b"windows-1251" in raw[:4096].lower():
                enc = "cp1251"
        try:
            result["review"] = scan(
                raw,
                ext,
                a.name,
                a.place,
                a.unit,
                a.encoding or enc,
                mode=a.mode,
                window=a.window,
            )
        except (ValueError, LookupError) as e:
            p.error(f"Проверьте формат и кодировку (--encoding). {e}")
    if not result["routes"] and "review" not in result:
        p.error("Недостаточно условий")
    emit(result, a.out)


if __name__ == "__main__":
    main()
