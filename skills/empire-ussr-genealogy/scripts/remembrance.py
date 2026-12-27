"""Живая память. Состав издания определяется до чтения файлов и встраивания вложений."""

import math
from collections import defaultdict
from pathlib import Path

from evidence import require, valid_id
from plates import region
from workspace import safe

SECTIONS = {
    "voice": "Голоса родных",
    "story": "Семейные воспоминания",
    "album": "Семейный альбом",
    "group": "Кто изображён на фотографии",
    "letter": "Письма из прошлого",
    "object": "Семейные реликвии",
    "life": "Как жили наши предки",
    "mystery": "Неразгаданные истории",
}
FIELDS = {
    "narrator": "Рассказчик",
    "relation": "Родство",
    "recorded": "Записано",
    "age": "Возраст во время события",
    "occasion": "Обстоятельства",
    "memory": "Происхождение рассказа",
    "date": "Датировка",
    "place": "Место",
    "studio": "Фотограф и ателье",
    "event": "Событие",
    "frontText": "Лицевая сторона",
    "backText": "Оборот",
    "custody": "От кого получено",
    "condition": "Состояние",
    "maker": "Изготовитель",
    "marks": "Клейма и надписи",
    "material": "Материал",
    "use": "Применение",
    "assessment": "Оценка",
    "alternative": "Другие версии",
    "treatment": "Обработка",
}
SOUND = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}


def approved(data):
    seen = set()
    for r in data.get("research", {}).get("memories", []):
        key = r["id"]
        require(
            valid_id(key) and key not in seen and r["kind"] in SECTIONS,
            "Неизвестный вид или повтор материала",
        )
        seen.add(key)
        # Отсутствующее разрешение и отзыв одинаково исключают материал.
        if r.get("cleared") is True and not r.get("revoked", False):
            yield r


def links(book):
    result = defaultdict(list)
    for r in approved(book.d):
        book.refs(r)
        for person in r.get("people", []):
            require(person in book.people, "Неизвестный участник воспоминания")
            result[person].append(r["id"])
    return result


def media_path(book, file):
    path = safe(book.base, Path("media") / file)
    require(path.is_file(), "Нет проверенной копии для книги")
    return path


def portrait(book, r, text, image):
    marks = []
    legend = []
    for i, mark in enumerate(r.get("marks", []), 1):
        region((10000, 10000), mark["box"])
        x, y, w, h = mark["box"]
        pid = mark.get("person")
        require(not pid or pid in r.get("people", []), "Сверьте участника фотографии")
        known = pid and mark.get("confirmed") is True
        name = book.person(pid) if pid else "Не установлен"
        if not known:
            name += " (?)"
        note = text(mark["basis"])
        age = " · " + text(mark["age"]) if mark.get("age") else ""
        ident = f"pin-{r['id']}-{i}"
        hint = (
            (text(book.people[pid]["name"]) if pid else "Не установлен")
            + ("" if known else " (?)")
            + age
            + " · "
            + note
        )
        marks.append(
            f'<a class="pin" style="left:{(x + w / 2) * 100:.3f}%;top:{(y + h / 2) * 100:.3f}%" title="{hint}" href="#{ident}" aria-label="{i} · {hint}">{i}</a>'
        )
        legend.append(f'<li id="{ident}">{name}{age}<br><small>{note}</small></li>')
    if r["kind"] == "group":
        require(marks, "Нет разметки снимка")
    title = text(r["title"])

    def picture(field):
        path = media_path(book, r[field])
        return f'<img alt="{title}" src="{image(path)}">'

    front = f'<div class="memPhoto">{picture("file")}{"".join(marks)}</div>'
    back = f'<div class="memPhoto">{picture("back")}</div>' if r.get("back") else ""
    extra = f"<ol>{''.join(legend)}</ol>" if legend else back
    return f'<div class="memSpread">{front}{extra}</div>' + (back if legend else "")


def voice(book, r, text, encode):
    path = media_path(book, r["file"])
    suffix = path.suffix.lower()
    require(suffix in SOUND and r["segments"], "Нужны запись и проверенная расшифровка")
    mime = SOUND[suffix]
    tag = mime.split("/")[0]
    raw = path.read_bytes()
    name = "voice-" + r["id"] + suffix
    book.attachments[name] = raw
    rows = []
    last = 0
    for s in r["segments"]:
        start, end = s["start"], s["end"]
        require(
            all(type(n) in (float, int) and math.isfinite(n) for n in (start, end))
            and last <= start < end <= r["duration"],
            "Сверьте порядок реплик и длительность",
        )
        last = start
        clock = f"{int(start) // 60:02d}:{int(start) % 60:02d}"
        rows.append(
            f'<button type="button" data-start="{start}" data-end="{end}"><small>{clock} · {text(s["speaker"])}</small> {text(s["text"])}</button>'
        )
    return f'<div class="memVoice"><{tag} controls preload="metadata" src="{encode(raw, mime)}"></{tag}>{"".join(rows)}<small>Вложение · {name}</small></div>'


def add(book, text, image, encode):
    items = list(approved(book.d))
    if not items:
        return
    groups = defaultdict(list)
    for r in items:
        key = r["id"]
        kind = r["kind"]
        details = r.get("details", {})
        require(set(details) <= FIELDS.keys(), "Неизвестное описание материала")
        if kind == "story":
            require(
                {
                    "narrator",
                    "relation",
                    "recorded",
                    "age",
                    "occasion",
                    "memory",
                    "assessment",
                }
                <= details.keys(),
                "Заполните карточку рассказчика",
            )
        html = f'<article class="memItem" id="memory-{key}"><small>{book.related(r)}　{book.refs(r)}</small><h3>{text(r["title"])}</h3>'
        if kind == "voice":
            html += voice(book, r, text, encode)
        elif kind in ("album", "group") or r.get("file"):
            html += portrait(book, r, text, image)
        if r.get("quote"):
            html += f"<blockquote>{text(r['quote'])}</blockquote>"
        html += "".join(
            f"<div><small>{FIELDS[k]} · </small>{text(v)}</div>"
            for k, v in details.items()
        )
        require(r.get("facts"), "Поясните материал со ссылкой")
        for f in r["facts"]:
            book.audit.fact(f)
            require(f.get("category") is not None, "Нужна категория наблюдения")
            html += book.fact(f)
        for event in r.get("transfers", []):
            html += f"<p>{text(event['when'])} · {text(event['text'])} {book.refs(event)}</p>"
        groups[kind].append(html + "</article>")
    nav = "".join(
        f'<a href="#memory-section-{k}">{title}</a>'
        for k, title in SECTIONS.items()
        if k in groups
    )
    blocks = [f'<div class="memNav screen">{nav}</div>']
    for i, (kind, title) in enumerate(SECTIONS.items(), 1):
        if groups[kind]:
            blocks.append(
                f'<h3 class="memHeading" id="memory-section-{kind}">{i:02}　{title}</h3>'
            )
            blocks.extend(groups[kind])
    book.chapter("memory", "Живая память", blocks)
