"""Один проход по одному источнику с сохранением границ предыдущего поиска."""

import argparse, hashlib, json
from pathlib import Path
import gazetteer, lookup, watch, strategy
from book import read_project
from deskio import read_bytes, load, emit
from workspace import locked

FORMAT = "MoyRod/mission-1"
EXTENSIONS = {".txt", ".htm", ".html", ".csv", ".json"}


def fingerprint(book):
    # Изменения в переписке тоже могут закрыть вопрос или изменить приоритет.
    return hashlib.sha256(
        json.dumps([book.d, book.registry], ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def index(book):
    for k, row in book.people.items():
        facts = " · ".join(
            [str(row.get(x) or "") for x in ("born", "died")]
            + [f.get("text", "") for f in row.get("facts", [])]
        )
        yield ["Люди", k + " · " + row["name"], facts, k]
    for k, row in book.sources.items():
        yield ["Источники", k + " · " + row["title"], row.get("locator", ""), None]
    for key, name in (("entries", "Записи"), ("log", "Проверки")):
        for row in book.d.get(key, []):
            yield [
                name,
                row.get("title", ""),
                " ".join(
                    [row.get("text", ""), row.get("next", ""), *row.get("refs", [])]
                ),
                None,
            ]
    for row in book.registry:
        # В указатель не переносятся письма, адреса и технические реквизиты.
        yield [
            "Переписка",
            row.get("request_id", "") + " · " + row.get("institution", ""),
            " · ".join(row.get(k) or "" for k in ("question", "status")),
            None,
        ]


def home_index(book):
    return json.dumps(list(index(book)), ensure_ascii=False).replace("<", r"\u003c")


def start(book, config, plan=None, minutes=60):
    year, place = config["year"], config["place"]
    names = config["names"]
    if not isinstance(names, list) or not all(
        isinstance(x, str) and lookup.fold(x) for x in names
    ):
        raise ValueError("Проверьте имена")
    variants = [lookup.fold(v) for v in names or [place]]
    local = [
        {"section": kind, "label": title, "id": pid}
        for kind, title, body, pid in index(book)
        if any(v in lookup.fold(title + " " + body) for v in variants)
    ]
    agenda = strategy.evaluate(book, plan, minutes)
    return {
        "format": FORMAT,
        "project": fingerprint(book),
        "config": config,
        "local": local,
        "archives": gazetteer.search(
            place, year, config["event"], book.study.places.values()
        ),
        "agenda": agenda,
        "routes": lookup.routes(
            names, place, config.get("unit", ""), config.get("dgs", "")
        ),
        "scans": [],
        "next": "Сверить план и переписку. Выбрать один бесплатный источник.",
    }


def resume(book, report):
    if report.get("format") != FORMAT or report.get("project") != fingerprint(book):
        raise ValueError("Другая редакция проекта. Составьте новый план.")
    if not isinstance(report.get("scans"), list):
        raise ValueError("Проверьте журнал")
    return report


def inspect(report, raw, label, ext, encoding="utf-8-sig"):
    if ext not in EXTENSIONS:
        raise ValueError("Поддерживаются только текстовые выгрузки")
    key = hashlib.sha256(raw).hexdigest()
    if any(r["sha256"] == key for r in report["scans"]):
        report["next"] = "Такое содержимое уже проверяли. Сверьте происхождение копии."
        return
    cfg = report["config"]
    result = lookup.scan(
        raw, ext, cfg["names"], cfg["place"], cfg.get("unit", ""), encoding
    )
    result.update(file=label, encoding=encoding)
    report["scans"].append(result)
    if not result["count"]:
        report["next"] = "Нет читаемых фрагментов. Уточните формат и доступ."
    elif result["hits"]:
        report["next"] = "Сверьте строки с оригиналом и зафиксируйте границы просмотра."
    else:
        report["next"] = (
            "В этих фрагментах совпадений нет. Проверьте варианты имени и пропуски."
        )


def online_catalog(report, code, loader=None):
    cfg = report["config"]
    term = f"{cfg['place']} {cfg['year']}"
    address = watch.endpoint(code, term, 1)
    rows, total = watch.normalize(code, (loader or watch.fetch)(address))
    if total and not rows:
        raise ValueError("Пустая страница при непустой выдаче")
    raw = json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()
    key = hashlib.sha256(raw).hexdigest()
    if any(x["sha256"] == key and x.get("catalog") == code for x in report["scans"]):
        report["next"] = "Эту выдачу уже проверяли."
        return
    report["scans"].append(
        {
            "file": address,
            "catalog": code,
            "sha256": key,
            "state": "index",
            "count": len(rows),
            "total": total,
            "hits": [
                {
                    "row": i,
                    "title": r.get("title"),
                    "url": r.get("url"),
                    "status": "candidate",
                }
                for i, r in enumerate(rows, 1)
            ],
        }
    )
    report["next"] = (
        "Изучите издания по одному. Выдача каталога не подтверждает родства."
    )


SELECTORS = {
    "fs": "[data-testid=record-row], [data-testid=search-result], .search-result",
    "vgd": ".postbody, .post-message, .post_content, [id^=post_message]",
    "ww1": ".search-results__item, .result-item",
    "ww2": ".search-result-item, .search-results__item",
    "obd": ".resultRow, .data-row",
}


def visible_rows(tab, code):
    # Резервная таблица применяется отдельно, чтобы одна строка не вошла дважды.
    for group in [SELECTORS[code], "tr, [role=row]"]:
        rows = tab.locator(f":is({group}):visible").all_inner_texts()
        if any(r.strip() for r in rows):
            return rows
    raise ValueError("Строки не распознаны. Проверьте выдачу или загрузите выписку")


def record_batch(report, code, variant, page, rows, series):
    if variant < 1 or page < 1:
        raise ValueError("Нумерация начинается с единицы")
    before = len(report["scans"])
    scan_rows(report, code, rows)
    if before == len(report["scans"]):
        return False
    scan = report["scans"][-1]
    scan.update(source=code, variant=variant, page=page, series=series)
    return True


def records_page(
    report,
    code,
    executable=None,
    *,
    variant=1,
    pages=1,
    series="index",
    checkpoint=None,
):
    """Человек сверяет условия выдачи и управляет переходами в том же окне."""
    from playwright.sync_api import sync_playwright, Error
    from urllib.parse import urlsplit

    if not 1 <= pages <= 20 or not 1 <= variant <= max(
        1, len(report["config"]["names"])
    ):
        raise ValueError("Проверьте вариант и число страниц (1–20)")
    cfg = report["config"]
    options = lookup.routes(
        cfg["names"], cfg["place"], cfg.get("unit", ""), cfg.get("dgs", ""), code
    )
    if variant > len(options) or (code == "ww2" and not cfg["names"]):
        raise ValueError("Проверьте запрос")
    # URL создаётся заново. В сохранённом отчёте не доверяем ни адресам,
    # ни присланным сайтом ссылкам на следующую страницу.
    url = options[variant - 1]["url"]
    n = 1 + max(
        (
            r["page"]
            for r in report["scans"]
            if (r.get("source"), r.get("variant"), r.get("series"))
            == (code, variant, series)
        ),
        default=0,
    )
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=False, executable_path=executable)
            tab = browser.new_page(accept_downloads=False)
            response = tab.goto(url, wait_until="domcontentloaded", timeout=45000)
            if not response or response.status >= 400:
                raise ValueError("Доступ не подтверждён")
            for page in range(n, n + pages):
                print(
                    options[variant - 1]["query"],
                    series,
                    "· откройте страницу",
                    page,
                    "и проверьте условия. ДА — разобрать видимые строки, Enter — закончить.",
                )
                if input().strip() != "ДА":
                    break
                host = urlsplit(tab.url)
                if host.scheme != "https" or host.netloc != urlsplit(url).netloc:
                    raise ValueError("Сайт сменился")
                if not record_batch(
                    report, code, variant, page, visible_rows(tab, code), series
                ):
                    break
                print(
                    "Строк",
                    report["scans"][-1]["count"],
                    "кандидатов",
                    len(report["scans"][-1]["hits"]),
                )
                if checkpoint:
                    # Каждая принятая страница восстанавливается отдельно даже при сбое следующей.
                    emit(report, Path(str(checkpoint) + f".{page}.json"))
            browser.close()
    except (Error, EOFError) as exc:
        raise ValueError(
            "Просмотр прерван. Используйте последний снимок журнала."
        ) from exc


def scan_rows(report, code, rows):
    cleaned = [" ".join(r.split()) for r in rows if r.strip()]
    if not cleaned:
        raise ValueError("Структура выдачи не распознана. Сверьте страницу вручную.")
    # Во многих указателях место отсутствует в краткой строке.
    # Отбор по фамилии оставляет такие варианты для ручной проверки.
    cfg = report["config"]
    raw = "\n".join(cleaned).encode()
    result = lookup.scan(
        raw, ".txt", cfg["names"], "" if cfg["names"] else cfg["place"]
    )
    if any(r["sha256"] == result["sha256"] for r in report["scans"]):
        report["next"] = "Строки этой страницы уже проверялись."
        return
    result.update(file=lookup.SITES[code], state="index")
    report["scans"].append(result)
    report["next"] = (
        "Проверьте номера строк выдачи, чей это документ, страницу и оригинал. Поиск ограничен видимой выборкой."
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--place")
    p.add_argument("--year", type=int)
    p.add_argument("--event", choices=gazetteer.KINDS)
    p.add_argument("--name", action="append")
    for key in ("unit", "dgs", "question", "out", "encoding"):
        p.add_argument("--" + key)
    p.add_argument("--plan", type=Path)
    p.add_argument("--minutes", type=int, default=60)
    p.add_argument("--resume", type=Path)
    p.add_argument("--online", action="store_true")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--file", type=Path)
    g.add_argument("--catalog", choices=["ia", "loc"])
    g.add_argument("--vgd")
    g.add_argument("--browser-source", choices=list(SELECTORS))
    p.add_argument("--browser")
    p.add_argument("--variant", type=int, default=1)
    p.add_argument("--pages", type=int, default=1)
    p.add_argument(
        "--series",
        choices=["index", "losses", "captivity", "awards", "hospital", "film", "topic"],
        default="index",
    )
    a = p.parse_args()
    if bool(a.catalog or a.vgd or a.browser_source) != a.online:
        p.error("Для сети укажите источник и --online вместе")
    if a.online and not a.resume:
        p.error("Сначала сохраните и покажите план")
    if a.out and Path(a.out).exists():
        p.error("Укажите новый файл")
    with locked(a.folder):
        book, _ = read_project(a.folder)
        if a.resume:
            if any([a.name, a.year, a.event, a.place, a.plan, a.unit, a.dgs]):
                p.error("Для изменения условий нужен новый план")
            report = resume(book, load(a.resume))
        else:
            if not a.place or not a.year:
                p.error("Нужны --place и --year")
            cfg = {
                "names": a.name or [],
                "year": a.year,
                "event": a.event or "birth",
                "place": a.place,
                "unit": a.unit or "",
                "dgs": a.dgs or "",
            }
            report = start(book, cfg, load(a.plan) if a.plan else None, a.minutes)
    if a.question:
        if report.get("question") and a.question != report["question"]:
            p.error("Для смены вопроса нужен новый план")
        report["question"] = a.question
    if report.get("question") and not any(
        row["id"] == report["question"] for row in report["agenda"]["queue"]
    ):
        p.error("Нет доступной проверки для этого вопроса")
    if a.file:
        raw = read_bytes(a.file)
        ext = a.file.suffix.lower()
        enc = a.encoding or (
            "cp1251"
            if ext in (".html", ".htm") and b"windows-1251" in raw[:4096].lower()
            else "utf-8-sig"
        )
        inspect(report, raw, a.file.name, ext, enc)
    if a.online:
        try:
            if a.browser_source:
                records_page(
                    report,
                    a.browser_source,
                    a.browser,
                    variant=a.variant,
                    pages=a.pages,
                    series=a.series,
                    checkpoint=a.out,
                )
            elif a.vgd:
                raw, enc = lookup.page(a.vgd)
                inspect(report, raw, a.vgd, ".html", enc)
            else:
                online_catalog(report, a.catalog)
        except (ValueError, OSError, KeyError) as e:
            p.error(f"Выдача не проверена. {e}")
    emit(report, a.out)


if __name__ == "__main__":
    main()
