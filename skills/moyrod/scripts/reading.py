"""Предложения для проверки. Автоматическое чтение не устанавливает личность."""

import re
import subprocess
import tempfile
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from evidence import norm, require
from plates import read, region, sha

LEX = read(Path(__file__).resolve().parents[1] / "assets/lexicon.json")
MARK = re.compile(r"\[[^]]*]|\?")
FIELDS = ("surname", "name", "patronymic", "date", "kinship")
ROLES = r"жених|невеста|отец|мать|сын|дочь|вдова|жена|муж|родители|воспр\.|воспр[иі]емни(?:ки|к|ца)|поручител[ьи]|свидетел[ьи]|кр[её]стн(?:ый|ая)|священник|диакон|псаломщик|учитель(?:ница)?|ученик|глава|брат|сестра|умер(?:ший|шая)?|родился|родилась"
NAME = r"[А-ЯЁІѲѢA-Z][а-яёіѣѳъa-z]+(?:-[А-ЯЁA-Z][а-яёa-z]+)?"
PERSON = re.compile(
    rf"(?<!\w)(?P<role>(?i:{ROLES}))[ъь]?(?!\w)[\s:—,]+(?P<names>{NAME}(?: +{NAME}){{0,2}}(?:(?:, | и ){NAME}(?: +{NAME}){{0,2}})*)"
)
DATE = re.compile(r"\b(?:\d{1,2}[./-]\d{1,2}[./-])?(?:1[5-9]|20)\d\d\b")


def modern(s):
    return re.sub(
        "ъ\\b",
        "",
        s.translate(str.maketrans("ѣѢіІѳѲёЁ", "еЕиИфФеЕ")),
        flags=re.IGNORECASE,
    )


def suggest(s):
    folded = norm(modern(s))
    types = sorted(
        [
            {
                "type": k,
                "fields": fields,
                "matches": sorted(set(re.findall(pattern, folded))),
            }
            for k, (pattern, fields) in LEX["types"].items()
            if re.search(pattern, folded)
        ],
        key=lambda r: -len(r["matches"]),
    )
    terms = {
        k: v
        for k, v in LEX["glossary"].items()
        if re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", folded)
    }
    role_matches = list(PERSON.finditer(s))
    mentions = [
        {"name": person, "role": m["role"], "reviewed": False}
        for m in role_matches
        for person in re.split(r", | и ", m["names"])
    ]
    return {
        "unassigned": [
            m.group()
            for m in re.finditer(rf"{NAME}(?: +{NAME}){{1,2}}", s)
            if not any(r.start() <= m.start() < r.end() for r in role_matches)
        ],
        "types": types,
        "terms": terms,
        "mentions": mentions,
        "dates": DATE.findall(s),
    }


def delta(a, b):
    a, b = a.split(), b.split()
    return [
        {"from": a[i:j], "to": b[k:l], "at": i + 1}
        for op, i, j, k, l in SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
        if op != "equal"
    ]


def score(pairs):
    result = {}
    for field in FIELDS:
        counts = Counter()
        for pair in pairs:
            a, b = (item.get(field, "") for item in (pair["expected"], pair["actual"]))
            if not a and not b:
                continue
            counts["total"] += 1
            counts["errors"] += int(a != b)
            counts["missing"] += int(not b)
            counts["extra"] += int(not a)
        result[field] = dict(counts)
    return result


def recognize(im, models, lang):
    from tesserocr import PSM, RIL, PyTessBaseAPI

    require(re.fullmatch(r"[\w+-]+", lang), "Язык задаётся кодом модели")
    models = models.resolve(strict=True)
    models_used = {k: sha(models / (k + ".traineddata")) for k in lang.split("+")}
    lines = []
    with PyTessBaseAPI(path=str(models), lang=lang, psm=PSM.SINGLE_BLOCK) as api:
        api.SetImage(im)
        api.Recognize()
        it = api.GetIterator()
        while it and it.BoundingBox(RIL.TEXTLINE):
            x, y, u, v = it.BoundingBox(RIL.TEXTLINE)
            s = it.GetUTF8Text(RIL.TEXTLINE).strip()
            if s:
                lines.append(
                    {
                        "box": [
                            x / im.width,
                            y / im.height,
                            (u - x) / im.width,
                            (v - y) / im.height,
                        ],
                        "literal": s,
                    }
                )
            if not it.Next(RIL.TEXTLINE):
                break
    require(lines, "Нет прочитанных строк")
    return {"engine": "Tesseract", "models": models_used, "lines": lines}


def handwritten(im, model):
    model = model.resolve(strict=True)
    require(
        model.is_file() and model.suffix in {".mlmodel", ".safetensors"},
        "Укажите локальную модель Kraken",
    )
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        im.save(path / "page.png")
        subprocess.run(
            [
                "kraken",
                "-i",
                "page.png",
                "out.txt",
                "segment",
                "-bl",
                "ocr",
                "-m",
                str(model),
            ],
            cwd=path,
            timeout=600,
            check=True,
        )
        lines = [
            {"literal": s}
            for s in (path / "out.txt").read_text(encoding="utf8").splitlines()
            if s.strip()
        ]
    require(lines, "Нет прочитанных строк")
    return {"engine": "Kraken", "model": sha(model), "lines": lines}


def xml_lines(path, size):
    from defusedxml import ElementTree

    require(path.stat().st_size <= 20_000_000, "Слишком большой XML")
    root = ElementTree.parse(path, forbid_dtd=True).getroot()
    for el in root.iter():
        el.tag = el.tag.split("}")[-1]
    pages = list(root.iter("Page"))
    require(len(pages) == 1, "Нужна одна страница PAGE или ALTO")
    page = pages[0]
    alto = "WIDTH" in page.attrib
    w, h = [
        int(page.attrib[k])
        for k in (("WIDTH", "HEIGHT") if alto else ("imageWidth", "imageHeight"))
    ]
    require((w, h) == size, "Размер не совпадает с оригиналом")
    lines = []
    for line in page.iter("TextLine"):
        if alto:
            x, y, a, b = [
                float(line.attrib[k]) for k in ("HPOS", "VPOS", "WIDTH", "HEIGHT")
            ]
            s = " ".join(word.attrib["CONTENT"] for word in line.iter("String"))
            choices = []
        else:
            coords = line.find("Coords")
            require(coords is not None, "Нет координат строки")
            xs, ys = zip(
                *(map(float, p.split(",")) for p in coords.attrib["points"].split())
            )
            x, y = min(xs), min(ys)
            a, b = max(xs) - x, max(ys) - y
            choices = [el.text for el in line.findall("TextEquiv/Unicode") if el.text]
            s = choices.pop(0) if choices else ""
        box = [x / w, y / h, a / w, b / h]
        region(size, box)
        if s.strip():
            lines.append({"box": box, "literal": s, "alternatives": choices})
    require(lines, "Нет строк с текстом")
    return {"engine": "ALTO" if alto else "PAGE", "lines": lines, "xml": sha(path)}


def add_pass(row, item):
    require(item.get("lines"), "Нет строк")
    for line in item["lines"]:
        require(line["literal"].strip(), "Пустая строка")
        if "box" in line:
            region(row["size"], line["box"])
    item["stage"] = "reread" if row["passes"] else "blind"
    literal = "\n".join(x["literal"] for x in item["lines"])
    peers = [v for v in row["passes"] if v.get("crop") == item.get("crop")]
    if peers:
        first = peers[0]
        item["differences"] = delta(
            "\n".join(x["literal"] for x in first["lines"]), literal
        )
    item["suggestions"] = suggest(literal)
    row["passes"].append(item)
    # Повторное чтение не должно оставлять прежний статус полной проверки.
    if row["status"] != "pending":
        row["status"] = "partial"


def validate_line(line, size):
    region(size, line["box"])
    require(line["literal"].strip(), "Пропущено буквальное чтение")
    ambiguous = bool(
        any(
            MARK.search(v)
            for v in [
                line["literal"],
                line.get("modern", ""),
                *line.get("facts", {}).values(),
                *(m[k] for m in line.get("mentions", []) for k in ("name", "role")),
            ]
        )
        or line.get("alternatives")
        or line.get("uncertain")
        or any(m.get("reviewed") is False for m in line.get("mentions", []))
    )
    if ambiguous or not line.get("reviewed") is True:
        require(
            not line.get("event")
            and not any(m.get("person") for m in line.get("mentions", [])),
            "Сначала разрешите спорное чтение или оставьте упоминание без привязки",
        )
    return ambiguous


def event(line, refs):
    # Пользователь сопоставляет людей и задаёт дату/место отдельно. Не выводим
    # родство из соседства в строке, не создаём карточки и связи автоматически.
    validate_line(line, (32000, 32000))
    row = line["event"]
    require(
        line["reviewed"] is True and not MARK.search(row["text"]),
        "Нужна проверенная строка",
    )
    people = [m for m in line["mentions"] if m.get("person")]
    require(
        row["person"] in [m["person"] for m in people],
        "Основное лицо отсутствует в строке",
    )
    roles = [
        {"role": m["role"], "person": m["person"]}
        for m in people
        if m["person"] != row["person"]
    ]
    return {
        **{k: row[k] for k in ("id", "person", "date", "text", "place")},
        **{k: row[k] for k in ("calendar", "dual", "presence") if k in row},
        "roles": roles,
        "refs": refs,
        "category": "record",
    }
