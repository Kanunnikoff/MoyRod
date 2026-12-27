"""Проверка полного пути на временной семье. Рабочая папка не нужна."""

import argparse
from contextlib import redirect_stdout
from pathlib import Path
import hashlib, io, json, tempfile
import book, budget, international, matches, mission, parish, proofdesk, transfer
from population_export import gedcom
from deskio import emit, load
from evidence import require


def inspect_project(folder):
    family, _ = book.read_project(folder)
    return {
        "people": len(family.people),
        "sources": len(family.sources),
        "requests": len(family.registry),
        "links": len(family.d["links"]),
        "materials": len(family.d["media"]),
        "fingerprint": mission.fingerprint(family),
    }


def original_files(folder):
    # Любая потеря или изменение уже существующей записи прерывает проверку.
    return {
        p.relative_to(folder): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


def check(browser=None):
    with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
        folder = Path(tmp) / "Вымышленная семья"
        parish.demo(folder)
        before = inspect_project(folder)
        original = original_files(folder)
        family, _ = book.read_project(folder)
        cfg = dict(place="Примерово", year=1901, names=["Образцов"], event="birth")
        run = mission.start(family, cfg)
        for _ in range(2):
            mission.inspect(
                run,
                "Образцова Примерово\nОбразцовский Примерово".encode(),
                "demo.txt",
                ".txt",
            )
            run = mission.resume(family, json.loads(json.dumps(run)))
        require(
            len(run["scans"]) == 1 and len(run["scans"][0]["hits"]) == 1,
            "Ошибка повторного поиска",
        )
        source = gedcom(family, load(folder / "selection.json"))
        report = transfer.review(source.encode())
        require(
            transfer.ged(json.loads(json.dumps(report["model"]))) == source,
            "Потеря данных GEDCOM",
        )
        cards = proofdesk.packet(family)
        require(len(cards["cards"]) == before["links"] > 0, "Ошибка сверки связей")
        for lang in international.LANG:
            require(
                f'lang="{lang}"' in international.desk(family, lang)
                and f'lang="{lang}"' in proofdesk.render(cards, lang),
                "Неверный язык",
            )
        pending = budget.evaluate(
            dict(budget.EXAMPLE, pending=["Q2"]),
            [],
            {"Q1": {"status": "предложена платная работа"}},
        )
        require(
            pending["reasons"] and not pending["charges_authorized"],
            "Проверьте запрет на оплату",
        )
        require(
            matches.compare(matches.EXAMPLE)["status"] == "hypothesis",
            "Вывод о родстве без документов",
        )
        output = {}
        if browser:
            book.build(folder, browser)
            for name in ("book.htm", "book.pdf", "index.htm"):
                data = (folder / name).read_bytes()
                require(
                    data and (name != "book.pdf" or data.startswith(b"%PDF-")),
                    "Неверный выпуск книги",
                )
                output[name] = len(data)
        after = original_files(folder)
        require(
            original.items() <= after.items() and before == inspect_project(folder),
            "Проверка изменила учебные материалы",
        )
        return {
            "sample": before,
            "preserved": len(original),
            "formats": output,
            "languages": list(international.LANG),
            "search_hits": 1,
            "gedcom": "ok",
            "payments": False,
        }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--browser")
    p.add_argument("--out")
    a = p.parse_args()
    emit(check(a.browser), a.out)


if __name__ == "__main__":
    main()
