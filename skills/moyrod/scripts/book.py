"""Автономная семейная книга. Запускать с путём к папке проекта."""

import argparse
import base64
import csv
import io
import json
import os
import re
import tempfile
from collections import defaultdict
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile

import chronicle
import dashboard
import estate_chapter
import generations
import journeys
import memorial
import office
import parish_chapter
import parish_data
import profiles
import remembrance
import roads
from chapters import Chapters
from evidence import CATEGORIES, DECISIONS, STATES, Evidence
from fates import Fates
from PIL import Image, ImageOps
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter
from reader import reader
from research import Research
from workspace import (
    DRAFT,
    EDITABLE,
    HANDOFF,
    HOME,
    OUTPUTS,
    editable_state,
    latest,
    locked,
    preserve,
    publish,
    resume,
    safe,
    verify_base,
)

DATA_ERRORS = (
    ImportError,
    ValueError,
    OSError,
    KeyError,
    TypeError,
    BadZipFile,
    csv.Error,
)
ASSETS = Path(__file__).resolve().parents[1] / "assets"
TYPES = {
    "parent": ("Родитель", "Ребёнок"),
    "sibling": ("Брат или сестра",) * 2,
    "partner": ("Супруги",) * 2,
    "guardian": ("Опекун", "Подопечный"),
    "adoption": ("Приёмный родитель", "Приёмный ребёнок"),
}
FILES = {
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".wav": "audio/wav",
    ".webm": "video/webm",
    ".pdf": "application/pdf",
}
PICTURES = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}

# Вторая линия защиты. Никакой шаблон не заменяет просмотр человеком.
PRIVATE = re.compile(
    r"[\w.+-]+@[\w.-]+\.\w+|(?:\+?\d[\s()\-]*){10,15}(?!\d)|"
    r"(?:телефон|тел\.|e-?mail|паспорт|проживает по адресу)\s*[:№]|"
    r"(?:ул(?:ица)?[.]? +[^,\n]{2,50},? +(?:д[.]?|дом) +\d)|https?://|(?:t\.me|vk\.com)/",
    re.IGNORECASE,
)


def check(value, message):
    if not value:
        raise ValueError(message)


def text(value):
    check(isinstance(value, str) and value.strip(), "Ожидался непустой текст")
    check(
        not PRIVATE.search(value),
        "В тексте возможны контакты или ссылка. Проверьте обезличивание",
    )
    return escape(value)


def tag(dest, label):
    return f'<a href="#{dest}">{label}</a>'


def encode(raw, mime):
    return "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii")


def image(path, size=2800):
    with Image.open(path) as im:
        check(
            not getattr(im, "is_animated", False) and getattr(im, "n_frames", 1) == 1,
            "Разделите многостраничное изображение на отдельные листы",
        )
        im = ImageOps.exif_transpose(im)
        im.thumbnail((size, size))
        # Сохраняем видимые пиксели без геометок и прочих исходных метаданных.
        clean = Image.new("RGB", im.size, "white")
        rgba = im.convert("RGBA")
        clean.paste(rgba, mask=rgba.getchannel("A"))
        buf = io.BytesIO()
        clean.save(buf, "JPEG", quality=93, optimize=True)
        return encode(buf.getvalue(), "image/jpeg")


def index(rows):
    result = {}
    for row in rows:
        key = row["id"]
        check(
            re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}", key) and key not in result,
            "Повтор или неверный идентификатор " + key,
        )
        result[key] = row
    return result


def field(person, key, fallback=""):
    value = person.get(key)
    if not value:
        return fallback
    return text(value) + (" (?)" if key in person.get("uncertain", []) else "")


def identity(person):
    married = field(person, "married")
    return (
        f"<strong>{field(person, 'name')}</strong>"
        + (f"<span>В браке — {married}</span>" if married else "")
        + f"<span>{field(person, 'born', '…')} — {field(person, 'died', '…')}</span>"
    )


class Book:
    def __init__(self, directory, data, registry=(), *, abridged=False, journal=None):
        self.abridged = abridged
        self.parish = None
        self.parish_mentions = defaultdict(list)
        self.journal = journal
        self.economy = None
        self.assets_by_person = defaultdict(list)
        self.population = None
        self.mentions = defaultdict(list)
        self.registry = registry
        self.base, self.d = directory, data
        self.people, self.sources = index(data["people"]), index(data["sources"])
        self.root = data["root"]
        self.attachments = {}
        self.parents, self.siblings, self.kin = (
            defaultdict(list),
            defaultdict(list),
            defaultdict(list),
        )
        self.chapters = []
        self.validate()
        self.audit = Evidence(data, self.people, self.sources)
        self.study = Research(self, text)
        profiles.verify(self)
        self.fates = Fates(self)
        self.press = chronicle.validate(self, text)
        self.memories = remembrance.links(self)
        for pid, notes in self.study.notes.items():
            self.audit.warnings.extend(f"{pid} · {n}" for n in notes)
        for message in self.audit.warnings:
            text(message)

    def refs(self, item):
        keys = item["refs"]
        check(
            isinstance(keys, list) and keys and all(k in self.sources for k in keys),
            "Нет подтверждающего источника или неизвестный шифр",
        )
        return " ".join(tag("src-" + k, f"[{k}]") for k in keys)

    def validate(self):
        members = set()
        for k, p in self.people.items():
            self.refs(p)
            check(
                not set(p).difference(
                    {
                        "id",
                        "name",
                        "born",
                        "died",
                        "status",
                        "refs",
                        "facts",
                        "uncertain",
                        "question",
                        "married",
                        "category",
                        "verify",
                        "evidence",
                        "profile",
                    }
                ),
                "Неизвестное поле человека",
            )
            check(p["status"] in {"family", "candidate"}, "Для человека нужен статус")
            if p["status"] == "family":
                members.add(k)
            else:
                text(p["question"])
            text(p["name"])
            check(
                all(
                    f in {"name", "born", "died", "married"} and p.get(f)
                    for f in p.get("uncertain", [])
                ),
                "Проверьте поля uncertain",
            )
        check(self.root in members, "Нужен корень семьи")
        seen = set()
        for link in self.d["links"]:
            a, b, kind = link["a"], link["b"], link["kind"]
            check(a != b and {a, b} <= members and kind in TYPES, "Недопустимая связь")
            check(
                link.get("verified") is True, "Непроверенную связь перенесите в версии"
            )
            key = (
                (kind, *sorted([a, b]))
                if kind in {"sibling", "partner"}
                else (kind, a, b)
            )
            check(key not in seen, "Связь повторена")
            seen.add(key)
            refs = self.refs(link)
            if link.get("method"):
                method = (
                    "Прямая запись" if link["method"] == "direct" else "Косвенный вывод"
                )
                refs += f"<br><small>{method} · {text(link['reason'])}</small>"
            self.kin[b].append((a, TYPES[kind][0], refs))
            self.kin[a].append((b, TYPES[kind][1], refs))
            if kind == "parent":
                self.parents[b].append(a)
                check(len(self.parents[b]) <= 2, "Уточните виды родительства")
            if kind == "sibling":
                self.siblings[a].append(b)
                self.siblings[b].append(a)
        # Общий предок в двух ветвях допустим. Цикл в цепочке предков недопустим.
        ancestors = {}

        def above(k, trail):
            check(k not in trail, "Цикл в родословной")
            if k not in ancestors:
                ancestors[k] = set(self.parents[k])
                for parent in self.parents[k]:
                    ancestors[k].update(above(parent, trail | {k}))
            return ancestors[k]

        for k in members:
            above(k, set())
        for k in members:
            check(
                not ancestors[k].intersection(self.siblings[k]),
                "Предок записан братом или сестрой",
            )
        self.order = [self.root]
        for k in self.order:
            for other, _, _ in self.kin[k]:
                if other not in self.order:
                    self.order.append(other)
        check(
            set(self.order) == members,
            "Нет подтверждённого пути до корня. Проверьте статус кандидата",
        )
        for record in self.d["entries"] + self.d["media"] + self.d["log"]:
            self.refs(record)
            check(
                set(record.get("people", [])) <= self.people.keys(),
                "Неизвестный человек в записи",
            )

    def person(self, k):
        p = self.people[k]
        return tag(
            "person-" + k,
            field(p, "name") + (" (?)" if p["status"] == "candidate" else ""),
        )

    def tree(self, key, offset):
        nodes, lines = [], []

        def card(pid, x, y, style):
            label = identity(self.people[pid])
            nodes.append(
                f'<a class="card {style}" data-pid="{pid}" href="#person-{pid}" style="left:{x - 133}px;top:{y - 62}px">{label}</a>'
            )

        def draw(x, y, end, top, dotted=False, *, parent=None, child=None):
            if dotted:
                start = x + (133 if end > x else -133)
                stop = end + (133 if end < x else -133)
                path = f"M{start},{y} H{stop}"
            else:
                path = f"M{x},{y - 62} V{(top + y) // 2} H{end} V{top + 62}"
            edge = "" if dotted else f' data-parent="{parent}" data-child="{child}"'
            lines.append(
                f'<path{edge} class="{"dash" if dotted else "direct"}" d="{path}"/>'
            )

        card(key, 600, 670, "root")
        for i, parent in enumerate(self.parents[key]):
            x = (306, 894)[i]
            draw(600, 670, x, 426, parent=parent, child=key)
            card(parent, x, 426, "")
            for j, ancestor in enumerate(self.parents[parent]):
                gx = x + (-147, 147)[j]
                draw(x, 426, gx, 183, parent=ancestor, child=parent)
                card(ancestor, gx, 183, "")
        for i, sibling in enumerate(self.siblings[key][offset : offset + 2]):
            x = (198, 1002)[i]
            draw(600, 670, x, 670, True)
            card(sibling, x, 670, "")
        code = f"branch-{key}-{offset}"
        title = (
            text(self.d["title"])
            if key == self.root and not offset
            else "Ветвь · " + field(self.people[key], "name")
        )
        further = offset + 2 < len(self.siblings[key])
        more = (
            tag(f"branch-{key}-{offset + 2}", "Ещё братья и сёстры →")
            if further
            else ""
        )
        return (
            f'<section id="{code}" class="tree"><header><h1>{title}</h1>{tag("contents", "Содержание ↗")}</header>'
            f'<svg viewBox="0 0 1200 840" aria-hidden="true">{"".join(lines)}</svg>{"".join(nodes)}'
            f"<footer><span>━━ Прямая линия　 ┄┄ Братья и сёстры　 (?) Версия</span>{more}"
            f"<span>Карточка открывает биографию ↗</span></footer></section>"
        )

    def chapter(self, key, title, blocks):
        if blocks:
            self.chapters.append((key, title, "".join(blocks)))

    def portrait(self, k):
        p = self.people[k]
        bio = [
            f'<article id="person-{k}" class="bio"><small>{k}　 {self.refs(p)}</small>',
            f"<h3>{identity(p)}</h3>",
        ]
        if not self.abridged:
            bio.append(profiles.gallery(self, k))
        if p.get("category"):
            bio.append(self.badge(p) + self.verification(p))
        for key, item in p.get("evidence", {}).items():
            label = {
                "born": "Рождение",
                "name": "Имя",
                "died": "Смерть",
                "married": "Фамилии в браке",
            }[key]
            bio.append(
                f"<p>{label} · {self.badge(item)} {self.refs(item)}</p>{self.verification(item)}"
            )
        for key, label in dict.fromkeys(self.assets_by_person.get(k, [])):
            bio.append(tag("asset-" + key, text(label) + " ↗") + "　")
        for key in dict.fromkeys(self.mentions.get(k, [])):
            bio.append(tag("vrow-" + key, "Запись " + key + " ↗") + "　")
        if self.parish and not self.abridged:
            for key in self.parish_mentions.get(k, []):
                bio.append(tag("par-" + key, "Выписка " + key + " ↗") + "　")
        for i, key in enumerate(self.memories.get(k, []), 1):
            bio.append(tag("memory-" + key, f"Память {i} ↗") + "　")
        for i, key in enumerate(self.press.get(k, []), 1):
            bio.append(tag("press-" + key, f"Публикация {i} ↗") + "　")
        if k in self.fates.people:
            bio.append(tag("dossier-" + k, "Судьбы поколений ↗") + "　")
        if not self.abridged and k in self.study.life:
            bio.append(tag("life-" + k, "Хронология ↗"))
        if p["status"] == "candidate":
            bio.append(
                f'<p class="maybe">Родство не установлено (?)　{text(p["question"])}</p>'
            )
        else:
            if k in self.branches:
                bio.append(tag("branch-" + k + "-0", "Открыть ветвь ↗"))
            for other, role, refs in self.kin[k]:
                bio.append(f"<p>{role} · {self.person(other)}　{refs}</p>")
        for fact in p.get("facts", []):
            bio.append(self.fact(fact))
        bio.append(profiles.details(self, k))
        for group in ("entries", "media"):
            for i, item in enumerate(self.d[group]):
                if k in item.get("people", []):
                    bio.append(
                        "<p>↗ " + tag(group + str(i), text(item["title"])) + "</p>"
                    )
        return "".join(bio) + "</article>"

    def badge(self, item):
        category = item.get("category")
        if not category:
            return ""

        return f'<span class="badge {category}">{CATEGORIES[category]}</span> '

    @staticmethod
    def verification(item):
        return (
            f"<small>Проверка · {text(item['verify'])}</small>"
            if item.get("verify")
            else ""
        )

    def fact(self, item):
        mark = (
            " (?)"
            if item.get("uncertain") or item.get("category") in {"lead", "conflict"}
            else ""
        )
        return f"<p>{self.badge(item)}{text(item['text'])}{mark}　{self.refs(item)}</p>{self.verification(item)}"

    def related(self, item):
        return " · ".join(self.person(k) for k in item.get("people", []))

    def media(self, i, record):
        check(
            record.get("cleared") is True,
            "Сначала проверьте права, контакты и метаданные материалов",
        )
        folder = self.base / "media"
        path = (folder / record["file"]).resolve(strict=True)
        check(
            not Path(record["file"]).is_absolute()
            and not folder.is_symlink()
            and folder.resolve() in path.parents
            and path.is_file(),
            "Материалы должны находиться внутри media",
        )
        ext = path.suffix.lower()
        title = text(record["title"])
        if ext in PICTURES:
            # Один экземпляр снимка. Сохранение доступно через обычное меню изображения.
            visual = f'<img alt="{title}" src="{image(path)}"/>'
        else:
            check(ext in FILES, "Неподдерживаемый тип вложения")
            name, raw, mime = f"material-{i + 1}{ext}", path.read_bytes(), FILES[ext]
            self.attachments[name] = raw
            kind = mime.split("/")[0]
            encoded = encode(raw, mime)
            visual = (
                f"<p>Вложение · {name}</p>"
                if kind == "application"
                else (
                    f'<{kind} controls preload="none" src="{encoded}"></{kind}><p>Вложение · {name}</p>'
                )
            )
            if kind == "application":
                visual += f'<a class="screen" download="{name}" href="{encoded}">Сохранить документ</a>'
        transcript = text(record["transcript"])
        if "lines" in record:
            check(ext in PICTURES, "Разметка возможна только на одиночном изображении")
            panel = reader(self, record, path, visual, text, encode)
            return (
                f'<article class="long" id="media{i}"><h3>{title}</h3>{self.related(record)}　{self.refs(record)}'
                f"{panel}<p>{transcript}</p></article>"
            )
        return (
            f'<article id="media{i}"><h3>{title}</h3>{self.related(record)}　{self.refs(record)}'
            f'<div class="media"><div>{visual}</div><div><small>Расшифровка</small><p>{transcript}</p></div></div></article>'
        )

    def source(self, key, src):
        link = ""
        if src.get("url"):
            url = src["url"]
            parts = urlsplit(url)
            check(
                not any(c.isspace() for c in url)
                and "@" not in url
                and parts.scheme in {"http", "https"}
                and parts.hostname
                and not parts.username
                and not re.search(
                    r"(token|signature|password|session|auth|access_key|status|code)=",
                    url,
                    re.IGNORECASE,
                ),
                "Только открытые адреса источников",
            )
            link = f'<p><a rel="noreferrer" href="{escape(url)}">{escape(url)}</a></p>'
        group = " · Происхождение " + text(src["origin"]) if src.get("origin") else ""
        return (
            f'<article id="src-{key}"><small>{key}{group}</small><h3>{text(src["title"])}</h3>'
            f"<p>{text(src['locator'])}</p>{link}</article>"
        )

    def decisions(self):
        blocks = []
        for h in self.d.get("hypotheses", []):
            prev = h.get("supersedes")
            back = (
                tag("decision-" + prev, "Пересмотр " + prev)
                if prev
                else "Первая запись"
            )
            active = self.audit.latest[h["topic"]]["id"] == h["id"]
            label = DECISIONS[h["status"]] + (
                " · текущее решение" if active else " · пересмотрено"
            )
            blocks.append(
                f'<article id="decision-{h["id"]}"><small>{h["id"]} · {text(h["date"])} · {back}</small>'
                f"<h3>{label}</h3>{self.related(h)}<p>{text(h['text'])}{' (?)' if h['status'] == 'open' else ''} {self.refs(h)}</p>"
                f"<p>Основание · {text(h['reason'])}</p><p>Далее · {text(h['next'])}</p></article>"
            )
        return blocks

    def coverage(self):
        blocks = []
        for key, series in self.audit.series.items():
            roles = " · ".join(
                f"{text(role)} — {count}" for role, count in series.roles.items()
            )
            blocks.append(
                f"<article><small>{self.refs({'refs': [key]})}</small><h3>{text(self.sources[key]['title'])}</h3>"
                f"<p>{escape(series.summary())}</p><p>{roles}</p></article>"
            )
            for n, f in sorted(series.frames.items()):
                scope = "".join(
                    " · " + text(f[k]) for k in ("leaf", "section") if f.get(k)
                )
                read = ", ".join(text(r) for r in f.get("roles", []))
                blocks.append(
                    f'<article class="scan"><small>Кадр {n} · {STATES[f["status"]]}{scope}</small>'
                    f"<p>{text(f['result'])}</p><small>{read}</small></article>"
                )
        return blocks

    def background(self):
        # Для каждого проекта ИИ рисует чистый фон. Карточки и линии остаются
        # отдельными элементами и не меняются при замене иллюстрации.
        art = self.base / "art"
        path = art / "tree.png"
        check(
            not art.is_symlink() and not path.is_symlink(),
            "Иллюстрация должна быть локальной",
        )
        if path.is_file():
            check(
                self.d.get("art_origin") == "generated",
                "Подтвердите происхождение рисунка",
            )
            return image(path, 2400)
        return image(ASSETS / "oak.png", 2200)

    def html(self):
        # Не повторяем ветвь из двух братьев на двух зеркальных листах.
        self.chapters.clear()
        self.profile_rows = profiles.collect(self) if not self.abridged else None
        self.branches = [self.root]
        shown = {frozenset([p, self.root]) for p in self.siblings[self.root]}
        for k in self.order[1:]:
            if (
                self.parents[k]
                and (
                    k not in self.parents[self.root]
                    or any(self.parents[p] for p in self.parents[k])
                )
            ) or any(frozenset([p, k]) not in shown for p in self.siblings[k]):
                self.branches.append(k)
                shown.update(frozenset([p, k]) for p in self.siblings[k])
        trees = [
            self.tree(k, offset)
            for k in self.branches
            for offset in range(0, max(1, len(self.siblings[k])), 2)
        ]
        self.chapter("family", "Семья", [self.portrait(k) for k in self.order])
        profiles.overview(self)
        themes = defaultdict(list)
        for i, item in enumerate(self.d["entries"]):
            themes[text(item["section"])].append(
                f'<article id="entries{i}"><h3>{text(item["title"])}</h3>{self.related(item)}{self.fact(item)}</article>'
            )
        for i, (title, blocks) in enumerate(themes.items()):
            self.chapter("section" + str(i), title, blocks)
        self.chapter(
            "gallery",
            "Семейный архив",
            [self.media(i, r) for i, r in enumerate(self.d["media"])],
        )
        self.chapter(
            "versions",
            "Проверяемые версии",
            [self.portrait(k) for k in self.people if k not in self.order],
        )
        # Скрытые для читателей сведения не являются пробелами исследования.
        if self.study.names and not self.abridged:
            Chapters(self).add()
        memorial.add(self)
        chronicle.add(self, text, image)
        remembrance.add(self, text, image, encode)
        generations.add(self)
        estate_chapter.add(self)
        roads.add(self, image)
        parish_chapter.add(self)
        self.chapter("decisions", "История гипотез", self.decisions())
        self.chapter("coverage", "Проверка кадров", self.coverage())
        self.chapter(
            "journal",
            "Ход поиска",
            [
                f"<article><small>{text(r['date'])}</small><h3>{text(r['title'])}</h3>"
                f"{self.fact(r)}<p>Далее · {text(r['next'])}</p></article>"
                for r in self.d["log"]
            ],
        )
        self.chapter(
            "sources", "Источники", [self.source(k, r) for k, r in self.sources.items()]
        )
        contents = "".join(
            tag(key, f"{i:02}　{title}")
            for i, (key, title, _) in enumerate(self.chapters, 1)
        )
        branch_menu = "".join(
            tag("branch-" + k + "-0", field(self.people[k], "name"))
            for k in self.branches
        )
        sections = "".join(
            f'<section class="chapter" id="{key}"><h2>{title}</h2>{blocks}</section>'
            for key, title, blocks in self.chapters
        )
        return (
            (ASSETS / "layout.htm")
            .read_text(encoding="utf8")
            .replace("@@READER_JS@@", (ASSETS / "reader.js").read_text(encoding="utf8"))
            .replace(
                "@@READER_CSS@@", (ASSETS / "reader.css").read_text(encoding="utf8")
            )
            .replace(
                "@@PROFILES_CSS@@", (ASSETS / "profiles.css").read_text(encoding="utf8")
            )
            .replace(
                "@@PROFILES_JS@@", (ASSETS / "profiles.js").read_text(encoding="utf8")
            )
            .replace("@@ATLAS_JS@@", (ASSETS / "atlas.js").read_text(encoding="utf8"))
            .replace("@@ATLAS_CSS@@", (ASSETS / "atlas.css").read_text(encoding="utf8"))
            .replace(
                "@@MEMORIAL_JS@@", (ASSETS / "memorial.js").read_text(encoding="utf8")
            )
            .replace(
                "@@MEMORIAL_CSS@@", (ASSETS / "memorial.css").read_text(encoding="utf8")
            )
            .replace(
                "@@PRESS_JS@@", (ASSETS / "chronicle.js").read_text(encoding="utf8")
            )
            .replace(
                "@@PRESS_CSS@@", (ASSETS / "chronicle.css").read_text(encoding="utf8")
            )
            .replace("@@MEMORY_JS@@", (ASSETS / "memory.js").read_text(encoding="utf8"))
            .replace(
                "@@MEMORY_CSS@@", (ASSETS / "memory.css").read_text(encoding="utf8")
            )
            .replace(
                "@@VILLAGE_JS@@", (ASSETS / "village.js").read_text(encoding="utf8")
            )
            .replace(
                "@@VILLAGE_CSS@@", (ASSETS / "village.css").read_text(encoding="utf8")
            )
            .replace(
                "@@ECONOMY_CSS@@", (ASSETS / "economy.css").read_text(encoding="utf8")
            )
            .replace(
                "@@ECONOMY_JS@@", (ASSETS / "economy.js").read_text(encoding="utf8")
            )
            .replace("@@ROADS_CSS@@", (ASSETS / "roads.css").read_text(encoding="utf8"))
            .replace("@@ROADS_JS@@", (ASSETS / "roads.js").read_text(encoding="utf8"))
            .replace(
                "@@PARISH_CSS@@", (ASSETS / "parish.css").read_text(encoding="utf8")
            )
            .replace("@@PARISH_JS@@", (ASSETS / "parish.js").read_text(encoding="utf8"))
            .replace("@@OAK@@", self.background())
            .replace("@@TITLE@@", text(self.d["title"]))
            .replace(
                "@@BODY@@",
                trees[0]
                + f'<section id="contents" class="chapter"><h2>Содержание</h2><nav>{contents}</nav>'
                f"<h3>Ветви семьи</h3><nav>{branch_menu}</nav></section>"
                + "".join(trees[1:])
                + sections,
            )
        )


def read_project(folder, use_draft=False):
    draft = safe(folder, DRAFT)
    if use_draft:
        verify_base(folder, draft)
    source = draft if use_draft else folder
    data = json.loads(safe(source, "family.json").read_text(encoding="utf8"))
    if use_draft:
        preserve(
            json.loads(safe(folder, "family.json").read_text(encoding="utf8")), data
        )
    previous = latest(folder)
    if previous:
        preserve(previous, data)
    registry = safe(source, "requests.csv")
    rows = []
    if registry.is_file():
        with registry.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
    journal = safe(source, "migration.json")
    book = Book(
        folder,
        data,
        rows,
        journal=json.loads(journal.read_text(encoding="utf8"))
        if journal.exists()
        else None,
    )
    population = safe(source, "population.json")
    if population.exists():
        generations.prepare(book, population, text)
    economy = safe(source, "economy.json")
    if economy.exists():
        estate_chapter.prepare(book, economy, text)
    if journal.exists():
        journeys.validate(book.journal, book, text)
    parish = safe(source, parish_data.FILE)
    if parish.exists():
        book.parish = json.loads(parish.read_text(encoding="utf8"))
        parish_data.validate(book.parish, book, text)
        for entry in parish_data.visible(book.parish)["entries"]:
            for person in dict.fromkeys(
                m["person"] for m in entry["members"] if "person" in m
            ):
                book.parish_mentions[person].append(entry["id"])
        for issue in parish_data.chronology_issues(book.parish, book):
            book.audit.warnings.append(issue["entry"] + " · " + issue["issue"])
    notes = resume(source, data, book.audit.warnings)
    if book.study.tasks:
        notes += "\n## Очередь проверок\n" + "".join(
            f"- {r['priority']} · {r['person']} · {r['text']} · {r['step']}\n"
            for r in book.study.tasks
        )
    if book.fates.people:
        notes += "\n## Судьбы поколений\n"
        for pid, steps in book.fates.recommendations.items():
            notes += "".join(f"- {pid} · {step}\n" for step in steps)
            for row in book.fates.theories[pid]:
                if row["state"] == "paused":
                    notes += f"- {pid} · Отложено · {row['title']}\n"
    notes += office.load(source, book)
    return book, notes


def continuation(folder):
    """Даже при оборванной записи черновика можно увидеть последнее рабочее состояние."""
    if not safe(folder, DRAFT).exists():
        return read_project(folder)[1]
    try:
        notes = read_project(folder, True)[1]
    except DATA_ERRORS as exc:
        return (
            f"Проверка черновика не пройдена ({exc}). Сохраните и исправьте его. "
            "Ниже только основная версия.\n" + read_project(folder)[1]
        )
    return "Незавершённый черновик. Изменения ещё не применены.\n" + notes


def build(folder, browser_path=None, apply=False):
    folder = folder.expanduser().resolve()
    with locked(folder):
        import studio

        studio.check_home(safe(folder, HOME))
        draft = safe(folder, DRAFT)
        check(
            apply or not draft.exists(),
            "Есть черновик. Сначала проверьте его, затем используйте --apply",
        )
        state = editable_state(draft if apply else folder)
        book, notes = read_project(folder, apply)
        for warning in book.audit.warnings:
            print("Сверить ·", warning)
        render(
            folder,
            book,
            notes,
            browser_path,
            draft if apply else None,
            state,
            include_home=True,
        )


def render(folder, book, notes, browser_path, draft, state, *, include_home=False):
    # Оба издания и личную памятку публикуем вместе после полной проверки.
    with tempfile.TemporaryDirectory(dir=folder) as work:
        temp = Path(work)
        htm, pdf = [temp / file for file in OUTPUTS]
        htm.write_text(book.html(), encoding="utf8")
        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=browser_path)
            page = browser.new_page(
                viewport={"width": 1200, "height": 840}, offline=True
            )
            page.goto(htm.as_uri(), timeout=90000)
            page.emulate_media(media="print")
            bad = page.evaluate(
                "async () => { await document.fonts.ready; return audit(); }"
            )
            check(not bad, "Проверьте вёрстку и ссылки " + str(bad))
            raw = page.pdf(
                prefer_css_page_size=True,
                print_background=True,
                outline=True,
                tagged=True,
            )
            reports = (
                dashboard.build(book, browser, temp) if hasattr(book, "office") else {}
            )
            browser.close()
        reader = PdfReader(io.BytesIO(raw))
        check(reader.pages[0].get("/Annots"), "Потеряны ссылки на дереве")
        if book.attachments:
            writer = PdfWriter(clone_from=reader)
            for name, raw in book.attachments.items():
                writer.add_attachment(name, raw)
            writer.write(str(pdf))
        else:
            pdf.write_bytes(raw)
        final = PdfReader(io.BytesIO(pdf.read_bytes()))
        check(
            len(final.pages) == len(reader.pages)
            and set(final.attachments) == set(book.attachments),
            "Потеряны листы или вложения",
        )
        handoff = temp / "resume.md"
        handoff.write_text(notes, encoding="utf8")
        changes = {**reports, OUTPUTS[0]: htm, OUTPUTS[1]: pdf, HANDOFF: handoff}
        # Личная сводка входит в ту же операцию замены и отката, что и книга.
        # Издания для родных и публикации вызывают render отдельно, без сводки.
        if include_home and not book.abridged:
            import studio

            home = temp / HOME
            home.write_text(
                studio.page(book, "dashboard.htm" in reports), encoding="utf8"
            )
            changes[HOME] = home
        if draft:
            changes.update(
                {
                    key: safe(draft, key)
                    for key in EDITABLE
                    if safe(draft, key).is_file()
                }
            )
        check(
            editable_state(draft or folder) == state,
            "Данные изменились во время сборки. Повторите проверку.",
        )
        publish(folder, temp, changes, draft)
        print(
            "Готово",
            folder,
            "Страниц",
            len(final.pages),
            "Вложений",
            len(book.attachments),
        )


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--browser", help="Путь к установленному Chromium или Chrome")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="Проверить данные и материалы без выпуска"
    )
    mode.add_argument(
        "--resume",
        action="store_true",
        help="Показать актуальную памятку для продолжения",
    )
    mode.add_argument(
        "--apply", action="store_true", help="Собрать и применить черновик"
    )
    args = cli.parse_args()
    try:
        folder = args.folder.expanduser().resolve()
        if args.resume:
            print(continuation(folder))
        elif args.check:
            staged = safe(folder, DRAFT).exists()
            if staged:
                print("Проверяется незавершённый черновик.")
            book, _ = read_project(folder, staged)
            book.html()
            print("Проверка завершена. Замечаний —", len(book.audit.warnings))
            for warning in book.audit.warnings:
                print(warning)
        else:
            build(args.folder, args.browser, args.apply)
    except DATA_ERRORS as exc:
        cli.error(str(exc))
