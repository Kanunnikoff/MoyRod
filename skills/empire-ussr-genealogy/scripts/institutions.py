"""Ранжирование местных кандидатов. Историю учреждения подтверждает исследователь."""

import re
from urllib.parse import urlsplit

from deadlines import iso
from evidence import require, valid_id
from names import fold

ROUTES = {
    "крещен": (
        "Архив прихода и духовной консистории",
        "Метрические книги, сведения о родителях и восприемниках",
    ),
    "рождени": (
        "Архив места рождения или орган регистрации",
        "Запись о рождении, имена родителей",
    ),
    "колхоз": (
        "Районный архив и архив по личному составу",
        "Протоколы собраний, списки колхозников, лицевые счета",
    ),
    "плен": (
        "Служба розыска и архив места плена",
        "Карточка пленного, этапы и сведения о возвращении",
    ),
    "госпитал": (
        "Архив военно-медицинских документов",
        "Алфавитная книга госпиталя, поступление и выбытие",
    ),
    "наград": (
        "Ведомственный архив и архив учреждения",
        "Наградные документы и приказ",
    ),
    "спецпоселен": (
        "Архив места поселения и ведомственный архив",
        "Карточки учёта, состав семьи и перемещения",
    ),
    "университет": (
        "Архив университета и его предшественников",
        "Приказы, дело студента, диплом",
    ),
    "школ": (
        "Школьный музей, отдел образования",
        "Приказы о зачислении, педагогические списки, фотографии",
    ),
    "учител": ("Школа, районный архив", "Тарификационные списки, приказы, личное дело"),
    "институт": (
        "Архив вуза и преемник",
        "Личное дело, приказы, книга выдачи дипломов",
    ),
    "училищ": (
        "Архив училища, колледжа или ведомства",
        "Списки учащихся, выпуск, распределение",
    ),
    "завод": (
        "Отдел кадров и архив по личному составу",
        "Лицевые счета и приказы о приёме",
    ),
    "мельниц": ("Земство и уездный архив", "Страховые описи, налоговые ведомости"),
    "лавк": ("Финансовый отдел, городской архив", "Регистрация торговли, патенты"),
    "священн": ("Епархия и семинария", "Клировые ведомости и послужные списки"),
    "репресс": (
        "Архив места следствия или исполнения решения",
        "Дело, учётная карточка, реабилитация",
    ),
    "угнан": (
        "Arolsen Archives, городской архив и предприятие",
        "Регистрация, страхование, карточки труда",
    ),
    "призыв": (
        "Военкомат и профильный военный архив",
        "Алфавитный список, документы части",
    ),
    "брак": (
        "Государственный архив или ЗАГС",
        "Запись о браке, имена и возраст супругов",
    ),
    "газет": ("Региональная библиотека и редакция", "Подшивки, указатель, некролог"),
}


def official(url):
    parsed = urlsplit(url)
    return (
        parsed.scheme in {"https", "http"}
        and parsed.hostname
        and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
    )


def directory(rows):
    index = {}
    for r in rows:
        code = r["id"]
        require(
            valid_id(code)
            and code not in index
            and r["name"].strip()
            and r["region"].strip(),
            "Проверьте код учреждения и регион",
        )
        for contact in r.get("channels", []):
            require(
                official(contact["url"])
                and contact["kind"].strip()
                and contact["requirements"].strip(),
                "Нужна публичная страница учреждения, канал и условия",
            )
            iso(contact["checked"])
        index[code] = r
    for r in rows:
        for edge in r.get("links", []):
            require(
                edge["to"] in index
                and edge["to"] != r["id"]
                and edge["type"] in {"переименование", "преемник", "хранитель"}
                and official(edge["url"])
                and edge["period"].strip(),
                "Проверьте основание связи учреждений",
            )
    return index


def route(index, start):
    # Хранитель кадровых дел может отличаться от юридического преемника.
    seen = set()
    queue = [start]
    while queue:
        uid = queue.pop(0)
        if uid in seen:
            continue
        seen.add(uid)
        row = index[uid]
        yield row
        queue.extend(edge["to"] for edge in row.get("links", []))


def plan(index, context):
    result = []
    normalized = fold(context)
    for hint, (where, expected) in ROUTES.items():
        # «Приказ о выступлении» не должен направлять к документам о плене.
        if re.search(r"\b" + re.escape(hint), normalized):
            result.append(
                {
                    "priority": 2,
                    "name": where,
                    "reason": hint,
                    "expected": expected,
                    "check": "Найти местное учреждение и подтвердить хранение",
                }
            )
    for inst in index.values():
        reasons = [
            v
            for v in [inst["name"], *inst.get("aliases", []), *inst.get("topics", [])]
            if re.search(r"(?<!\w)" + re.escape(fold(v)) + r"(?!\w)", normalized)
        ]
        local = bool(
            re.search(
                r"(?<!\w)" + re.escape(fold(inst["region"])) + r"(?!\w)", normalized
            )
        )
        if reasons or local:
            result.append(
                {
                    "priority": 1 if local and reasons else 2 if reasons else 3,
                    "name": inst["name"],
                    "reason": reasons + ([inst["region"]] if local else []),
                    "expected": inst.get("expected", "Уточнить по описи"),
                    "path": list(route(index, inst["id"])),
                }
            )
    return sorted(result, key=lambda x: x["priority"])
