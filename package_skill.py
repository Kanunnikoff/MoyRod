"""Сборка переносимых вариантов только из явно перечисленных файлов."""

import re
import json
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
NAME = "moyrod"
SOURCE = ROOT / "skills" / NAME
GUIDES = [
    "profiles",
    "quality",
    "course",
    "mission",
    "firststeps",
    "international",
    "proofdesk",
    "budget",
    "matches",
    "trials",
    "transfer",
    "gazetteer",
    "lookup",
    "paths",
    "practice",
    "studio",
    "pressbook",
    "collaborate",
    "languages",
    "ancestry",
    "watch",
    "strategy",
    "exchange",
    "intake",
    "evidence",
    "sources",
    "teachers",
    "service",
    "tracing",
    "fates",
    "regions",
    "letters",
    "templates",
    "office",
    "church",
    "parish",
    "mobility",
    "migration",
    "estates",
    "economy",
    "population",
    "revisions",
    "oral",
    "photos",
    "memory",
    "press",
    "livelihood",
    "book",
    "reliability",
    "analysis",
    "reading",
    "paleography",
    "geography",
    "inventories",
]
FILES = [
    "assets/earth.dat",
    "assets/profiles.js",
    "assets/profiles.css",
    "scripts/profiles.py",
    "scripts/landscape.py",
    "scripts/quality.py",
    "assets/local.json",
    "scripts/mission.py",
    "scripts/firststeps.py",
    "assets/welcome.json",
    "scripts/international.py",
    "assets/proofs.htm",
    "scripts/proofdesk.py",
    "scripts/budget.py",
    "scripts/matches.py",
    "assets/trials.json",
    "scripts/trials.py",
    "scripts/transfer.py",
    "assets/guide-links.json",
    "scripts/gazetteer.py",
    "scripts/deskio.py",
    "scripts/lookup.py",
    "scripts/studio.py",
    "assets/studio.htm",
    "scripts/pressbook.py",
    "scripts/collaborate.py",
    "scripts/languages.py",
    "assets/parallel.json",
    "scripts/ancestry.py",
    "scripts/watch.py",
    "scripts/strategy.py",
    "scripts/exchange.py",
    "SKILL.md",
    "agents/openai.yaml",
    "assets/layout.htm",
    "assets/oak.png",
    "assets/CREDITS.md",
    "assets/note.png",
    "assets/example.json",
    "assets/name-variants.json",
    "assets/service-terms.json",
    "assets/memorial.js",
    "assets/memorial.css",
    "scripts/military.py",
    "scripts/units.py",
    "scripts/awards.py",
    "scripts/repression.py",
    "scripts/captivity.py",
    "scripts/tracing.py",
    "scripts/fates.py",
    "scripts/memorial.py",
    "assets/atlas.js",
    "assets/atlas.css",
    "assets/search.json",
    "assets/letters.json",
    "assets/interviews.json",
    "assets/parish-sources.json",
    "assets/parish-example.json",
    "assets/menology.json",
    "assets/parish.css",
    "assets/parish.js",
    "scripts/parish.py",
    "scripts/parish_analysis.py",
    "scripts/parish_data.py",
    "scripts/parish_export.py",
    "scripts/parish_chapter.py",
    "scripts/menology.py",
    "assets/abroad.json",
    "assets/crossings.json",
    "assets/journey-example.json",
    "assets/roads.css",
    "assets/roads.js",
    "scripts/migration.py",
    "scripts/journeys.py",
    "scripts/borders.py",
    "scripts/geo_export.py",
    "scripts/roads.py",
    "assets/economy-guide.json",
    "assets/estate-example.json",
    "assets/economy.css",
    "assets/economy.js",
    "scripts/economy.py",
    "scripts/property_history.py",
    "scripts/estate_chapter.py",
    "scripts/old_measures.py",
    "assets/village.json",
    "assets/revisions.json",
    "assets/village.css",
    "assets/village.js",
    "scripts/settlement.py",
    "scripts/population.py",
    "scripts/population_export.py",
    "scripts/generations.py",
    "assets/memories-example.json",
    "assets/school.png",
    "assets/inscription.png",
    "assets/lesson.wav",
    "assets/memory.css",
    "assets/memory.js",
    "scripts/heritage.py",
    "scripts/heritage-requirements.txt",
    "scripts/voices.py",
    "scripts/keepsakes.py",
    "scripts/remembrance.py",
    "scripts/share_book.py",
    "assets/chronicle.css",
    "assets/chronicle.js",
    "assets/press-example.json",
    "assets/press-note.png",
    "assets/press-catalog.json",
    "assets/press-titles.json",
    "assets/editions.json",
    "assets/professions.json",
    "assets/handbooks.json",
    "scripts/press.py",
    "scripts/press_pages.py",
    "scripts/press_research.py",
    "scripts/press_library.py",
    "scripts/chronicle.py",
    "assets/dashboard.htm",
    "assets/desk.json",
    "assets/desk.csv",
    "scripts/institutions.py",
    "scripts/correspondence.py",
    "scripts/mailbox_import.py",
    "scripts/duplicates.py",
    "scripts/deadlines.py",
    "scripts/responses.py",
    "scripts/attachments.py",
    "scripts/expenses.py",
    "scripts/dashboard.py",
    "scripts/reassessment.py",
    "scripts/office.py",
    "scripts/atlas.py",
    "scripts/inventories.py",
    "scripts/inventory-requirements.txt",
    "scripts/geography.py",
    "scripts/holdings.py",
    "scripts/planner.py",
    "assets/reader.js",
    "assets/reader.css",
    "assets/lexicon.json",
    "scripts/reader.py",
    "scripts/plates.py",
    "scripts/reading.py",
    "scripts/scans.py",
    "scripts/reading-requirements.txt",
    "scripts/dating.py",
    "scripts/names.py",
    "scripts/research.py",
    "scripts/chapters.py",
    "scripts/project.py",
    "scripts/evidence.py",
    "scripts/chronology.py",
    "scripts/workspace.py",
    "scripts/register.py",
    "scripts/book.py",
    "scripts/requirements.txt",
] + [f"references/{name}.md" for name in GUIDES]


def plain(source):
    # В самостоятельном файле нет соседних глав, но сохраняются названия
    # разделов, имена нужных приложений и полные ссылки на источники.
    return re.sub(
        r"\[([^]]+)\]\((?!https?://|#)([^)]+)\)",
        lambda m: f"{m[1]} ({Path(m[2]).name})",
        source,
    )


def handbooks(out, header):
    intake = (SOURCE / "references/intake.md").read_text(encoding="utf8")
    questions = ", ".join(re.findall(r"^\d+\. \*\*([^.]+)\.", intake, re.MULTILINE))
    start, body = header.split("## Первое знакомство", 1)
    routes = start.split("## Инструменты", 1)[1].strip()
    lite = (
        "# Мой Род · краткое руководство\n\n"
        + """Если исследование уже начато, продолжай с последней проверки. В новом исследовании предложи ответить одним сообщением на любые из вопросов ниже. Известное заполни сам. Когда доступен intake.md, приведи подробный опросник.\n\n"""
        + questions
        + """. Для каждого человека спроси все варианты имени, в том числе фамилию до брака, примерные даты и места событий, родителей, супругов, детей и откуда это известно. Ответ может быть неполным. Не требуй документов.\n\n"""
    )
    lite += plain(body[body.index("После ответа") :]) + "\n## Справочники по задаче\n\n"
    lite += "Для открытого поиска начни с семейного архива, исторической географии, перечня фондов и описей. Ищи по месту и периоду в государственных и местных архивах, НЭБ, РНБ, FamilySearch, на ВГД и в краеведческой прессе. Для службы проверь «Память народа», ОБД «Мемориал», «Подвиг народа». Для принудительного труда и перемещений — Arolsen Archives. Проверяй условия доступа. Без инструментов ограничься доступным текстом и обозначь, что осталось проверить или собрать.\n\n"
    lite += (
        "Для сборки нужны программы из MoyRod.zip. В чате запрашивай по одному нужному файлу из references в MoyRod-Modules.zip. Для начала поиска подойдут intake.md, evidence.md и sources.md.\n\n"
        + plain(routes.split("<!-- navigation -->")[0])
        + "Для дополнительных задач откройте references/paths.md из сборника.\n"
        + "\n"
    )
    name = "MoyRod-Lite.md"
    (out / name).write_text(lite, encoding="utf8")
    with ZipFile(out / "MoyRod-Modules.zip", "w", compression=ZIP_DEFLATED) as z:
        z.write(out / name, name)
        z.write(ROOT / "LICENSE", "LICENSE")
        for item in FILES:
            if item.endswith((".md", ".json")) and item != "assets/CREDITS.md":
                z.write(SOURCE / item, item)


def main(out=None):
    out = out or ROOT / "dist"
    out.mkdir(exist_ok=True)
    with ZipFile(out / "MoyRod.zip", "w", compression=ZIP_DEFLATED) as z:
        for name in FILES:
            path = SOURCE / name
            if path.is_symlink() or SOURCE.resolve() not in path.resolve().parents:
                raise ValueError(name)
            z.write(path, NAME + "/" + name)
        z.write(ROOT / "LICENSE", NAME + "/LICENSE")
        # В опись попадают фактически упакованные байты, включая лицензию.
        contents = {
            name.removeprefix(NAME + "/"): hashlib.sha256(z.read(name)).hexdigest()
            for name in z.namelist()
        }
        z.writestr(
            NAME + "/contents.json", json.dumps(contents, sort_keys=True, indent=2)
        )
    _, metadata, header = (
        (SOURCE / "SKILL.md").read_text(encoding="utf8").split("---", 2)
    )
    version = re.search(r'(?m)^  version: "([0-9]+[.][0-9]+[.][0-9]+)"$', metadata)[1]
    handbooks(out, header)
    # Текстовые чаты получают все справочники в едином документе без необходимости
    # читать соседние файлы или исполнять программы.
    header = header.replace(
        "# Мой Род",
        f"# Мой Род · {version}\n\nВсе упомянутые справочники приведены ниже. Если доступны только тексты, веди структурированные данные и укажи, как собрать книгу из ZIP на компьютере. При отсутствии веб-доступа не выдумывай результаты.",
    )

    header = re.sub(r"\[([^]]+)\]\(references/[^)]+\)", r"\1", header)
    parts = [header] + [
        plain((SOURCE / f"references/{name}.md").read_text(encoding="utf8"))
        for name in GUIDES
    ]
    parts.append(
        "# Поисковые формы имён\n\n```json\n"
        + (SOURCE / "assets/name-variants.json").read_text(encoding="utf8")
        + "\n```"
    )
    parts.append(
        "# Словарь и типы документов\n\n```json\n"
        + (SOURCE / "assets/lexicon.json").read_text(encoding="utf8")
        + "\n```"
    )
    parts.append(
        "# Справочник по эпохам и альтернативам\n\n```json\n"
        + (SOURCE / "assets/search.json").read_text(encoding="utf8")
        + "\n```"
    )
    parts.append(
        "# Возможные чтения сокращений и терминов\n\nСверяйте значения с периодом и графой документа. Ключи приведены к нижнему регистру без пробелов и точек.\n\n```json\n"
        + (SOURCE / "assets/service-terms.json").read_text(encoding="utf8")
        + "\n```"
    )
    parts.append(
        "# Темы писем и языки\n\n```json\n"
        + (SOURCE / "assets/letters.json").read_text(encoding="utf8")
        + "\n```"
    )
    for filename, title in [
        ("parallel", "Слова в иностранных записях"),
        ("interviews", "Банк вопросов для семейного разговора"),
        ("revisions", "Десять ревизий и пометы"),
        ("parish-sources", "Церковная генеалогия · справочник источников"),
        ("menology", "Имена, термины и латинские месяцы"),
        ("parish-example", "Под сводами храмов · учебные выписки"),
        ("abroad", "Международный справочник"),
        ("crossings", "Поиск и обращения на тринадцати языках"),
        ("journey-example", "Дорогами предков · учебный пример"),
        ("economy-guide", "Направления имущественного поиска"),
        ("estate-example", "Хозяйство · учебный пример"),
        ("village", "Учебная база населения"),
        ("memories-example", "Живая память · учебная подборка"),
        ("press-catalog", "Библиотеки и условия проверки"),
        ("press-titles", "История заглавий газет"),
        ("professions", "Профессии и вопросы"),
        ("handbooks", "Справочные издания"),
        ("editions", "Учебные названия газет"),
        ("press-example", "Учебные публикации и имущество"),
    ]:
        parts.append(
            f"# {title}\n\n```json\n"
            + (SOURCE / f"assets/{filename}.json").read_text(encoding="utf8")
            + "\n```"
        )
    parts.extend(
        [
            "# Учебные данные\n\n```json\n"
            + (SOURCE / "assets/example.json").read_text(encoding="utf8")
            + "\n```",
            (ROOT / "LICENSE").read_text(encoding="utf8"),
        ]
    )
    (out / "MoyRod.md").write_text("\n\n---\n\n".join(parts), encoding="utf8")


if __name__ == "__main__":
    main()
