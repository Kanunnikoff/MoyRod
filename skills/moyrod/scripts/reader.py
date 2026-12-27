"""Построчное сопоставление. Области задаются на листе после учёта EXIF."""

import io

from evidence import require
from PIL import Image, ImageOps
from plates import region
from reading import MARK, validate_line

LABELS = {
    "modern": "Современная запись",
    "comment": "Комментарий",
    "hand": "Рука",
    "transliteration": "Транслитерация",
    "translation": "Перевод",
}


def reader(book, item, path, visual, text, encode):
    lines = item["lines"]
    require(isinstance(lines, list) and lines, "Нужны строки для сопоставления")
    spots = []
    blocks = []
    with Image.open(path) as src:
        original = ImageOps.exif_transpose(src).convert("RGBA")
        sheet = Image.new("RGB", original.size, "white")
        sheet.paste(original, mask=original.getchannel("A"))
        for n, line in enumerate(lines, 1):
            uncertain = (
                validate_line(line, sheet.size) or line.get("reviewed") is not True
            )
            rect = region(sheet.size, line["box"])
            crop = sheet.crop(rect)
            crop.thumbnail((1800, 780))
            buf = io.BytesIO()
            crop.save(buf, "PNG")
            x, y, w, h = [100 * v for v in line["box"]]
            spots.append(
                f'<button class="spot screen" aria-label="Строка {n}" style="left:{x}%;top:{y}%;width:{w}%;height:{h}%"><span>{n}</span></button>'
            )
            fragments = []
            for k, label in LABELS.items():
                if k in line:
                    fragments.append(f"{label} · {text(line[k])}")
            if line.get("alternatives"):
                fragments.append(
                    "Варианты · " + " / ".join(text(v) for v in line["alternatives"])
                )
            for k, v in line.get("facts", {}).items():
                fragments.append(
                    text(k) + " · " + text(v) + (" (?)" if uncertain else "")
                )
            for m in line.get("mentions", []):
                label = text(m["role"]) + " · " + text(m["name"])
                if "person" in m:
                    require(
                        m["person"] in item.get("people", []),
                        "Участник строки не указан в материале",
                    )
                    link = book.person(m["person"])
                    if m["name"] == book.people[m["person"]]["name"]:
                        label = text(m["role"]) + " · " + link
                    else:
                        label += " → " + link
                fragments.append(label + (" (?)" if uncertain else ""))
            literal = MARK.sub(
                lambda m: "<mark>" + m.group() + "</mark>", text(line["literal"])
            )
            state = " (?)" if uncertain else ""
            blocks.append(
                f'<div class="reading"><button class="jump screen" type="button">Строка {n}{state}</button>'
                f'<strong class="paper">Строка {n}{state}</strong><img class="paper" src="{encode(buf.getvalue(), "image/png")}" alt="Фрагмент {n}">'
                f'<p dir="auto">{literal}</p><small dir="auto">{"<br>".join(fragments)}</small></div>'
            )
    tools = '<div class="controls screen"><button class="open-sheet" type="button">Весь лист</button><label>Масштаб <input type="range" min="1" max="5" step=".25" value="1"></label><select aria-label="Вид листа"><option>Оригинал</option><option>Контраст</option><option>Серый</option><option>Негатив</option></select></div>'
    return f'<div class="reader"><div class="viewer">{tools}<div class="pan" tabindex="0"><div class="plate">{visual}{"".join(spots)}</div></div></div><div class="rows">{"".join(blocks)}</div></div>'
