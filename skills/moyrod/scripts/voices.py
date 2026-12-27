"""Закрытый журнал разговоров. Не отправляет вопросы и не переносит цитаты в книгу."""

import hashlib
import itertools
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from defusedxml import ElementTree
from evidence import require, valid_id
from plates import pages, read, sha, write
from workspace import locked, safe

ASSETS = Path(__file__).resolve().parents[1] / "assets"
BANK = read(ASSETS / "interviews.json")
SENSITIVE = {"loss", "war", "faith", "graves", "legend"}
SAMPLE_RATE = 16000
TEXT_LIMIT = 64 * 1024 * 1024
WA = re.compile(
    r"(?m)^[\u200e\u200f]?\[?(\d{1,4}[./-]\d{1,2}[./-]\d{1,4},?\s+\d{1,2}:\d{2}(?::\d\d)?(?:\s?[AP]M)?)\]?(?:\s+-)?\s+([^:\n]+):\s?"
)


def file_in(root, name):
    require(name and not Path(name).is_absolute(), "Нужен путь внутри originals")
    path = safe(root / "originals", name)
    require(
        not (root / "originals").is_symlink() and path.is_file(), "Проверьте оригинал"
    )
    return path


def journal(root):
    place = safe(root, "vault")
    require(safe(root, "family.json").is_file(), "Нет проекта")
    place.mkdir(exist_ok=True, mode=0o700)
    return place


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def ask(root, profile, answer="", count=4, save=False):
    """Назначаем постоянный номер вопроса. Список к показу можно пересчитать без записи."""
    who = profile["id"]
    require(
        valid_id(who) and 1 <= count <= 6,
        "Нужны условный код и от одного до шести вопросов",
    )
    data = read(root / "family.json")
    person = next(x for x in data["people"] if x["id"] == profile["person"])
    with locked(root):
        path = safe(journal(root), "questions.json")
        past = read(path) if path.exists() else {}
        seen = set(past.get(who, [])) | set(profile.get("covered", []))
        themes = profile.get("topics", [])
        allowed = set(profile.get("allowed", []))
        history = " ".join(
            [
                profile.get("relation", ""),
                profile.get("known", ""),
                json.dumps(person.get("facts", []), ensure_ascii=False),
            ]
        ).lower()
        scored = []
        for item in BANK:
            code = item["code"]
            if code in SENSITIVE - allowed or code in profile.get("skip", []):
                continue
            score = (
                6 * (code in themes)
                + sum(w in history for w in item["words"])
                + 10 * sum(w in answer.lower() for w in item["words"])
            )
            for n, q in enumerate(item["questions"], 1):
                key = code + str(n)
                if key not in seen:
                    scored.append((score, key, item["title"], q))
        # Смена темы после пары вопросов оставляет место для свободного рассказа.
        result = []
        used = Counter()
        for score, key, title, q in sorted(scored, key=lambda r: -r[0]):
            if len(result) == count:
                break
            if used[title] >= 2:
                continue
            result.append({"id": key, "topic": title, "question": q})
            used[title] += 1
        if save:
            past[who] = sorted(seen | {r["id"] for r in result})
            write(path, past)
    mode = "Уточнить, от кого известен рассказ"
    if profile.get("birth") and profile.get("year"):
        age = int(profile["year"]) - int(profile["birth"])
        if age < 5:
            for row in result:
                row["question"] = (
                    "Что вы слышали от старших по этой теме? Уточнение для ведущего · "
                    + row["question"]
                )
        if age >= 5:
            mode = f"Спросить о личных впечатлениях, возраст около {age} лет"
    return {
        "person": person["id"],
        "relation": profile.get("relation"),
        "mode": mode,
        "questions": result,
    }


def cues(text):
    # Фрагменты для проверки с контекстом. Ни одна подсказка не устанавливает личность.
    patterns = {
        "years": r"\b(?:1[5-9]|20)\d\d\b",
        "names": r"\b[А-ЯЁ][а-яё-]+(?: [А-ЯЁ][а-яё-]+){1,2}\b",
        "places": r"\b(?:[Вв] |[Ии]з |[Нн]а |[Сс]ело |[Хх]утор )([А-ЯЁ][а-яё-]+)",
        "events": r"\b((?:родил|умер|венча|переех|препода|работа|эвакуир|воев|поступ|женил|служил)[а-яё]*)",
    }
    return {k: v for k, p in patterns.items() if (v := re.findall(p, text))}


def parse_messages(path, models=None):
    ext = path.suffix.lower()
    require(path.stat().st_size <= TEXT_LIMIT, "Разделите большую выгрузку")
    if ext == ".json":
        doc = read(path)
        for row in doc["messages"] if isinstance(doc, dict) else doc:
            raw = row.get("text", row.get("body", ""))
            if isinstance(raw, list):
                raw = "".join(v if isinstance(v, str) else v["text"] for v in raw)
            yield {
                "sender": row.get("from", row.get("address", "")),
                "date": row.get("date", ""),
                "text": raw,
                "files": [row[k] for k in ("photo", "file") if row.get(k)],
                "external": row.get("id"),
                "reply": row.get("reply_to_message_id"),
            }
    elif ext == ".xml":
        for row in ElementTree.parse(path).iter("sms"):
            yield {
                "date": row.get("date"),
                "sender": row.get("address"),
                "text": row.get("body", ""),
                "direction": row.get("type"),
            }
    elif ext in {".txt", ".md"}:
        raw = path.read_text(encoding="utf-8-sig")
        matches = list(WA.finditer(raw))
        if not matches:
            yield {"text": raw}
        elif raw[: matches[0].start()].strip():
            yield {"text": raw[: matches[0].start()]}
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
            yield {"date": m[1], "sender": m[2], "text": raw[m.end() : end].rstrip()}
    else:
        from reading import recognize

        require(
            models and ext in {".png", ".jpg", ".jpeg", ".tiff", ".pdf", ".webp"},
            "Для снимков укажите --models, для почты используйте office.py",
        )
        for i, im in pages(path):
            lines = recognize(im, models, "rus")["lines"]
            yield {
                "page": i,
                "text": "\n".join(x["literal"] for x in lines),
                "lines": lines,
                "verified": False,
            }


def ingest(root, name, thread, models=None):
    require(valid_id(thread), "Укажите постоянный код переписки")
    src = file_in(root, name)
    if src.suffix.lower() in {".eml", ".mbox"}:
        from mailbox_import import archive

        return archive(root, src, "смешанные")
    batch = sha(src)
    with locked(root):
        location = safe(journal(root), "messages.json")
        data = read(location) if location.exists() else {"batches": {}, "messages": {}}
        items = data["messages"]
        before = len(items)
        seen = Counter()
        ordered = []
        for i, row in enumerate(parse_messages(src, models), 1):
            # Сохраняем и повтор реплики внутри одного разговора, и порядок
            # в пересекающихся выгрузках. Исправленный текст получает новый ключ.
            token = fingerprint([thread, row])
            seen[token] += 1
            key = f"{token}-{seen[token]}"
            ordered.append(key)
            items.setdefault(key, dict(**row, cues=cues(row["text"])))
        require(ordered and sha(src) == batch, "Пустая либо изменившаяся выгрузка")
        data["batches"][thread + "-" + batch] = {
            "file": name,
            "thread": thread,
            "order": ordered,
        }
        write(location, data)
    return {"added": len(items) - before, "total": len(items), "batch": batch}


def transcribe(root, name, model, speakers=None):
    from faster_whisper import WhisperModel

    path = file_in(root, name)
    require(
        model.is_dir()
        and (model / "tokenizer.json").is_file()
        and (model / "model.bin").is_file(),
        "Нужна полная местная модель",
    )
    spans = read(speakers) if speakers else []
    for s in spans:
        require(
            0 <= s["start"] < s["end"] and valid_id(s["speaker"]),
            "Проверьте разметку голосов",
        )
    engine = WhisperModel(
        str(model.resolve()), device="cpu", compute_type="int8", local_files_only=True
    )
    result = []
    digest = sha(path)
    # Декодируем сами из открытого файла. Запрещаем вложенные сетевые
    # источники и передаём модели только монофоническую дорожку 16 кГц.
    import av
    import numpy as np

    with (
        path.open("rb") as stream,
        av.open(stream, options={"protocol_whitelist": "pipe"}) as container,
    ):
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
        audio = []
        for frame in container.decode(audio=0):
            frame.pts = None
            audio.extend(
                piece.to_ndarray().flatten() for piece in resampler.resample(frame)
            )
        audio.extend(piece.to_ndarray().flatten() for piece in resampler.resample(None))
    require(audio, "Нет звуковой дорожки")
    waveform = np.concatenate(audio)
    duration = len(waveform) / SAMPLE_RATE
    # Не даём одной плохо распознанной реплике вытеснить другую. Между
    # размеченными репликами также может быть речь. Промежутки сохраняем.
    cuts = {0.0, duration}
    for row in spans:
        require(row["end"] <= duration + 0.05, "Разметка выходит за конец записи")
        cuts.update(min(duration, row[k]) for k in ("start", "end"))
    cuts = sorted(cuts)
    for left, right in itertools.pairwise(cuts):
        if right - left < 0.001:
            continue
        voices = [r["speaker"] for r in spans if r["start"] < right and r["end"] > left]
        speaker = voices[0] if len(voices) == 1 else "Голос (?)"
        chunks, _ = engine.transcribe(
            waveform[round(left * SAMPLE_RATE) : round(right * SAMPLE_RATE)],
            language="ru",
            condition_on_previous_text=False,
        )
        last = left
        for segment in chunks:
            start = max(last, left + segment.start)
            end = min(right, left + segment.end)
            if start - last > 1 and start < right:
                result.append(
                    {
                        "start": round(last, 3),
                        "end": round(start, 3),
                        "speaker": speaker,
                        "text": "[сверить запись]",
                    }
                )
                last = start
            if round(end, 3) > round(start, 3) and segment.text.strip():
                result.append(
                    {
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "speaker": speaker,
                        "text": segment.text.strip(),
                    }
                )
                last = end
        if last == left or right - last > 1:
            result.append(
                {
                    "start": round(last, 3),
                    "end": round(right, 3),
                    "speaker": speaker,
                    "text": "[сверить запись]",
                }
            )
    require(result and sha(path) == digest, "Нет речи или запись изменилась")
    for r in result:
        r["cues"] = cues(r["text"])
    data = {
        "file": name,
        "sha256": digest,
        "model": sha(model / "model.bin"),
        "verified": False,
        "segments": result,
    }
    dest = safe(journal(root), "speech-" + fingerprint(data) + ".json")
    if not dest.exists():
        write(dest, data)
    return {"draft": dest.name, "segments": len(result)}


def compare(rows):
    groups = defaultdict(lambda: defaultdict(set))
    origins = defaultdict(set)
    for r in rows:
        group = r["origin"]
        require(
            valid_id(group) and r["value"].strip() and r["topic"].strip(),
            "Нет темы, значения или происхождения",
        )
        groups[r["topic"]][r["value"].casefold().strip()].add(group)
        origins[(r["topic"], group)].add(r["value"].casefold().strip())
    return [
        {
            "topic": topic,
            "conflict": len(values) > 1,
            "values": {k: sorted(v) for k, v in values.items()},
            "shared": [g for (t, g), v in origins.items() if t == topic and len(v) > 1],
        }
        for topic, values in groups.items()
    ]
