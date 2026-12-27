"""Сборка двух переносимых вариантов только из явно перечисленных файлов."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
NAME = "moyrod"
SOURCE = ROOT / "skills" / NAME
GUIDES = [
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


def main():
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    with ZipFile(out / "MoyRod.zip", "w", compression=ZIP_DEFLATED) as z:
        for name in FILES:
            path = SOURCE / name
            if path.is_symlink() or SOURCE.resolve() not in path.resolve().parents:
                raise ValueError(name)
            z.write(path, NAME + "/" + name)
        z.write(ROOT / "LICENSE", NAME + "/LICENSE")
    header = (SOURCE / "SKILL.md").read_text(encoding="utf8").split("---", 2)[-1]
    # Текстовые чаты получают все справочники в едином документе без необходимости
    # читать соседние файлы или исполнять программы.
    header = header.replace(
        "# Мой Род",
        "# Мой Род · 1.19.0\n\nВсе упомянутые справочники приведены ниже. Если доступны только тексты, веди структурированные данные и укажи, как собрать книгу из ZIP на компьютере. При отсутствии веб-доступа не выдумывай результаты.",
    )
    import re

    header = re.sub(r"\[([^]]+)\]\(references/[^)]+\)", r"\1", header)
    parts = [header] + [
        (SOURCE / f"references/{name}.md").read_text(encoding="utf8") for name in GUIDES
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
