"""Хронология судьбы и проверка версий по местным данным. Сеть не используется."""

import argparse
import json
from collections import defaultdict
from datetime import date
from itertools import combinations
from pathlib import Path

import awards
import captivity
import military
import repression
import tracing
import units
from chronology import parse_estimate
from evidence import require, valid_id
from geography import distance

MODULES = (military, awards, repression, captivity, tracing)
LABELS = {k: v for module in MODULES for k, v in module.LABELS.items()}
FIELDS = {k: v for module in MODULES for k, v in getattr(module, "FIELDS", {}).items()}
PRESENCE = set().union(*(m.PRESENCE for m in MODULES))
TERMS = json.loads(
    (Path(__file__).resolve().parents[1] / "assets/service-terms.json").read_text(
        encoding="utf8"
    )
)
COLUMNS = {
    "id",
    "person",
    "kind",
    "text",
    "at",
    "recorded",
    "period",
    "place",
    "fields",
    "refs",
    "category",
    "verify",
    "compare",
    "previous",
    "media",
    "match",
    "present",
}
LAYERS = ("Служба", "Награды", "Репрессии и имущество", "Плен и перемещения", "Розыск")
BURIAL = "Захоронения и памятники"


def layer(kind):
    if kind in military.GRAVES:
        return BURIAL
    return next(label for label, m in zip(LAYERS, MODULES) if kind in m.LABELS)


def span(row):
    return units.bounds(row["at"]) if row.get("at") else None


def personal(row):
    # Присутствие подтверждает конкретная персональная запись, а не одна лишь
    # категория источника. В частности, адрес части на конверте этого не доказывает.
    return row.get("present") is True


class Fates:
    def __init__(self, book):
        data = book.d.get("research", {})
        self.events = {}
        self.people = defaultdict(list)
        self.notes = []
        self.compare = []
        self.terms = defaultdict(list)
        self.formations = units.formations(book, data.get("formations", []))
        self.recommendations = defaultdict(list)
        self.last = {}
        for r in data.get("fates", []):
            self.validate(book, r)
            self.events[r["id"]] = r
            self.people[r["person"]].append(r)
        self.theories = tracing.theories(book, data.get("theories", []), self.events)
        for pid in self.theories:
            self.people.setdefault(pid, [])
        for pid, rows in self.people.items():
            rows.sort(key=lambda r: (span(r).first if span(r) else date.max, r["id"]))
            self.analyze(book, pid, rows)
        for a, b, explicit in tracing.pairs(self.events):
            pair = tracing.compare(a, b, book.audit.groups)
            # Несколько событий одного документа не являются его перепечатками.
            shared_copy = pair["common"] and set(a["refs"]) != set(b["refs"])
            if explicit or pair["same"] or pair["different"] or shared_copy:
                self.compare.append(pair)
        book.audit.warnings.extend(self.notes)

    def validate(self, book, r):
        k = r["id"]
        require(
            valid_id(k) and k not in self.events and set(r) <= COLUMNS,
            "Повтор, ошибка кода или неизвестное поле судьбы",
        )
        book.audit.fact(r)
        require(
            r["person"] in book.people and r["kind"] in LABELS and r["text"].strip(),
            "Проверьте участника, событие и описание",
        )
        require(
            all(
                isinstance(r.get(f, "—"), str) and r.get(f, "—").strip()
                for f in ("period", "at", "recorded", "verify")
            ),
            "Не оставляйте пустые поля события",
        )
        if "place" in r:
            require(r["place"] in book.study.places, "Неизвестное место судьбы")
        if "at" in r:
            span(r)
        if "recorded" in r:
            logged = units.bounds(r["recorded"])
            if span(r) and logged.last < span(r).first:
                self.notes.append(
                    f"{k} · документ составлен раньше события. Сверить даты и характер записи."
                )
        require(
            type(r.get("present", False)) is bool
            and (
                not personal(r) or r["category"] == "record" and r["kind"] in PRESENCE
            ),
            "Личное присутствие требует персонального документа о событии",
        )
        require(
            r["kind"] != "unit" or r["category"] == "context",
            "Путь части учитывается только как контекст",
        )
        fields = r.get("fields", {})
        require(
            isinstance(fields, dict)
            and set(fields) <= FIELDS.keys()
            and all(isinstance(v, str) and v.strip() for v in fields.values()),
            "Ошибка реквизитов документа",
        )
        require(isinstance(r.get("compare", []), list), "Нужен список кодов сравнения")
        if "media" in r:
            n = r["media"]
            require(
                type(n) is int
                and 0 <= n < len(book.d["media"])
                and set(book.d["media"][n]["refs"]) & set(r["refs"]),
                "Проверьте номер и источник иллюстрации",
            )
        if "posthumous" in fields:
            require(
                not personal(r) or fields["posthumous"] != "да",
                "Посмертное награждение не подтверждает присутствие",
            )

            require(
                fields["posthumous"] in {"да", "нет"}, "Уточните отметку о посмертности"
            )
        for field in ("unit", "mail", "ship", "hospital"):
            if field not in fields:
                continue
            choices = units.lookup(self.formations, field, fields[field], span(r))
            for unit in choices:
                self.terms[k].append(unit)
            if choices and (
                len(choices) > 1
                or not span(r)
                or any(
                    units.bounds(c["period"]).first > span(r).first
                    or units.bounds(c["period"]).last < span(r).last
                    for c in choices
                )
            ):
                self.notes.append(
                    f"{k} · уточнить дату и формирование для {fields[field]}"
                )
        if "match" in r:
            uid = r["match"]
            require(
                span(r) and uid in {u["id"] for u in self.terms[k]},
                "Нет соответствия номера на эту дату",
            )
            period = units.bounds(self.formations[uid]["period"])
            require(
                period.first <= span(r).first
                and period.last >= span(r).last
                and r.get("verify"),
                "Нужно обосновать выбор формирования на весь период",
            )

    def analyze(self, book, pid, rows):
        traces = [r for r in rows if personal(r)]
        self.last[pid] = tracing.last_traces(traces)
        person = book.people[pid]
        born = parse_estimate(person.get("born", ""))
        deaths = [
            span(r)
            for r in rows
            if r["kind"] == "death" and r["category"] == "record" and span(r)
        ]
        if person.get("died"):
            deaths.append(parse_estimate(person["died"]))
        death = min((d for d in deaths if d.last), key=lambda s: s.last, default=None)
        if death and any(s.first and s.first > death.last for s in deaths):
            self.notes.append(
                f"{pid} · расходятся даты смерти. Сверить первичные записи."
            )
        for row in rows:
            k = row["id"]
            if "previous" in row:
                old = self.events.get(row["previous"])
                military.path(row, old)
                require(
                    (personal(old) and personal(row))
                    or (
                        old["kind"] == row["kind"] == "unit"
                        and old.get("fields", {}).get("unit")
                        and old["fields"]["unit"] == row.get("fields", {}).get("unit")
                    ),
                    "Нельзя смешивать путь части и человека",
                )
            if note := awards.review(row, death):
                self.notes.append(f"{k} · {note}")
            if not span(row):
                continue
            if personal(row) and (
                (born.first and span(row).last < born.first)
                or (death and span(row).first > death.last)
            ):
                self.notes.append(
                    f"{pid} · {k} · личная запись за пределами жизни. Сверить тёзок и даты."
                )
            if row["kind"] == "reburial" and any(
                e["kind"] == "burial"
                and e["category"] == "record"
                and span(e)
                and span(e).first > span(row).last
                for e in rows
            ):
                self.notes.append(
                    f"{k} · перенос раньше первичного захоронения. Проверить акт и тёзок."
                )
            if row["kind"] == "missing" and any(
                span(t) and span(t).first > span(row).last for t in traces
            ):
                self.notes.append(
                    f"{pid} · {k} · есть более поздний личный след. Уточнить сводку потерь."
                )
            if row["kind"] in {"burial", "reburial"} and any(
                s.first and s.first > span(row).last for s in deaths
            ):
                self.notes.append(f"{k} · погребение раньше указанной смерти.")
        for a, b in combinations(traces, 2):
            if not (
                span(a)
                and span(b)
                and span(a).first == span(a).last == span(b).first == span(b).last
            ):
                continue
            if a.get("place") and b.get("place") and a["place"] != b["place"]:
                km = distance(*(book.study.places[e["place"]] for e in (a, b)))
                extra = "" if km is None else f" · {km} км по прямой"
                self.notes.append(
                    f"{pid} · {a['id']} и {b['id']} · два места в один день{extra}. Проверить возможность перемещения."
                )
        kinds = {r["kind"] for r in rows if r["category"] == "record"}
        steps = self.recommendations[pid]
        # Без явной области приостановки безопасно показывать только шаги,
        # которые исследователь сам оставил активными для этого человека.
        paused = {
            t.get("scope", "all") for t in self.theories[pid] if t["state"] == "paused"
        }
        if "all" in paused:
            steps.extend(t["next"] for t in self.theories[pid] if t["state"] == "open")
            return
        if "repression" not in paused:
            steps.extend(repression.next_steps(kinds))
        if "captivity" not in paused:
            steps.extend(captivity.next_steps(kinds))
        if "missing" in kinds and "missing" not in paused:
            steps.append(
                "Сопоставить донесение, подворный опрос, письма и госпитальные книги."
            )
        if kinds & military.GRAVES and "graves" not in paused:
            steps.append(
                "Сверить первичную схему могилы, акт переноса и современный паспорт захоронения."
            )
        if "nomination" in kinds and "award" not in kinds and "awards" not in paused:
            steps.append("Найти приказ о награждении и проверить фактическое решение.")
        if "unit" in {r["kind"] for r in rows} and "service" not in paused:
            steps.append("Сверить строевые приказы и выбытие на день операции.")
        steps.extend(r["next"] for r in self.theories[pid] if r["state"] == "open")

    def report(self, book):
        return {
            pid: {
                "events": [r["id"] for r in rows],
                "last": self.last[pid],
                "search": captivity.variants(
                    [book.people[pid]["name"]]
                    + [v for v in [book.people[pid].get("married")] if v]
                    + [
                        r["fields"][k]
                        for r in rows
                        for k in ("name", "maiden")
                        if k in r.get("fields", {})
                    ],
                    book.people[pid].get("born"),
                ),
                "next": self.recommendations[pid],
                "paused": [
                    r["title"] for r in self.theories[pid] if r["state"] == "paused"
                ],
            }
            for pid, rows in self.people.items()
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--term", help="Сокращение или термин")
    mode.add_argument("--project", type=Path, help="Папка исследования")
    args = parser.parse_args()
    if args.term:
        print(TERMS.get(units.key(args.term), "Нет в словаре. Сверить оригинал."))
    else:
        from book import read_project
        from workspace import DRAFT, safe

        folder = args.project.resolve()
        book, _ = read_project(folder, safe(folder, DRAFT).exists())
        study = book.fates
        print(
            json.dumps(
                {
                    "people": study.report(book),
                    "correspondences": study.terms,
                    "compare": study.compare,
                    "warnings": study.notes,
                },
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as error:
        raise SystemExit(str(error)) from None
