"""Локальный разбор описей. Сохраняет исходные строки и место каждого чтения."""

import argparse
import csv
import io
import json
import re
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path
from zipfile import ZipFile

from evidence import require
from names import fold

MAX_INPUT = 128_000_000
MAX_CELLS = 1_000_000
MAX_COLUMNS = 256
HEADERS = {
    "fund": ("фонд", "номер фонда", "№ фонда", "ф"),
    "inventory": ("опись", "номер описи", "№ описи", "оп"),
    "case": (
        "дело",
        "ед хр",
        "единица хранения",
        "№ дела",
        "номер дела",
        "д",
        "№ ед хр",
    ),
    "title": (
        "наименование",
        "заголовок",
        "название",
        "заголовок дела",
        "наименование дела",
        "название дела",
        "содержание",
        "заголовки дел",
    ),
    "dates": (
        "крайние даты",
        "год",
        "годы",
        "даты",
        "дата",
        "период",
        "крайние даты дела",
    ),
    "pages": (
        "листов",
        "листы",
        "количество листов",
        "кол во листов",
        "количество листов в деле",
    ),
    "places": ("населенный пункт", "селение", "место", "населенные пункты"),
    "institutions": ("организация", "учреждение", "церковь", "храм", "приход"),
    "images": (
        "сканы",
        "оцифровка",
        "электронная копия",
        "цифровая копия",
        "наличие оцифровки",
    ),
    "former": ("старый шифр", "прежний шифр"),
}
NUMBER = r"(?:[А-ЯA-Z]{1,3}[-–]?)?\d+[\w/-]*"
PATTERNS = {
    k: re.compile(rf"(?<!\w){label}\s*(?:[.:]\s*)?№?\s*({NUMBER})(?!\w)", re.IGNORECASE)
    for k, label in {
        "fund": r"(?:фонд|ф)",
        "inventory": r"(?:опись|оп)",
        "case": r"(?:дело|д|ед\.\s*хр)",
    }.items()
}
YEAR = re.compile(r"(?<!\d)(?:1[5-9]|20)\d{2}(?!\d)")
ENTITY = r"[А-ЯЁІѢA-Z][\wёіѣъ-]*(?:\s+[А-ЯЁІѢA-Z][\wёіѣъ-]*){0,2}"
SITE = re.compile(
    rf"(?<!\w)(?i:села|село|деревня|деревни|с\.|г\.|хутор[а]?|слобода|дер\.)\s+({ENTITY})"
)
ORG = re.compile(
    rf"(?<!\w)(?!(?i:книга|дело|метрики|фонд|опись|ведомость|список)\b)({ENTITY}\s+(?i:церк(?:овь|ви)|школ[аы]|училищ[ае]|кост[её]л[а]?|мечет[ьи]|синагог[аи]|гимнази[яи]|управ[аы]|монастыр[ья]))"
)


def simplify(s):
    return " ".join(re.sub(r"[^\w№]+", " ", fold(s)).split())


HEADER_LOOKUP = {
    simplify(label): k for k, labels in HEADERS.items() for label in labels
}


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cell = None
        self.row = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in ("td", "th"):
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(self.cell))
            self.cell = None
        if tag == "tr" and self.row:
            self.rows.append(self.row)


def office(path):
    from defusedxml import ElementTree as ET

    with ZipFile(path) as archive:
        require(
            sum(z.file_size for z in archive.infolist()) <= MAX_INPUT,
            "Слишком большой документ",
        )
        if path.suffix.lower() == ".docx":
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            body = ET.fromstring(
                archive.read("word/document.xml"), forbid_dtd=True
            ).find(ns + "body")

            def content(el):
                return "".join(t.text or "" for t in el.iter(ns + "t"))

            for i, node in enumerate(body, 1):
                if node.tag == ns + "p":
                    yield f"Абзац {i}", [content(node)]
                elif node.tag == ns + "tbl":
                    for j, row in enumerate(node.findall(ns + "tr"), 1):
                        yield (
                            f"Таблица {i} · строка {j}",
                            [content(c) for c in row.findall(ns + "tc")],
                        )
            return
    from openpyxl import load_workbook

    # Формулы и внешние ссылки не выполняем. В ячейках формул виден только сохранённый результат.
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        for sheet in book:
            require(
                (sheet.max_column or 1) <= MAX_COLUMNS
                and (sheet.max_column or 1) * (sheet.max_row or 1) <= MAX_CELLS,
                "Слишком большая таблица",
            )
            yield sheet.title, None
            for i, row in enumerate(sheet.values, 1):
                yield (
                    f"{sheet.title} · строка {i}",
                    ["" if v is None else str(v) for v in row],
                )
    finally:
        book.close()


def rows(path, models=None, lang="rus", encoding="utf-8-sig"):
    require(
        path.is_file() and path.stat().st_size <= MAX_INPUT, "Проверьте файл и размер"
    )
    ext = path.suffix.lower()
    if ext in (".docx", ".xlsx"):
        yield from office(path)
        return
    if ext in (".html", ".htm", ".csv", ".tsv", ".txt"):
        raw = path.read_text(encoding=encoding)
        if ext in (".html", ".htm"):
            parser = Tables()
            parser.feed(raw)
            parser.close()
            require(parser.rows, "В HTML нет строк таблицы")
            values = parser.rows
        elif ext == ".txt":
            values = ([line] for line in raw.splitlines())
        else:
            try:
                dia = csv.Sniffer().sniff(raw[:8192], delimiters=";,\t|")
            except csv.Error:
                dia = csv.excel_tab if ext == ".tsv" else csv.excel
            values = csv.reader(io.StringIO(raw), dialect=dia)
        for i, row in enumerate(values, 1):
            yield f"Строка {i}", row
        return
    from plates import EXTENSIONS, pages

    require(ext in EXTENSIONS, "Неизвестный формат")
    if ext == ".pdf" and not models:
        from pypdf import PdfReader

        for n, page in enumerate(PdfReader(path).pages, 1):
            lines = page.extract_text(extraction_mode="layout").splitlines()
            if not any(s.strip() for s in lines):
                yield f"Страница {n} · требуется распознавание", ["[нет текста]"]
            for i, line in enumerate(lines, 1):
                yield f"Страница {n} · строка {i}", re.split(r"\s{2,}", line.strip())
        return
    require(
        models, "Для снимков укажите --models либо передайте проверенное чтение в TXT"
    )
    from reading import recognize

    for n, im in pages(path):
        try:
            result = recognize(im, models, lang)
        except (RuntimeError, ValueError) as err:
            yield f"Кадр {n} · ошибка чтения", [str(err)]
            continue
        for i, row in enumerate(result["lines"], 1):
            yield f"Кадр {n} · распознавание · строка {i}", [row["literal"]]


def extract(stream, fund="", inventory=""):
    columns = {}
    defaults = {"fund": fund, "inventory": inventory}
    current = defaults.copy()
    for at, raw in stream:
        if raw is None:
            current = defaults.copy()
            columns = {}
            continue
        cells = [" ".join(x.split()) for x in raw]
        text = " ".join(cells).strip()
        if not text:
            continue
        headings = {
            i: HEADER_LOOKUP[key]
            for i, x in enumerate(cells)
            if (key := simplify(x)) in HEADER_LOOKUP
        }
        if len(headings) >= 2:
            columns = headings
            continue
        # На одиночной строке шифр читаем явно. Номер по порядку не равен шифру дела.
        row = (
            {k: cells[i] for i, k in columns.items() if i < len(cells) and cells[i]}
            if len(cells) > 1
            else {}
        )
        if not row:
            row = {
                k: m[1]
                for k, pattern in PATTERNS.items()
                if (m := pattern.search(text))
            }
            row["title"] = text
            count = re.search(r"(\d+)\s*(?:л\.|лист(?:ов|а)?\b)", text, re.IGNORECASE)
            if count:
                row["pages"] = count[1]
        if row.get("fund") and row["fund"] != current["fund"]:
            current["inventory"] = ""
        for k in defaults:
            if row.get(k):
                current[k] = row[k]
            elif current[k]:
                row[k] = current[k]
        title = row.get("title", text)
        # Номер фонда или дела из четырёх цифр нельзя автоматически считать годом.
        dates = title
        for pattern in PATTERNS.values():
            dates = pattern.sub(" ", dates)
        years = YEAR.findall(row.get("dates", dates))
        if years:
            row["years"] = list(map(int, years))
        if "places" not in row and (places := SITE.findall(title)):
            row["places"] = ", ".join(places)
        if "institutions" not in row and (orgs := ORG.findall(title)):
            row["institutions"] = ", ".join(orgs)
        if "images" not in row and (
            mark := re.search(
                r"(?:не\s+)?оцифрован[аоы]?|(?:есть|нет)\s+сканов", text, re.IGNORECASE
            )
        ):
            row["images"] = mark[0]
        yield {**row, "at": at, "raw": raw, "review": True}


def match(row, query):
    needle = simplify(query)
    require(needle, "Пустое условие поиска")
    hay = simplify(" ".join(row["raw"] + [row.get(k, "") for k in HEADERS]))
    if f" {needle} " in f" {hay} ":
        return "совпадение"
    tokens = needle.split()
    words = hay.split()
    # Не сближаем цифры, короткие топонимы и номера дел. Одна опечатка
    # в названии даёт лишь кандидата, не исправление исходной строки.
    for i in range(len(words) - len(tokens) + 1):
        pairs = zip(tokens, words[i : i + len(tokens)])
        if all(
            a == b
            or (
                min(len(a), len(b)) >= 5
                and a.isalpha()
                and b.isalpha()
                and SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.8
            )
            for a, b in pairs
        ):
            return "проверить написание"
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    for opt in ("fund", "inventory", "find"):
        p.add_argument("--" + opt, default="")
    p.add_argument("--encoding", default="utf-8-sig")
    p.add_argument("--models", type=Path)
    p.add_argument("--lang", default="rus")
    a = p.parse_args()
    for row in extract(rows(a.file, a.models, a.lang, a.encoding), a.fund, a.inventory):
        if a.find:
            row["match"] = match(row, a.find)
            if (
                not row["match"]
                and "ошибка чтения" not in row["at"]
                and "требуется распознавание" not in row["at"]
            ):
                continue
        print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
