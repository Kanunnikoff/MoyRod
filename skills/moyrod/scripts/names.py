"""Словарь расширяет поисковый запрос. Каждый вариант остаётся самостоятельным чтением."""

import json
import re
import unicodedata
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from evidence import require

LEXICON = Path(__file__).resolve().parents[1] / "assets" / "name-variants.json"
REPLACEMENTS = str.maketrans("ёіѣѳѵ", "еиефи")
ROMAN = dict(
    zip(
        "абвгдежзийклмнопрстуфхцчшщъыьэюя",
        [
            "a",
            "b",
            "v",
            "g",
            "d",
            "e",
            "zh",
            "z",
            "i",
            "i",
            "k",
            "l",
            "m",
            "n",
            "o",
            "p",
            "r",
            "s",
            "t",
            "u",
            "f",
            "kh",
            "ts",
            "ch",
            "sh",
            "shch",
            "-",
            "y",
            "-",
            "e",
            "yu",
            "ya",
        ],
        strict=True,
    )
)
ROMAN.update({"ь": "", "ъ": ""})


def fold(value):
    simple = unicodedata.normalize("NFKC", value).casefold().translate(REPLACEMENTS)
    return re.sub("ъ\\b", "", re.sub("[\u0300\u0301]", "", simple)).strip()


def roman(value):
    return "".join(ROMAN.get(c, c) for c in fold(value))


class Names:
    def __init__(self, people, spellings, dictionary, surnames=()):
        self.originals = defaultdict(list)
        self.literal = defaultdict(lambda: defaultdict(set))
        self.keys = defaultdict(lambda: defaultdict(set))
        self.dictionary = defaultdict(set)
        # Не вычисляем транзитивное замыкание. «Саша» встречается в двух
        # группах и не делает имена Александр и Александра равнозначными.
        for group in json.loads(LEXICON.read_text(encoding="utf8")) + dictionary:
            require(
                isinstance(group, list)
                and len(group) > 1
                and all(isinstance(w, str) and w.strip() for w in group),
                "Задайте варианты отдельными группами",
            )
            for w in group:
                self.dictionary[fold(w)].update(group)
        self.surnames = defaultdict(set)
        # Гипотезы чтения фамилий действуют только в одном проекте.
        for group in surnames:
            require(
                isinstance(group, list)
                and len(group) > 1
                and all(isinstance(w, str) and w.strip() for w in group),
                "Укажите варианты фамилии",
            )
            for word in group:
                self.surnames[fold(word)].update(group)
        for pid, p in people.items():
            self.keys[pid]["фамилия"] = set()
            self.add(pid, p["name"])
            for married in re.split("[,;/]", p.get("married", "")):
                if married.strip():
                    self.add(
                        pid, married.strip() + " " + " ".join(p["name"].split()[1:])
                    )
        for row in spellings:
            self.originals[row["person"]].append(row)
            self.add(row["person"], row["text"])

    def variants(self, word):
        return {word, fold(word), roman(word), *self.dictionary[fold(word)]}

    def add(self, pid, value):
        words = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", value)
        if not words or "[" in value:
            return
        for key, word in zip(("фамилия", "имя", "отчество"), words, strict=False):
            self.literal[pid][key].add(fold(word))
            forms = (
                self.variants(word)
                if key != "фамилия"
                else {word, roman(word), *self.surnames[fold(word)]}
            )
            self.keys[pid][key].update(fold(x) for x in forms)

    def queries(self, p):
        words = p["name"].split()
        if len(words) < 2 or "[" in p["name"]:
            return []
        variants = (
            self.variants(words[1]) | self.surnames[fold(words[0])] | {roman(words[0])}
        )
        original = set(map(fold, words))
        choices = {
            fold(w): w
            for w in sorted(variants, reverse=True)
            if fold(w) not in original
        }
        return sorted(choices.values())

    def pairs(self, explicit):
        # Сначала отбираем по фамилии, затем проверяем имя. Сходные на слух
        # фамилии сравниваются только по явному запросу или записи документа.
        buckets = defaultdict(set)
        pairs = set()
        for a, b in explicit:
            require(
                a in self.keys and b in self.keys and a != b,
                "Проверьте пару для сопоставления",
            )
            pairs.add(tuple(sorted((a, b))))
        for pid, keys in self.keys.items():
            for surname in keys["фамилия"]:
                if len(surname) > 1:
                    buckets[surname].add(pid)
        for group in buckets.values():
            for a, b in combinations(sorted(group), 2):
                if self.compare(a, b, "имя") in {"совпадает", "вариант", "инициалы"}:
                    pairs.add((a, b))
        return sorted(pairs)

    def compare(self, a, b, key):
        x, y = self.keys[a][key], self.keys[b][key]
        if not x or not y:
            return "нет данных"
        common = (self.literal[a][key] & y) | (self.literal[b][key] & x)
        if common:
            if all(len(v) == 1 for v in common):
                return "инициалы"
            return (
                "совпадает"
                if self.literal[a][key] & self.literal[b][key]
                else "вариант"
            )
        if any(
            (len(i) == 1 or len(j) == 1) and i[0] == j[0]
            for i in x
            for j in y
            if i and j
        ):
            return "инициалы"
        return "различается"
