"""Проверка поставки и копирование в новый каталог без сети и установки пакетов."""

import argparse, hashlib, json, re, sys
from pathlib import Path
from deskio import save

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "contents.json"
LESSONS = [
    (
        "В указателе один Иван, в книге нет нужного листа. Родители установлены?",
        ["Нет, нужен другой экземпляр", "Да, имя совпало"],
        0,
        "Указатель помогает найти запись, но не заменяет лист.",
    ),
    (
        "Есть скан и две перепечатки одной записи. Сколько исходных документов?",
        ["Три", "Один"],
        1,
        "Обе перепечатки зависят от одного подлинника.",
    ),
    (
        "Ждём выписку из архива. Посредник предлагает её купить. Что выбрать?",
        ["Дождаться ответа", "Заказать немедленно"],
        0,
        "Проверьте реестр до обсуждения расходов.",
    ),
]


def inventory(root):
    source = root / MANIFEST
    if not source.is_file() or source.is_symlink():
        raise ValueError(
            "Распакуйте MoyRod.zip из выпуска, для исходников запустите package_skill.py"
        )
    files = json.loads(source.read_text("utf8"))
    if not {"SKILL.md", "scripts/studio.py", "LICENSE"} <= files.keys():
        raise ValueError("Неполная опись")
    seen = set()
    for name, digest in files.items():
        parts = name.split("/")
        if (
            not all(
                re.fullmatch("[A-Za-z0-9_.-]+", part) and not part.endswith(".")
                for part in parts
            )
            or name.casefold() in seen
        ):
            raise ValueError("Недопустимый путь")
        seen.add(name.casefold())
        p = root / name
        if (
            p.resolve() != p
            or not p.is_file()
            or hashlib.sha256(p.read_bytes()).hexdigest() != digest
        ):
            raise ValueError("Не совпадает " + name)
    return files


def install(root, dest):
    files = inventory(root)
    dest = Path(dest).expanduser()
    if dest.is_symlink() or dest.exists():
        raise ValueError("Выберите новую папку")
    dest = dest.resolve()
    if dest.is_relative_to(root):
        raise ValueError("Выберите отдельное место")
    dest.mkdir(mode=0o700, exist_ok=False, parents=True)
    # Сначала копируем ресурсы. Точку входа подключаем после проверки остальных файлов.
    for name in [k for k in files if k != "SKILL.md"] + [MANIFEST, "SKILL.md"]:
        data = (root / name).read_bytes()
        if name in files and hashlib.sha256(data).hexdigest() != files[name]:
            raise ValueError("Файл изменился при переносе")
        (dest / name).parent.mkdir(mode=0o700, exist_ok=True, parents=True)
        save(dest / name, data)
    if inventory(dest) != files:
        raise ValueError("Проверьте новую установку")
    return len(files)


def chapters():
    text = (ROOT / "references/course.md").read_text(encoding="utf-8")
    for part in text.split("\n## ")[1:]:
        if "\n? " not in part:
            continue
        body, test = part.split("\n? ", 1)
        lines = test.strip().splitlines()
        options = [s[2:] for s in lines if s.startswith(("- ", "+ "))]
        (correct,) = [i for i, s in enumerate(lines[1:], 1) if s.startswith("+ ")]
        yield body.strip(), lines[0], options, correct, lines[-1][2:]


def course(args):
    from deskio import load, emit

    tasks = list(chapters())
    selected = list(range(1, len(tasks) + 1))
    if args.lesson is not None:
        selected = [args.lesson]
    elif args.retry:
        selected = load(args.retry)["repeat"]
    if not isinstance(selected, list) or any(
        type(i) != int or not 1 <= i <= len(tasks) for i in selected
    ):
        raise ValueError("Уточните номера уроков")
    repeat = []
    for n in selected:
        body, q, options, correct, why = tasks[n - 1]
        print(body, "\n\n", q)
        for i, opt in enumerate(options, 1):
            print(i, opt)
        try:
            value = input("Ответ · ").strip()
        except EOFError:
            repeat.extend(selected[selected.index(n) :])
            break
        if value != str(correct):
            repeat.append(n)
        print("Разбор ·", options[correct - 1], "\n", why, "\n")
    emit(
        dict(total=len(selected), passed=len(selected) - len(repeat), repeat=repeat),
        args.out,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("check", "install", "lesson", "course"))
    p.add_argument("destination", nargs="?")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--lesson", type=int)
    g.add_argument("--retry")
    p.add_argument("--out")
    a = p.parse_args()
    if a.action == "course":
        return course(a)
    try:
        if a.action == "install":
            if not a.destination:
                p.error("Нужен путь назначения")
            print("Скопировано файлов", install(ROOT, a.destination))
        elif a.action == "check":
            print("Проверено файлов", len(inventory(ROOT)))
        else:
            for question, options, i, note in LESSONS:
                print(
                    question,
                    "\n".join(
                        [""] + ["%d. %s" % (j, x) for j, x in enumerate(options, 1)]
                    ),
                )
                if sys.stdin.isatty():
                    print(
                        "Верно."
                        if input("1 или 2? ").strip() == str(i + 1)
                        else "Сверьте обоснование."
                    )
                print(options[i] + ". " + note + "\n")
    except (ValueError, OSError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
