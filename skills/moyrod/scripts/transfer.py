"""Локальный обмен деревьями. Исходные узлы остаются в закрытом отчёте."""

import argparse, json, hashlib, re, sys
from pathlib import Path
from deskio import save, read_bytes, emit
from exchange import parse, children, first, family_roles

GX = "http://gedcomx.org/"
TYPES = {
    "BIRT": "Birth",
    "DEAT": "Death",
    "BURI": "Burial",
    "CHR": "Christening",
    "BAPM": "Baptism",
    "RESI": "Residence",
    "OCCU": "Occupation",
    "MARR": "Marriage",
    "DIV": "Divorce",
    "IMMI": "Immigration",
    "EMIG": "Emigration",
}
REVERSE = {v: k for k, v in TYPES.items()}
SEX = {"M": "Male", "F": "Female", "U": "Unknown"}


def literal(n):
    return n["value"] + "".join(
        ("\n" if c["tag"] == "CONT" else "") + c["value"]
        for c in n["children"]
        if c["tag"] in ("CONC", "CONT")
    )


def ref(id):
    return {"resource": "#" + id}


def value(obj):
    return obj.get("original") or obj.get("value", "")


def citations(n, sources):
    out = []
    for r in children(n, "SOUR"):
        key = r["value"].strip("@")
        if not r["value"].startswith("@"):
            key = "Inline" + str(r["line"])
            while key in sources:
                key += "X"
            sources[key] = literal(r)
        item = {"description": "#" + key}
        if first(r, "PAGE"):
            item["qualifiers"] = [{"name": GX + "Page", "value": first(r, "PAGE")}]
        out.append(item)
    return out


def facts(n, sources):
    out = []
    for c in n["children"]:
        if c["tag"] not in TYPES:
            continue
        item = {"type": GX + TYPES[c["tag"]]}
        for tag, key in [("DATE", "date"), ("PLAC", "place")]:
            if first(c, tag):
                item[key] = {"original": first(c, tag)}
        if c["value"]:
            item["value"] = literal(c)
        refs = citations(c, sources)
        if refs:
            item["sources"] = refs
        out.append(item)
    return out


ARCHIVE = "https://github.com/Kanunnikoff/MoyRod/gedcom-source"


def from_nodes(nodes):
    guarded = family_roles(nodes)
    sources = {
        n["key"]: first(n, "TITL") or first(n, "ABBR") or n["key"]
        for n in nodes
        if n["tag"] == "SOUR" and n["key"]
    }
    people = []
    relations = []
    for n in nodes:
        if n["tag"] == "INDI":
            names = []
            for a in children(n, "NAME"):
                names.append(
                    {
                        "nameForms": [
                            {
                                "fullText": literal(a)
                                or " ".join(
                                    [first(a, "GIVN"), first(a, "SURN")]
                                ).strip()
                            }
                        ]
                    }
                )
            people.append(
                dict(
                    id=n["key"],
                    names=names,
                    gender={"type": GX + SEX.get(first(n, "SEX"), "Unknown")},
                    facts=facts(n, sources),
                    sources=citations(n, sources),
                )
            )
        if n["tag"] == "FAM":
            parents = [
                r["value"].strip("@")
                for r in n["children"]
                if r["tag"] in ("HUSB", "WIFE")
            ]
            if len(parents) > 2:
                raise ValueError("Неоднозначные роли супругов")
            if len(parents) == 2:
                relations.append(
                    dict(
                        type=GX + "Couple",
                        person1=ref(parents[0]),
                        person2=ref(parents[1]),
                        facts=facts(n, sources),
                        sources=citations(n, sources),
                    )
                )
            for c in children(n, "CHIL"):
                child = c["value"].strip("@")
                if (n["key"], child) in guarded or (None, child) in guarded:
                    continue
                for parent in parents:
                    relations.append(
                        dict(
                            type=GX + "ParentChild",
                            person1=ref(parent),
                            person2=ref(c["value"].strip("@")),
                            sources=citations(n, sources),
                        )
                    )
    return dict(
        persons=people,
        relationships=relations,
        sourceDescriptions=[
            {"id": k, "titles": [{"value": v}], "citations": [{"value": v}]}
            for k, v in sources.items()
        ],
    )


def local(r):
    x = r.get("resource", "")
    return x[1:] if x.startswith("#") else None


def validate(obj):
    ids = set()
    people = set()
    sources = set()
    for kind, seen in (("persons", people), ("sourceDescriptions", sources)):
        for item in obj.get(kind, []):
            k = item.get("id")
            if not isinstance(k, str) or not k or k in ids:
                raise ValueError("Нет идентификатора или повтор")
            ids.add(k)
            seen.add(k)
    if not people:
        raise ValueError("Нет людей")
    problems = []
    for rel in obj.get("relationships", []):
        x, y = [local(rel[k]) for k in ("person1", "person2")]
        if x not in people or y not in people or x == y:
            raise ValueError("Не разрешена ссылка на человека")
        if rel.get("type") not in (GX + "Couple", GX + "ParentChild"):
            problems.append("Неизвестный тип связи")
    for item in obj["persons"] + obj.get("relationships", []):
        for r in [item, *item.get("facts", [])]:
            if (
                r.get("type")
                and r is not item
                and r["type"].removeprefix(GX) not in REVERSE
            ):
                problems.append("Проверьте нестандартный факт")
            for src in r.get("sources", []):
                if src.get("description") not in {"#" + k for k in sources}:
                    problems.append("Источник вне файла или ссылка не разрешена")
    return sorted(set(problems))


def ged(obj):
    if validate(obj):
        raise ValueError("Сначала устраните замечания в отчёте")
    if ARCHIVE in obj:
        # Не смешиваем изменённые поля с прежним снимком. Повторно разбираем
        # источник как недоверенный ввод и сравниваем всю доступную проекцию.
        return restore(obj)
    people = obj["persons"]
    sources = obj.get("sourceDescriptions", [])
    ids = {
        item["id"]: f"@{prefix}{i}@"
        for prefix, rows in (("I", people), ("S", sources))
        for i, item in enumerate(rows, 1)
    }
    lines = ["0 HEAD", "1 GEDC", "2 VERS 7.0"]

    def add(l, tag, v):
        if not v:
            return
        for i, part in enumerate(str(v).replace("\r", "\n").split("\n")):
            if part.startswith("@") and tag not in {
                "HUSB",
                "WIFE",
                "CHIL",
                "FAMS",
                "FAMC",
                "SOUR",
            }:
                part = "@" + part
            lines.append(f"{l + bool(i)} {'CONT' if i else tag} {part}".rstrip())

    def cite(item, level):
        for s in item.get("sources", []):
            add(level, "SOUR", ids[s["description"][1:]])
            for q in s.get("qualifiers", []):
                if q.get("name") == GX + "Page":
                    add(level + 1, "PAGE", q["value"])

    def details(row):
        cite(row, 1)
        for f in row.get("facts", []):
            tag = REVERSE[f["type"].removeprefix(GX)]
            v = f.get("value", "")
            if v:
                add(1, tag, v)
            else:
                lines.append("1 " + tag)
            add(2, "DATE", value(f.get("date", {})))
            add(2, "PLAC", value(f.get("place", {})))
            cite(f, 2)

    groups = []
    members = {x["id"]: [] for x in people}
    for i, r in enumerate(obj.get("relationships", []), 1):
        fid = f"@F{i}@"
        a = local(r["person1"])
        b = local(r["person2"])
        pair = r["type"] == GX + "Couple"
        members[a].append(("FAMS", fid))
        members[b].append(("FAMS" if pair else "FAMC", fid))
        groups.append((fid, a, b, pair, r))
    for item in people:
        k = item["id"]
        lines.append(f"0 {ids[k]} INDI")
        for n in item.get("names", []):
            for f in n.get("nameForms", []):
                add(
                    1,
                    "NAME",
                    f.get("fullText")
                    or " ".join(str(p.get("value", "")) for p in f.get("parts", [])),
                )
        add(
            1,
            "SEX",
            {"Male": "M", "Female": "F"}.get(
                item.get("gender", {}).get("type", "").removeprefix(GX), "U"
            ),
        )
        details(item)
        for tag, id in members[k]:
            add(1, tag, id)
    roles = {p["id"]: p.get("gender", {}).get("type") for p in people}
    for fid, a, b, pair, row in groups:
        lines.append("0 " + fid + " FAM")
        # В паре GEDCOM X порядок участников не задаёт роли.
        if pair and (roles[a] == GX + "Female" or roles[b] == GX + "Male"):
            a, b = b, a
        add(1, "WIFE" if not pair and roles[a] == GX + "Female" else "HUSB", ids[a])
        add(1, "WIFE" if pair else "CHIL", ids[b])
        details(row)
    for s in sources:
        lines.append("0 " + ids[s["id"]] + " SOUR")
        add(1, "TITL", value((s.get("titles") or s.get("citations") or [{}])[0]))
    return "\n".join(lines + ["0 TRLR", ""])


def restore(obj):
    text = obj[ARCHIVE]["text"]
    if not isinstance(text, str):
        raise ValueError("Неверный исходник")
    nodes = parse(text.encode())
    if snapshot(text, nodes) != obj:
        raise ValueError(
            "Модель расходится с исходником. Отмените экспорт и сверьте правки"
        )
    return text


def snapshot(text, nodes):
    obj = from_nodes(nodes)
    obj[ARCHIVE] = {
        "text": text,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "reviewFamilies": sorted([fid or "*", who] for fid, who in family_roles(nodes)),
    }
    return obj


def review(raw, encoding="utf-8-sig"):
    text = raw.decode(encoding)
    is_x = text.lstrip().startswith("{")
    tree = json.loads(text) if is_x else parse(raw, encoding)
    obj = tree if is_x else snapshot(text, tree)
    if is_x and ARCHIVE in obj:
        restore(obj)
    return dict(
        sha256=hashlib.sha256(raw).hexdigest(),
        original=tree,
        model=obj,
        warnings=validate(obj),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    p.add_argument("--encoding", default="utf-8-sig")
    p.add_argument("--out", type=Path)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--inspect", action="store_true")
    g.add_argument("--to", choices=["x", "ged", "original"])
    a = p.parse_args()
    raw = read_bytes(a.file)
    report = review(raw, a.encoding)
    if a.inspect:
        emit(report, a.out)
        return
    if not a.out:
        p.error("Укажите новый файл --out")
    if a.to == "original":
        save(a.out, raw)
        return
    if report["warnings"]:
        p.error("Сначала изучите замечания --inspect")
    print(
        "Проверьте расширения, медиа и семейные роли по оригиналу. Обмен переносит основные поля.",
        file=sys.stderr,
    )
    if a.to == "ged":
        save(a.out, ged(report["model"]))
    else:
        emit(report["model"], a.out)


if __name__ == "__main__":
    main()
