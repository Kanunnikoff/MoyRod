"""Различаем описание, наличие копии, доступность и фактический просмотр."""

import json
from pathlib import Path

from evidence import require, valid_id
from geography import active, period_check, year
from names import fold

RULES = json.loads(
    (Path(__file__).resolve().parents[1] / "assets/search.json").read_text(
        encoding="utf8"
    )
)
ACCESS = {
    "unknown": "Доступ не выяснен",
    "free": "Бесплатно",
    "account": "После входа",
    "room": "Читальный зал",
    "fee": "Платно",
    "closed": "Закрыто",
}
IMAGES = {
    "yes": "Снимки есть",
    "no": "Снимков в этом каталоге нет",
    "unknown": "Оцифровка не выяснена",
}
PRIORITY = {"high": "Высокий", "medium": "Средний", "low": "Низкий"}
OPEN = ("free", "account")


def guide(when, kind, estate=""):
    era = next(
        (t for a, b, t in RULES["eras"] if a <= when <= b),
        "Проверить местную систему учёта и архивы территории.",
    )
    return {
        "era": era,
        "estate": RULES["estates"].get(
            estate, "Уточнить сословие и местные учреждения."
        ),
        "alternatives": RULES["alternatives"].get(
            kind,
            [
                [
                    "Смежные годы и фонды правопреемников",
                    "Сверить прямые и косвенные свидетельства.",
                ]
            ],
        ),
    }


def signature(row):
    return f"Ф. {row['fund']}, оп. {row['inventory']}, д. {row['case']}"


def copies(row):
    return [row, *row.get("copies", [])]


def remote_access(row):
    # У копии могут быть другие условия, чем у основного экземпляра.
    # Учитываем лишь действительно открытые снимки, предпочитая доступ без входа.
    access = {
        r["access"]
        for r in copies(row)
        if r["images"] == "yes" and r.get("opened") is True
    }
    return next((kind for kind in OPEN if kind in access), None)


def available(row):
    return remote_access(row) is not None


def archives(study, key, when, kind, faith=""):
    return sorted(
        [
            a
            for a in study.raw.get("repositories", [])
            if key in a["places"]
            and active(a, when)
            and (not a.get("kinds") or kind in a["kinds"])
            and (not faith or not a.get("faith") or fold(a["faith"]) == fold(faith))
        ],
        key=lambda a: list(PRIORITY).index(a["priority"]),
    )


def relevant(study, key, when, kind, faith=""):
    selected = {a["id"] for a in archives(study, key, when, kind, faith)}
    return [
        h
        for h in study.raw.get("holdings", [])
        if key in h["places"]
        and when in h["years"]
        and kind in h["kinds"]
        and h["repository"] in selected
        and (not faith or not h.get("faith") or fold(h["faith"]) == fold(faith))
    ]


def verify(study):
    repos = {}
    for a in study.raw.get("repositories", []):
        period_check(a)
        require(
            valid_id(a["id"])
            and a["id"] not in repos
            and a["priority"] in PRIORITY
            and a["access"] in ACCESS,
            "Проверьте архив и приоритет",
        )
        require(
            a["places"] and set(a["places"]) <= study.places.keys(),
            "Укажите места хранилища",
        )
        require(
            isinstance(a.get("fonds", []), list)
            and isinstance(a.get("kinds", []), list),
            "Фонды и виды документов должны быть списками",
        )
        for k in ("name", "why", "expected", "next"):
            study.clean(a[k])
        repos[a["id"]] = a
    study.repositories = repos
    used = set()
    cells = {}
    for h in study.raw.get("holdings", []):
        for k in ("title", "fund", "inventory", "case"):
            study.clean(h[k])
        require(
            h["repository"] in repos and h["years"] and h["kinds"] and h["places"],
            "Проверьте описание дела",
        )
        repo = repos[h["repository"]]
        require(
            all(isinstance(h[k], list) for k in ("places", "years", "kinds"))
            and isinstance(h.get("former", []), list),
            "Для дела нужны списки мест, лет, видов и прежних шифров",
        )
        require(
            set(h["places"]) <= set(repo["places"])
            and all(active(repo, year(y)) for y in h["years"]),
            "Дело выходит за пределы описания архива",
        )
        require(
            isinstance(h.get("request_sources", []), list),
            "Храните ссылки на обращения списком",
        )
        require(
            not repo.get("kinds") or set(h["kinds"]) <= set(repo["kinds"]),
            "Раздел дела не входит в указанный перечень",
        )
        identity = (h["repository"], signature(h))
        require(identity not in used, "Повтор дела. Объедините копии")
        used.add(identity)
        for copy in copies(h):
            study.book.audit.groups(copy)
            require(
                copy["images"] in IMAGES and copy["access"] in ACCESS,
                "Уточните наличие изображений и способ доступа",
            )
            require(
                type(copy.get("opened", False)) is bool
                and (not copy.get("opened") or copy["images"] == "yes"),
                "Просмотр возможен только для найденных снимков",
            )
            if copy is not h:
                study.clean(copy["name"])
        # Задаются только явно описанные годы, пробелы между ними не заполняем.
        for key in h["places"]:
            for y in h["years"]:
                for kind in h["kinds"]:
                    cells.setdefault((key, y, kind), []).append(h)
    for (site, y, kind), sources in cells.items():
        old, info = study.matrix[site].get((y, kind), ("unknown", {}))
        if old in {"read", "partial"}:
            continue
        refs = list(
            dict.fromkeys(ref for h in sources for c in copies(h) for ref in c["refs"])
        )
        state = "available" if any(map(available, sources)) else "listed"
        if old == "lost":
            state = "disputed"
            refs = list(dict.fromkeys([*info["refs"], *refs]))
        elif old == "blocked" and state == "listed":
            continue
        scope = " · ".join(signature(h) for h in sources)
        study.matrix[site][y, kind] = (state, {"refs": refs, "scope": scope})
    for t in [
        *study.raw.get("targets", []),
        *(e["search"] for e in study.raw.get("events", []) if "search" in e),
    ]:
        require(
            isinstance(t, dict)
            and isinstance(t.get("requests", []), list)
            and isinstance(t.get("request_sources", []), list),
            "Проверьте списки обращений и источников",
        )
        require(
            type(t.get("free_checked", False)) is bool,
            "Неясно, пройдены ли бесплатные источники",
        )
        year(t["year"])
        study.clean(t["kind"])
    for t in study.raw.get("targets", []):
        year(t["year"])
        require(
            t["place"] in study.places and t["person"] in study.people,
            "Уточните цель поиска",
        )
        study.clean(t["kind"])
        require(
            t.get("status", "active") in {"active", "done", "paused"},
            "Проверьте состояние поиска",
        )


def queries(site, when, kind, titles, groups, found, archives_list):
    # В запросы включаем только сведения о месте и документе.
    variants = list(dict.fromkeys(titles + [r["name"] for r in groups]))
    region = [r.get("district", "") for r in site.get("history", []) if active(r, when)]
    context = " ".join(dict.fromkeys(region))
    strings = [f'"{v}" {context} {kind} {when}'.strip() for v in variants]
    searches = [
        f'"{site["name"]}" {context} {when} {what}'
        for what in (
            "список населённых мест",
            "карта",
            "приход епархия",
            "архив путеводитель фонд",
        )
    ]
    for row in found:
        name = archives_list[row["repository"]]["name"]
        strings.extend(
            [
                name + " " + signature(row),
                f"{name} {row['fund']}-{row['inventory']}-{row['case']}",
                row["title"] + " " + str(when),
            ]
        )
        strings.extend(name + " " + s for s in row.get("former", []))
    return {
        "local": searches,
        "copies": {
            label: [f"{pattern} {s}" for s in dict.fromkeys(strings)]
            for label, pattern in RULES["catalogues"]
        },
    }
