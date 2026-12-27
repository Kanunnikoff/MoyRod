"""Поисковые написания, а не перевод имён или установление личности."""

import re
import unicodedata
from itertools import product

from correspondence import LIBRARY
from evidence import require
from journeys import ASSETS
from names import ROMAN, fold
from plates import read

SOURCES = read(ASSETS / "abroad.json")
WORDS = read(ASSETS / "crossings.json")
LIMIT = 16
# Частые графические замены в поиске. Не выдавать их за нормы конкретного
# паспорта. Имена в местной форме лучше брать с документа через alias.
RULES = {
    "ru": {},
    "uk": {"ы": "и", "и": "і", "э": "е", "ё": "ьо", "ъ": "’"},
    "be": {"и": "і", "щ": "шч", "ъ": "’"},
    "en": {"й": "y"},
    "de": {
        "в": "w",
        "ж": "sch",
        "з": "s",
        "й": "j",
        "х": "ch",
        "ц": "z",
        "ч": "tsch",
        "ш": "sch",
        "щ": "schtsch",
        "ю": "ju",
        "я": "ja",
    },
    "pl": {
        "в": "w",
        "ж": "ż",
        "й": "j",
        "х": "ch",
        "ц": "c",
        "ч": "cz",
        "ш": "sz",
        "щ": "szcz",
        "ю": "ju",
        "я": "ja",
    },
    "fr": {
        "ж": "j",
        "и": "i",
        "й": "ï",
        "у": "ou",
        "ч": "tch",
        "ш": "ch",
        "щ": "chtch",
        "ю": "iou",
        "я": "ia",
    },
    "cs": {
        "ж": "ž",
        "й": "j",
        "х": "ch",
        "ц": "c",
        "ч": "č",
        "ш": "š",
        "щ": "šč",
        "ю": "ju",
        "я": "ja",
    },
    "lv": {
        "ж": "ž",
        "й": "j",
        "х": "h",
        "ц": "c",
        "ч": "č",
        "ш": "š",
        "щ": "šč",
        "ы": "i",
        "ю": "ju",
        "я": "ja",
    },
    "lt": {
        "ж": "ž",
        "й": "j",
        "х": "ch",
        "ц": "c",
        "ч": "č",
        "ш": "š",
        "щ": "šč",
        "ы": "y",
        "ю": "iu",
        "я": "ia",
    },
    "et": {
        "ж": "ž",
        "й": "i",
        "х": "h",
        "ц": "ts",
        "ч": "tš",
        "ш": "š",
        "щ": "štš",
        "ю": "ju",
        "я": "ja",
    },
    "fi": {
        "ж": "ž",
        "й": "i",
        "х": "h",
        "ц": "ts",
        "ч": "tš",
        "ш": "š",
        "щ": "štš",
        "ю": "ju",
        "я": "ja",
    },
    "es": {
        "ж": "zh",
        "й": "i",
        "х": "j",
        "ц": "ts",
        "ч": "ch",
        "ш": "sh",
        "щ": "shch",
        "ю": "iu",
        "я": "ia",
    },
}


def alphabet(lang):
    base = (
        {}
        if lang in ("ru", "be", "uk")
        else {
            **ROMAN,
            "ё": "yo",
            "і": "i",
            "ї": "yi",
            "є": "ye",
            "ґ": "g",
            "ў": "u",
            "ѣ": "e",
            "ѳ": "f",
        }
    )
    return {**base, **RULES[lang]}


def variant(name, lang):
    rules = alphabet(lang)
    return "".join(rules.get(c, c) for c in name.lower()).title()


def plain(value):
    return "".join(
        c for c in unicodedata.normalize("NFD", value) if not unicodedata.combining(c)
    )


def forms(name, lang, aliases=()):
    # Порядок на входе фамилия, имя, отчество. Для составных имён
    # дополнительно сохраняем исходную строку без разбора.
    out = {}
    for raw in [name, *aliases]:
        out[raw] = None
        parts = raw.split()
        require(parts, "Нужно имя")
        sur, *tail = parts
        if re.search(r"(ова|ева|ина|ская|цкая)$", sur, re.IGNORECASE):
            other = re.sub("ая$", "ий", sur) if sur.endswith("ая") else sur[:-1]
        else:
            other = sur
        for surname in dict.fromkeys([sur, other]):
            first = tail[:1]
            for group in [
                [surname, *tail],
                [*tail, surname],
                [*first, surname],
                [surname, *first],
                [*first, *[p[0] + "." for p in tail[1:]], surname],
                [surname],
            ]:
                text = variant(" ".join(group), lang)
                out[text] = None
                if lang == "en":
                    out[variant(" ".join(group).replace("й", "и"), lang)] = None
                if lang not in ("ru", "be", "uk"):
                    out[plain(text)] = None
                if lang == "ru":
                    out[re.sub(r"([бвгджзклмнпрстфхцчшщ])\b", r"\1ъ", text)] = None
                    out[text.replace("ё", "е")] = None
    return list(out)


def reverse(raw, lang):
    # Предпочитаем длинные сочетания, оставляем и альтернативные разбиения.
    # Ограничение действует на каждом шаге во избежание перебора 2**n.
    rules = alphabet(lang)
    require(
        lang not in ("ru", "uk", "be") and 0 < len(raw) <= 256,
        "Выберите латинскую запись до 256 знаков",
    )
    pairs = sorted(
        ((v, k) for k, v in rules.items() if v and k not in "ѣѳієґўї"),
        key=lambda x: -len(x[0]),
    )
    # В одной карточке могут соседствовать разные способы транслитерации.
    pairs.extend((v, k) for k, v in ROMAN.items() if v and (v, k) not in pairs)
    pairs.sort(key=lambda x: -len(x[0]))
    raw = raw.casefold()
    dp = {len(raw): [""]}
    for i in reversed(range(len(raw))):
        options = [(v, k) for v, k in pairs if raw.startswith(v, i)]
        if not options:
            options = [(raw[i], raw[i])]
        dp[i] = list(
            dict.fromkeys(k + tail for v, k in options for tail in dp[i + len(v)])
        )[:LIMIT]
    return [s.title() for s in dp[0]]


def ocr(value):
    for a, b in (
        ("rn", "m"),
        ("m", "rn"),
        ("l", "1"),
        ("o", "0"),
        ("и", "н"),
        ("е", "с"),
    ):
        if a in value.lower():
            yield value.lower().replace(a, b, 1)


def queries(raw, lang, code, place, year, aliases=()):
    src = SOURCES[code]
    variants = forms(raw, lang, aliases)
    words = WORDS[lang]["terms"]
    names = list(dict.fromkeys([variant(raw, lang), *variants]))
    return {
        "source": src,
        "review": "Только варианты для ручной проверки. Не отправлено",
        "queries": list(
            dict.fromkeys(
                [f'"{n}" {place} {year}'.strip() for n in names]
                + [
                    f'"{n}" {place} {word}'.strip()
                    for n, word in product(names[:2], words + src["terms"])
                ]
                + [f"{x} {place}" for n in names[:2] for x in ocr(n)]
            )
        ),
    }


def letter(lang, context):
    row = WORDS[lang]
    intro, request, price, end = row.get("letter") or (
        *LIBRARY["languages"][lang][:1],
        row["request"],
        *LIBRARY["languages"][lang][2:],
    )
    return {
        "status": "Только черновик",
        "topic": row["subject"],
        "text": f"{intro}\n\n{context}\n\n{request}\n\n{price}\n\n{end}",
        "check": "Сверить язык, адресата, архивный шифр и прежнюю цепочку. Показать полный текст и дождаться согласия",
    }


def compare_records(a, b, lang):

    def keys(value):
        values = [value, variant(value, lang), plain(variant(value, lang))]
        if lang == "en":
            values.append(variant(value.replace("й", "и"), lang))
        return {fold(t) for t in values}

    def family(v):
        return set().union(*(keys(x) for x in v))

    def names(row):
        return {
            fold(x)
            for x in forms(row["name"], lang, row.get("aliases", []))
            if " " in x
        } | {fold(row["name"])}

    from dating import period

    result = {}
    for field in ("name", "born", "died", "place", "relatives"):
        x, y = a.get(field), b.get(field)
        if not x or not y:
            result[field] = "нет данных"
            continue
        if field in ("born", "died"):
            s, t = period({"date": x}), period({"date": y})
            match = s.first <= t.last and t.first <= s.last
        elif field == "name":
            match = names(a) & names(b)
        elif field == "relatives":
            require(
                isinstance(x, list) and isinstance(y, list),
                "Родственников задайте списком",
            )
            match = family(x) & family(y)
            result["common_forms"] = sorted(match)
        else:
            match = keys(x) & keys(y)
        result[field] = (
            "есть пересечение" if match else "расхождение написаний или данных"
        )
    return {
        "fields": result,
        "decision": "Только сопоставление. Проверить подлинники и независимость источников",
    }
