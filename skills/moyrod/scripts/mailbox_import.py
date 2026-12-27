"""Местный импорт EML и MBOX. Никаких действий с почтовым ящиком."""

import json
import mailbox
import re
import tempfile
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import Path

from attachments import Attachments, digest
from evidence import require
from responses import inspect_text
from workspace import DRAFT, locked, safe, snapshot, verify_base

MAX_BATCH = 256 * 1024 * 1024
MAX_MESSAGE = 48 * 1024 * 1024
MAX_MESSAGES = 5000


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "head"}:
            self.hidden += 1
        if tag in {"p", "br", "div", "tr", "li"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "head"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def messages(path):
    if path.suffix == ".eml":
        yield path.read_bytes()
        return
    box = mailbox.mbox(path, create=False)
    try:
        for key in box.iterkeys():
            yield box.get_bytes(key)
    finally:
        box.close()


def ids(value):
    return [digest(x.encode()) for x in re.findall("<[^<>\\s]+>", str(value))]


def parse(raw, files, role):
    require(len(raw) <= MAX_MESSAGE, "Слишком большое сообщение")
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    require(msg.keys(), "Не найден заголовок письма")
    body = msg.get_body(preferencelist=("plain", "html"))
    text = ""
    if body:
        try:
            text = body.get_content()
        except (LookupError, UnicodeError):
            text = (body.get_payload(decode=True) or b"").decode("utf8", "replace")
        if body.get_content_type() == "text/html":
            parser = Plain()
            parser.feed(text)
            text = "".join(parser.parts)
    parts = []
    for part in msg.walk():
        if part is body or part.is_multipart():
            continue
        if (
            part.get_filename()
            or part.is_attachment()
            or part.get_content_maintype() != "text"
        ):
            name = part.get_filename() or "без имени"
            parts.append(files.save(part.get_payload(decode=True) or b"", name))
    mid = ids(msg.get("Message-ID", ""))
    parents = ids(msg.get("References", "")) + ids(msg.get("In-Reply-To", ""))
    subject = str(msg.get("Subject", ""))
    # Тема и цитирование ненадёжны. Совпадение текста предлагает сверку,
    # совпадение внешнего идентификатора с разным содержимым тоже сохраняем.
    content = digest(
        json.dumps(
            [subject, " ".join(text.split()), [p["id"] for p in parts]],
            ensure_ascii=False,
        ).encode()
    )
    return {
        "id": digest(raw),
        "external": mid[0] if mid else "",
        "references": parents,
        "role": role,
        "subject": subject,
        "date": str(msg.get("Date", "")),
        "text": text,
        "sender": str(msg.get("From", "")),
        "recipient": str(msg.get("To", "")),
        "content": content,
        "files": parts,
        "analysis": inspect_text(text),
    }


def catalogue(folder):
    # Оригиналы и извлечённые тексты остаются в частном каталоге писем.
    base = safe(folder, "letters/imports")
    items = []
    if base.exists():
        for path in sorted(base.iterdir()):
            require(not path.is_symlink(), "Ссылка в каталоге писем")
            if path.is_dir() and re.fullmatch("[0-9a-f]{64}", path.name):
                items.extend(json.loads(safe(path, "messages.json").read_bytes()))
    return items


def archive(folder, source, role):
    ext = source.suffix.lower()
    require(
        ext in {".eml", ".mbox"}
        and source.is_file()
        and not source.is_symlink()
        and source.stat().st_size <= MAX_BATCH,
        "Нужен локальный EML или MBOX до 256 МиБ",
    )
    with locked(folder):
        verify_base(folder, safe(folder, DRAFT))
        raw = source.read_bytes()
        batch = digest(raw)
        base = safe(folder, "letters/imports")
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        dest = safe(base, batch)
        if dest.exists():
            require(
                safe(dest, "original" + ext).read_bytes() == raw
                and safe(dest, "messages.json").is_file(),
                "Проверьте прежний импорт",
            )
            return {"batch": batch, "added": 0, "repeat": True}
        old = catalogue(folder)
        # До первого изменения сохраняем проект. Предыдущие партии неизменяемы
        # и остаются на месте даже при сбое или откате книги.
        snapshot(folder, "before-mail")
        with tempfile.TemporaryDirectory(dir=base) as temp:
            pending = Path(temp) / batch
            pending.mkdir()
            original = pending / ("original" + ext)
            original.write_bytes(raw)
            known = {}
            for previous in base.iterdir():
                if re.fullmatch("[0-9a-f]{64}", previous.name):
                    for f in previous.iterdir():
                        if (
                            re.fullmatch("[0-9a-f]{64}", f.stem)
                            and f.is_file()
                            and not f.is_symlink()
                        ):
                            require(
                                digest(f.read_bytes()) == f.stem,
                                "Изменено сохранённое вложение",
                            )
                            known[f.stem] = previous.name + "/" + f.name
            files = Attachments(pending, known)
            index = []
            external = {}
            for m in old:
                if m["external"]:
                    external.setdefault(m["external"], set()).add(m["content"])
            seen = {m["id"] for m in old}
            contents = {m["content"] for m in old}
            for n, content in enumerate(messages(original), 1):
                require(n <= MAX_MESSAGES, "Разделите ящик на небольшие части")
                item = parse(content, files, role)
                prior = external.get(item["external"])
                item["position"] = n
                item["repeat"] = item["id"] in seen or bool(
                    prior and item["content"] in prior
                )
                item["review"] = not item["repeat"] and (
                    bool(prior) or item["content"] in contents
                )
                if item["external"]:
                    external.setdefault(item["external"], set()).add(item["content"])
                seen.add(item["id"])
                contents.add(item["content"])
                index.append(item)
            require(index, "Не найдено писем")
            (pending / "messages.json").write_text(
                json.dumps(index, ensure_ascii=False, indent=2), encoding="utf8"
            )
            pending.rename(dest)
    return {
        "batch": batch,
        "added": sum(not i["repeat"] for i in index),
        "review": sum(i["review"] for i in index),
        "total": len(index),
    }


def threads(items):
    # Учитываем ответы до импорта исходного письма и неполные цепочки.
    roots = {}

    def find(k):
        roots.setdefault(k, k)
        while roots[k] != k:
            roots[k] = roots[roots[k]]
            k = roots[k]
        return k

    for item in items:
        code = item["external"] or item["id"]
        for parent in item["references"]:
            roots[find(code)] = find(parent)
    return [
        {
            "id": i["id"],
            "thread": find(i["external"] or i["id"]),
            "role": i["role"],
            "date": i["date"],
            "review": i["review"],
            "analysis": i["analysis"],
        }
        for i in items
        if not i["repeat"]
    ]
