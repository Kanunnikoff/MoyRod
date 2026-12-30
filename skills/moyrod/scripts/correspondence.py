"""Составление черновика и проверка истории. Не отправляет сообщения."""

import hashlib
import json
from pathlib import Path

from deadlines import iso
from evidence import require
from register import INFORMATIONAL, request_summary

LIBRARY = json.loads(
    (Path(__file__).resolve().parents[1] / "assets/letters.json").read_text(
        encoding="utf8"
    )
)
PRE = {"запланировано", "черновик", "ожидает согласования"}
SENT = {"отправлено", "доставлено", "зарегистрировано", "ожидаем ответ"}
REPLY = {
    "требуется уточнение",
    "требуются документы",
    "предложена платная работа",
    "ожидает решения об оплате",
    "перенаправлено",
    "частичный ответ",
    "получены документы",
    "получен отрицательный ответ",
}
STATUSES = PRE | SENT | REPLY | {"отложено", "закрыто"}
ALLOWED = {
    "история": SENT | REPLY,
    "план": {"запланировано"},
    "черновик": {"черновик", "ожидает согласования"},
    "отправка": {"отправлено", "ожидаем ответ"},
    "доставка": {"доставлено", "ожидаем ответ"},
    "автоответ": {"ожидаем ответ"},
    "регистрация": {"зарегистрировано", "ожидаем ответ"},
    "перенаправление": {"перенаправлено"},
    "ответ": REPLY,
    "смета": {"предложена платная работа", "ожидает решения об оплате"},
    "проверка": REPLY | {"закрыто", "ожидаем ответ"},
    "пауза": {"отложено"},
    "возобновление": PRE | REPLY | SENT,
    "исправление": STATUSES,
}


def current(rows, baseline):
    request_summary(rows)
    require(
        type(baseline) is int and 0 <= baseline <= len(rows),
        "Повреждена граница прежнего реестра",
    )
    latest = {}
    answered = set()
    for index, r in enumerate(rows):
        key = r["request_id"].strip()
        prior = latest.get(key)
        old = prior["status"].strip().casefold() if prior else ""
        state = r["status"].strip().casefold()
        kind = r.get("event_type", "").strip().casefold()
        # Восстановленный ответ и разбор этого же письма имеют один ключ.
        if kind == "ответ" or (kind == "история" and state in REPLY):
            identity = (key, r.get("message_ref", "").strip())
            if identity[1]:
                require(index < baseline or identity not in answered, "Ответ уже учтён")
                answered.add(identity)
        if index >= baseline:
            iso(r["date"])
            require(state in STATUSES and kind in ALLOWED, f"{key} · неизвестный этап")
            if kind == "регистрация":
                require(
                    r["registration_number"].strip() or r["receipt"].strip(),
                    "Укажите подтверждение регистрации",
                )
            if kind == "история":
                require(state in ALLOWED[kind], "Для истории нужна отправка или ответ")
                require(
                    not prior
                    and (r["message_ref"].strip() or r["receipt"].strip())
                    and r["answer"].strip(),
                    "Начальную запись подтверждают подлинником",
                )
            elif kind == "исправление":
                require(
                    prior and r["answer"].strip() and state == old,
                    "Объясните исправление. Смену этапа внесите отдельно",
                )
            elif (
                kind in INFORMATIONAL
                and state == old
                and kind != "отправка"
                and old not in PRE
            ):
                pass
            else:
                require(
                    state in ALLOWED[kind], f"{key} · событие не соответствует статусу"
                )
                if old in {"закрыто", "отложено"}:
                    require(
                        kind == "возобновление", "Сначала зафиксируйте возобновление"
                    )
                if kind == "возобновление":
                    require(
                        old in {"закрыто", "отложено"},
                        "Возобновить можно закрытый или отложенный вопрос",
                    )
                if kind == "план":
                    require(not prior, "План начинают с нового вопроса")
                if kind == "отправка":
                    require(
                        old == "ожидает согласования"
                        and r["approval"].strip()
                        and (r["receipt"].strip() or r["message_ref"].strip()),
                        "Нужны показанный черновик, подтверждение пользователя и свидетельство отправки",
                    )
                if kind in {"ответ", "смета", "перенаправление", "проверка"}:
                    require(
                        prior and r["answer"].strip(),
                        "Нужны прежний вопрос и содержание ответа",
                    )
                if kind == "возобновление" and state not in PRE:
                    require(
                        r["answer"].strip()
                        and (r["message_ref"].strip() or r["receipt"].strip()),
                        "Для восстановления укажите основание",
                    )
                if kind in {"доставка", "регистрация", "автоответ"}:
                    require(old in SENT, "Уведомление не меняет содержательный ответ")
                if state == "закрыто":
                    require(
                        prior and old in REPLY and r["answer"].strip(),
                        "Для закрытия нужен разобранный результат",
                    )
                if old in PRE and kind not in {"черновик", "отправка", "пауза"}:
                    raise ValueError("Нельзя принять ответ на неотправленный черновик")
            if r.get("next_date"):
                iso(r["next_date"])
        latest[key] = r
    return latest


def letter(topic, lang, context, body="", signature="[подпись]"):
    require(
        topic in LIBRARY["topics"] and lang in LIBRARY["languages"],
        "Проверьте тему и язык",
    )
    title, request, hints = LIBRARY["topics"][topic]
    greeting, intro, price, ending = LIBRARY["languages"][lang]
    # Тема сама по себе не определяет получателя. Памятка остаётся в поле
    # проверки, чтобы сведения о заявителе не попали в текст для учреждения.
    if topic in {"service", "draft", "grave"}:
        hints += (
            ". Если адресат — военное ведомство, оцени риски для заявителя, "
            "включая призыв и мобилизацию. При сомнениях или нехватке сведений "
            "сначала уточни их у пользователя. См. references/letters.md."
        )
    if not body:
        require(lang == "ru", "Переведите согласованный содержательный абзац целиком")
        body = request if topic == "thanks" else "Прошу Вас по возможности " + request + "."
        if topic not in {"thanks", "follow", "price"}:
            body += " Буду признателен за указание источника сведений или возможного места хранения документов."
    # Во вводном абзаце связываем цель поиска с обстоятельствами семьи.
    # При продолжении переписки контекст уже содержит повод для ответа.
    if lang == "ru":
        opening = context.strip()
        if topic not in {"thanks", "follow", "clarify"}:
            opening = (intro + " " + opening).strip()
        parts = [greeting, opening, body]
    else:
        parts = [greeting, intro, context, body]
    if topic not in {"thanks", "follow"}:
        parts.append(price)
    if lang == "ru" and topic != "thanks":
        parts.append("Благодарю Вас за внимание к моей просьбе!")
    parts = [part for part in parts if part.strip()]
    return {
        "topic": title,
        "check": hints,
        "text": "\n\n".join([*parts, ending + "\n" + signature]),
    }


def fingerprint(draft):
    # Отпечаток позволяет заметить подмену письма после показа. Он не выражает
    # согласия пользователя и не заменяет проверку полномочий в момент отправки.
    require(
        all(draft[k].strip() for k in ("recipient", "subject", "text", "channel")),
        "Нет адресата, темы, текста или канала",
    )
    copies = []
    for path in draft.get("files", []):
        file = Path(path)
        require(file.is_file() and not file.is_symlink(), "Проверьте вложение")
        copies.append(hashlib.sha256(file.read_bytes()).hexdigest())
    return hashlib.sha256(
        json.dumps([draft, copies], sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
