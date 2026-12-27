"""Повторяемый поиск по каталогам. Внешний запрос только с явным разрешением."""

import argparse
import csv
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from book import text
from evidence import require
from names import fold
from plates import read
from workspace import locked

LIMIT = 4 * 1024 * 1024
PAGE = 50


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def endpoint(provider, term, page):
    text(term)
    require(len(term) <= 180 and 1 <= page <= 10, "Проверьте запрос и страницу")
    if provider == "ia":
        args = {
            "q": "(" + term + ") AND mediatype:texts",
            "fl[]": [
                "identifier",
                "title",
                "date",
                "publicdate",
                "updatedate",
                "format",
            ],
            "sort[]": "publicdate desc",
            "rows": PAGE,
            "page": page,
            "output": "json",
        }
        return "https://archive.org/advancedsearch.php?" + urlencode(args, doseq=True)
    require(provider == "loc", "Неизвестный каталог")
    return "https://www.loc.gov/search/?" + urlencode(
        {"fo": "json", "q": term, "sp": page, "c": PAGE}
    )


def fetch(url):
    request = Request(
        url,
        headers={
            "User-Agent": "MoyRod/1 (archival metadata)",
            "Accept": "application/json",
        },
    )
    with build_opener(NoRedirect()).open(request, timeout=25) as response:
        raw = response.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "Слишком большой ответ")
        return json.loads(raw)


def normalize(provider, payload):
    if provider == "ia":
        info = payload["response"]
        rows = info["docs"]
        total = int(info["numFound"])
    else:
        rows = payload["results"]
        total = int(payload["pagination"]["of"])
    require(isinstance(rows, list) and total >= len(rows), "Проверьте структуру выдачи")
    items = []
    for row in rows:
        key = row["identifier" if provider == "ia" else "id"]
        url = (
            "https://archive.org/details/" + quote(key, safe="")
            if provider == "ia"
            else row.get("url", key)
        )
        items.append(
            {
                "id": key,
                "title": row["title"],
                "url": url,
                "date": row.get("date"),
                "published": row.get("publicdate"),
                "updated": row.get("updatedate"),
                "formats": row.get("format", row.get("online_format", [])),
                "digital": row.get("digitized"),
            }
        )
    return items, total


def local(path, term):
    # Поддерживаем обезличенные выгрузки местных описей без обращения к сайту.
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(
            {"id", "title"} <= set(reader.fieldnames or []), "Нужны колонки id и title"
        )
        return [
            r
            for r in reader
            if all(word in fold(" ".join(r.values())) for word in fold(term).split())
        ]


def check(folder, provider, term, pages=1, file=None, online=False, loader=fetch):
    require(
        term.strip() and 1 <= pages <= 10,
        "Укажите поисковую строку и от 1 до 10 страниц",
    )
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    urls = (
        []
        if provider == "local"
        else [endpoint(provider, term, i) for i in range(1, pages + 1)]
    )
    config = {"provider": provider, "term": term, "pages": pages}
    if urls and not online:
        return {"preview": urls, "saved": False}
    with locked(folder):
        history = sorted(folder.glob("catalog-*.json"))
        previous = read(history[-1]) if history else {}
        require(
            not history or previous["config"] == config,
            "Другой поиск. Выберите отдельный каталог",
        )
        records = {}
        counts = []
        if provider == "local":
            require(
                file and pages == 1, "Для локальной описи нужны CSV и одна страница"
            )
            items = local(file, term)
            counts = [len(items)]
        else:
            items = []
            for i, url in enumerate(urls):
                if i:
                    time.sleep(3)
                rows, total = normalize(provider, loader(url))
                require(rows or not total, "Пустая страница при ненулевой выдаче")
                items.extend(rows)
                counts.append(total)
                if not rows or len(items) >= total or len(rows) < PAGE:
                    break
        for row in items:
            key = row["id"]
            require(
                isinstance(key, str)
                and key.strip()
                and row["title"]
                and key not in records,
                "Пустая строка или повтор кода. Проверьте сдвиг страниц",
            )
            records[key] = row
        old = previous.get("records", {})
        # Изменившееся окно результатов не доказывает удаления документа.
        report = {
            "baseline": not history,
            "found": counts[-1],
            "checked": len(records),
            "partial": len(set(counts)) > 1 or len(records) != counts[-1],
            "new": [r for k, r in records.items() if k not in old] if history else [],
            "changed": [
                {"id": k, "before": old[k], "after": r}
                for k, r in records.items()
                if k in old and old[k] != r
            ],
            "outside": [k for k in old if k not in records],
        }
        now = datetime.now(timezone.utc)  # noqa: UP017 — совместимость с Python 3.10
        path = folder / now.strftime("catalog-%Y%m%dT%H%M%S%fZ.json")
        # Публикуем целую серию только после проверки всех страниц.
        from plates import write

        require(not path.exists(), "Конфликт времени снимка")
        write(
            path,
            {
                "config": config,
                "at": now.isoformat(),
                "records": records,
                "report": report,
            },
        )
        return {
            **report,
            "file": str(path),
            "first_page": list(records.values())[:PAGE] if not history else [],
        }


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("provider", choices=["local", "loc", "ia"])
    cli.add_argument("term")
    cli.add_argument("--pages", type=int, default=1)
    cli.add_argument("--csv", type=Path)
    cli.add_argument("--online", action="store_true")
    a = cli.parse_args()
    try:
        print(
            json.dumps(
                check(a.folder, a.provider, a.term, a.pages, a.csv, a.online),
                ensure_ascii=False,
                indent=2,
            )
        )
    except (ValueError, KeyError, TypeError, OSError, AttributeError, csv.Error) as e:
        cli.error("Проверка не завершена. Предыдущий снимок сохранён. " + str(e))


if __name__ == "__main__":
    main()
