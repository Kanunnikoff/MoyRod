"""Разбор, сопоставление и обратимое объединение деревьев без сетевых запросов."""

import argparse
import hashlib
import json
import os
import re
from copy import deepcopy
from pathlib import Path

from book import Book, read_project, text
from evidence import require
from names import fold
from plates import read, write
from workspace import DRAFT, locked, safe, verify_base

MONTHS = [
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
]
EVENTS = {"BIRT": "born", "DEAT": "died"}
LINE = re.compile(r"(\d{1,2}) (?:@([^@\s]+)@ )?([A-Za-z0-9_]+)(?: (.*))?")
MAX_SIZE = 64 * 1024 * 1024


def readable(code):
    # Не допускаем десять цифр подряд в машинном коде. При такой длине
    # защитная проверка обоснованно считает текст возможным телефоном.
    return re.sub(r"([0-9]{8})(?=[0-9]{2})", r"\1x", code)


def digest(data):
    return hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def parse(raw, encoding="utf-8-sig"):
    require(len(raw) <= MAX_SIZE, "Файл больше 64 МиБ. Разделите дерево по ветвям.")
    rows = []
    stack = []
    ids = set()
    for line_no, line in enumerate(raw.decode(encoding).splitlines(), 1):
        if not line.strip():
            continue
        match = LINE.fullmatch(line)
        require(match, f"Некорректная строка {line_no}")
        level, xref, tag, value = match.groups()
        level = int(level)
        require(
            level <= len(stack)
            and level <= 32
            and (not xref or level == 0 and xref not in ids),
            f"Проверьте уровень или код в строке {line_no}",
        )
        if xref:
            ids.add(xref)
        stack = stack[:level]
        node = {
            "tag": tag.upper(),
            "key": xref,
            "value": value or "",
            "line": line_no,
            "children": [],
        }
        target = stack[-1]["children"] if stack else rows
        target.append(node)
        stack.append(node)
    require(
        rows
        and rows[0]["tag"] == "HEAD"
        and rows[-1]["tag"] == "TRLR"
        and not any(n["tag"] in ("HEAD", "TRLR") for n in rows[1:-1]),
        "Проверьте заголовок и конец GEDCOM",
    )
    return rows


def children(row, tag):
    return [n for n in row["children"] if n["tag"] == tag]


def first(row, tag):
    return next((n["value"] for n in children(row, tag)), "")


def date_value(value):
    from datetime import date

    m = re.fullmatch(r"(?:(?:(\d{1,2}) )?([A-Z]{3}) )?(\d{4})", value)
    if not m:
        return None
    day, month, year = m.groups()
    try:
        dt = date(int(year), MONTHS.index(month) + 1 if month else 1, int(day or 1))
    except ValueError:
        return None
    return dt.isoformat()[: 10 if day else 7 if month else 4]


def family_roles(records):
    """Прямая ссылка и обратная, если есть, должны описывать одну роль."""
    persons = {r["key"]: r for r in records if r["tag"] == "INDI"}
    families = {}
    guarded = set()
    for fam in records:
        if fam["tag"] != "FAM":
            continue
        fid = fam["key"]
        require(fid, "Нет номера семьи")
        roles = families[fid] = {}
        for role in ("HUSB", "WIFE", "CHIL"):
            rows = children(fam, role)
            require(role == "CHIL" or len(rows) <= 1, "Роль в семье повторяется")
            for r in rows:
                who = r["value"][1:-1]
                require(
                    r["value"] == f"@{who}@" and who in persons and who not in roles,
                    "Неизвестный или повторный участник",
                )
                roles[who] = "FAMC" if role == "CHIL" else "FAMS"
    for who, row in persons.items():
        seen = set()
        for tag in ("FAMC", "FAMS"):
            for r in children(row, tag):
                fid = r["value"][1:-1]
                require(
                    r["value"] == f"@{fid}@"
                    and families.get(fid, {}).get(who) == tag
                    and fid not in seen,
                    "Несогласованные ссылки на семью",
                )
                seen.add(fid)
                if tag == "FAMC" and (
                    children(r, "STAT")
                    or any(x["value"].upper() != "BIRTH" for x in children(r, "PEDI"))
                ):
                    guarded.add((fid, who))
        # При неясной записи об усыновлении безопаснее отложить все семьи ребёнка.
        for event in children(row, "ADOP"):
            refs = children(event, "FAMC")
            if not refs:
                guarded.add((None, who))
            for r in refs:
                fid = r["value"][1:-1]
                require(
                    families.get(fid, {}).get(who) == "FAMC",
                    "Неверная семья усыновления",
                )
                guarded.add((fid, who))
    return guarded


def decode(raw, encoding="utf-8-sig"):
    records = parse(raw, encoding)
    # Сохраняем контекст события в отчёте до отбора подтверждённых полей.
    titles = {n["key"]: first(n, "TITL") for n in records if n["tag"] == "SOUR"}
    people = {}
    pairs = []
    warnings = []
    for n in records:
        if n["tag"] != "INDI":
            continue
        k = n["key"]
        require(k, "Нет кода человека")
        names = children(n, "NAME")
        name = names[0]["value"] if names else ""
        parts = name.split("/")
        if len(parts) == 3:
            name = " ".join([parts[1], parts[0], parts[2]])
        if names and not name.strip():
            name = first(names[0], "SURN") + " " + first(names[0], "GIVN")
        row = {"name": " ".join(name.split()), "line": n["line"]}
        if len(names) != 1:
            warnings.append(f"{k} · проверьте число имён")
        for event, field in EVENTS.items():
            items = children(n, event)
            if not items:
                continue
            dates = children(items[0], "DATE")
            value = (
                date_value(dates[0]["value"]) if len(items) == len(dates) == 1 else None
            )
            if value:
                row[field] = value
            else:
                warnings.append(
                    f"{k} · {event} · неопределённая или повторная дата сохранена в оригинале"
                )
        for event in n["children"]:
            context = [
                {
                    "title": titles.get(c["value"].strip("@"), c["value"]),
                    "page": first(c, "PAGE"),
                }
                for c in children(event, "SOUR")
            ]
            if first(event, "PLAC") or context:
                row.setdefault("context", []).append(
                    {
                        "event": event["tag"],
                        "line": event["line"],
                        "place": first(event, "PLAC"),
                        "sources": context,
                    }
                )
        if row.get("context") or any(
            e["tag"] not in {"NAME", "SEX", "BIRT", "DEAT", "FAMS", "FAMC"}
            for e in n["children"]
        ):
            warnings.append(
                f"{k} · дополнительные поля требуют сверки через transfer --inspect"
            )
        people[k] = row
    require(people, "В файле нет людей")
    guarded = family_roles(records)
    for fam in records:
        if fam["tag"] != "FAM":
            continue
        members = {}
        for tag in ("HUSB", "WIFE", "CHIL"):
            group = []
            for node in children(fam, tag):
                ref = node["value"]
                require(
                    ref.startswith("@") and ref.endswith("@") and ref[1:-1] in people,
                    f"Неизвестный участник, строка {node['line']}",
                )
                group.append(ref[1:-1])
            members[tag] = group
        adults = members["HUSB"] + members["WIFE"]
        if len(adults) == 2:
            pairs.append([*adults, "partner"])
        for kid in members["CHIL"]:
            if (fam["key"], kid) in guarded or (None, kid) in guarded:
                warnings.append(
                    f"{kid} · проверить PEDI, STAT или ADOP. Связь с родителями отложена"
                )
                continue
            pairs.extend([parent, kid, "parent"] for parent in adults)
    return people, pairs, warnings


def proposal(data, people, pairs):
    from collections import defaultdict

    index = defaultdict(list)
    for person in data["people"]:
        for word in set(fold(person["name"]).split()):
            index[word].append(person)
    result = {}
    for k, p in people.items():
        words = set(fold(p["name"]).split())
        options = []
        candidates = {q["id"]: q for word in words for q in index[word]}
        for q in candidates.values():
            matched = words & set(fold(q["name"]).split())
            if len(matched) < min(2, len(words)):
                continue
            conflicts = [
                f for f in EVENTS.values() if p.get(f) and q.get(f) and q[f] != p[f]
            ]
            options.append(
                {"id": q["id"], "shared": len(matched), "differences": conflicts}
            )
        result[k] = sorted(
            options, key=lambda r: (len(r["differences"]), -r["shared"], r["id"])
        )
    groups = defaultdict(list)
    for k, r in people.items():
        name = fold(r["name"])
        if name:
            groups[name].append(k)
    return {
        "people": people,
        "matches": result,
        "relations": pairs,
        "same_names": [g for g in groups.values() if len(g) > 1],
    }


def merge(base, raw, choices, encoding="utf-8-sig"):
    people, pairs, issues = decode(raw, encoding)
    review = proposal(base, people, pairs)
    require(set(choices) <= {"map", "proofs"}, "Неизвестное поле решения")
    selected = choices.get("map", {})
    data = deepcopy(base)
    current = {p["id"]: p for p in data["people"]}
    src = {s["id"]: s for s in data["sources"]}
    mapping = {}
    additions = []
    # Один и тот же файл и исходный код порождают стабильный номер.
    # При повторении сохраняем все принятые пользователем исправления.
    origin = "G" + readable(hashlib.sha256(raw).hexdigest()[:16])
    for k, target in selected.items():
        row = people[k]
        suffix = readable(digest([origin, k])[:16])
        ref = "X" + suffix
        pid = "I" + suffix if target == "new" else target
        require(target == "new" or pid in current, "Неизвестная карточка")
        require(pid not in mapping.values(), "Сначала разберите повторяющиеся карточки")
        mapping[k] = pid
        source = {
            "id": ref,
            "origin": origin,
            "kind": "index",
            "title": "Пользовательское дерево GEDCOM",
            "locator": f"Набор {origin} · строка {row['line']}",
        }
        if ref in src:
            require(
                src[ref] == source and pid in current and ref in current[pid]["refs"],
                "Ранее принято другое решение",
            )
            continue
        if target == "new":
            require(pid not in current, "Повтор номера карточки")
            text(row["name"])
            fields = {f: v for f, v in row.items() if f != "line"}
            person = dict(
                fields,
                id=pid,
                status="candidate",
                category="lead",
                refs=[ref],
                uncertain=list(fields),
                verify="Проверить по независимым документам.",
                question="Как установить связь с семьёй?",
            )
            current[pid] = person
            data["people"].append(person)
        else:
            # Каждое чтение хранится отдельно. Из внешнего дерева не меняем
            # даты и происхождение исходного факта даже при совпадении имён.
            old = current[pid]
            for f, label in (("name", "Имя"), ("born", "Рождение"), ("died", "Смерть")):
                if row.get(f) and row[f] != old.get(f):
                    text(row[f])
                    old.setdefault("facts", []).append(
                        {
                            "text": f"{label} в другом дереве · {row[f]} (?)",
                            "refs": [ref],
                            "category": "lead",
                            "verify": "Сверить с документом.",
                        }
                    )
            old["refs"].append(ref)
        data["sources"].append(source)
        additions.append(pid)
    for proof in choices.get("proofs", []):
        edge = proof["edge"]
        require(edge in pairs, "Связи нет во входном дереве")
        a, b, kind = edge
        link = {
            "a": mapping[a],
            "b": mapping[b],
            "kind": kind,
            "method": proof["method"],
            "reason": proof["reason"],
            "refs": proof["refs"],
            "verified": True,
        }
        require(
            all(ref in src and src[ref]["kind"] == "record" for ref in link["refs"]),
            "Нужны отдельные документы проекта",
        )
        for pid in (mapping[a], mapping[b]):
            if current[pid]["status"] == "candidate":
                require(
                    pid.startswith("I")
                    and any(
                        x["origin"] == origin and x["id"] in current[pid]["refs"]
                        for x in data["sources"]
                    ),
                    "Сначала отдельно проверьте личность прежнего кандидата",
                )
                current[pid]["status"] = "family"
        if link not in data["links"]:
            data["links"].append(link)
    return data, {
        **review,
        "warnings": issues,
        "mapping": mapping,
        "changed": additions,
        "proofs": choices.get("proofs", []),
        "preview": digest([base, choices, origin, encoding, data]),
    }


def run(folder, path, choices, encoding, approval):
    with locked(folder):
        draft = safe(folder, DRAFT)
        if approval:
            require(draft.is_dir(), "Сначала workspace.py begin")
        if draft.exists():
            verify_base(folder, draft)
        book, _ = read_project(folder, draft.exists())
        require(path.stat().st_size <= MAX_SIZE, "Слишком большой файл")
        raw = path.read_bytes()
        data, report = merge(book.d, raw, choices, encoding)
        # В том числе проверяем циклы, пороги возраста и доказательства до записи.
        Book(folder, data).html()
        if approval:
            require(
                report["preview"] == approval,
                "Изменились исходные данные или решения. Повторите просмотр",
            )
            if data != book.d:
                original = safe(folder, "originals")
                original.mkdir(exist_ok=True, mode=0o700)
                backup = safe(
                    original, "tree-" + hashlib.sha256(raw).hexdigest() + ".ged"
                )
                if not backup.exists():
                    with backup.open("xb") as f:
                        f.write(raw)
                require(backup.read_bytes() == raw, "Повреждена копия исходника")
                write(draft / "family.json", data)
            report["draft"] = True
        return report


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    cli.add_argument("file", type=Path)
    cli.add_argument("--decisions", type=Path)
    cli.add_argument(
        "--encoding", choices=("utf-8-sig", "utf-16", "cp1251"), default="utf-8-sig"
    )
    cli.add_argument("--approve")
    a = cli.parse_args()
    try:
        print(
            json.dumps(
                run(
                    a.project.resolve(),
                    a.file,
                    read(a.decisions) if a.decisions else {},
                    a.encoding,
                    a.approve,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as ex:
        cli.error(str(ex))


if __name__ == "__main__":
    main()
