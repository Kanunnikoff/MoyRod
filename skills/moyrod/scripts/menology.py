"""Церковные даты и поисковые варианты. Исходное чтение сохраняет исследователь."""

from datetime import date, timedelta

from dating import civil
from evidence import require
from names import LEXICON, fold
from plates import read

GUIDE = read(LEXICON.parent / "menology.json")
NAMES = read(LEXICON) + GUIDE["names"]
FEASTS = {
    "Пасха": 0,
    "Вербное воскресенье": -7,
    "Вознесение": 39,
    "Троица": 49,
    "Духов день": 50,
    "Начало Великого поста": -48,
}
STYLES = ("september", "march", "ultramarch", "january")


def variants(term):
    # Только группы, содержащие исходное чтение. Совпадение уменьшительного
    # имени в двух группах не даёт права объединить группы транзитивно.
    return [row for row in NAMES if fold(term) in set(map(fold, row))]


def lookup(term):
    return {k: v for k, v in GUIDE["terms"].items() if fold(term) in fold(k + " " + v)}


def world(year, month, day, style):
    require(style in STYLES and 1 <= month <= 12, "Уточните начало года")
    # У мартовского и ультрамартовского стилей одинаковая граница,
    # но разная нумерация одного и того же годового круга.
    difference = {
        "september": 5508 + int(month >= 9),
        "march": 5508 - int(month < 3),
        "ultramarch": 5509 - int(month < 3),
        "january": 5508,
    }
    return convert(year - difference[style], month, day, "julian")


def convert(year, month, day, calendar):
    require(calendar in ("julian", "gregorian"), "Укажите календарь оригинала")
    result = civil(year, month, day, calendar)
    return {
        "original": f"{year:04d}-{month:02d}-{day:02d}",
        "style": calendar,
        "gregorian": result.isoformat(),
    }


def latin(year, token, day, calendar):
    key = token.lower().strip().rstrip(".")
    for n, words in enumerate(GUIDE["months"], 1):
        if key in words.split():
            return convert(year, n, day, calendar)
    raise ValueError("Проверьте сокращение месяца")


def easter(year, tradition="julian"):
    require(
        1 <= year <= 9998 and tradition in ("julian", "gregorian"),
        "Проверьте год и пасхалию",
    )
    if tradition == "julian":
        # Юлианская пасхалия. Расчёт ведём до перевода в гражданский календарь.
        moon = (19 * (year % 19) + 15) % 30
        sunday = (2 * (year % 4) + 4 * (year % 7) - moon + 34) % 7
        base = 114 + moon + sunday
    else:
        require(year >= 1583, "Григорианская пасхалия с 1583 года")
        # В григорианском расчёте учитываем вековые поправки луны и солнца.
        golden = year % 19
        century, rest = divmod(year, 100)
        moon = (
            19 * golden
            + century
            - century // 4
            - (century - (century + 8) // 25 + 1) // 3
            + 15
        ) % 30
        sunday = (32 + 2 * (century % 4) + 2 * (rest // 4) - moon - rest % 4) % 7
        correction = (golden + 11 * moon + 22 * sunday) // 451
        base = 114 + moon + sunday - 7 * correction
    month, day = divmod(base, 31)
    return convert(year, month, day + 1, tradition)


def feasts(year, tradition, offset=0):
    require(
        type(offset) is int and -366 <= offset <= 366,
        "Задайте сдвиг в днях в пределах года",
    )
    result = easter(year, tradition)
    base = date.fromisoformat(result["gregorian"])
    return {
        "easter": result,
        "gregorian": {
            k: (base + timedelta(days=n)).isoformat()
            for k, n in FEASTS.items()
            if tradition == "julian" or k != "Начало Великого поста"
        },
        "offset": offset,
        "relative": (base + timedelta(days=offset)).isoformat(),
        "check": "Уточните местную традицию и включался ли исходный день в счёт",
    }


def saints(term, year, rows):
    """Сопоставляем с конкретным месяцесловом, выбранным по эпохе и общине."""
    require(isinstance(rows, list) and term.strip(), "Укажите имя и список памятей")
    names = {fold(term), *(fold(x) for group in variants(term) for x in group)}
    result = []
    for row in rows:
        require(
            isinstance(row, dict)
            and all(
                isinstance(row[k], str) and row[k].strip()
                for k in ("source", "name", "saint", "style")
            ),
            "Уточните святого и издание",
        )
        if fold(row["name"]) not in names:
            continue
        style = row["style"]
        if "offset" in row:
            require(
                "month" not in row and "day" not in row,
                "Выберите один способ датировки",
            )
            day = feasts(year, style, row["offset"])["relative"]
        else:
            day = convert(year, row["month"], row["day"], style)["gregorian"]
        result.append({**row, "gregorian": day})
    return sorted(result, key=lambda row: row["gregorian"])
