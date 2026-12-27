"""Воспроизводимые задачи для сравнения решений помощников."""

import argparse, json, re
from pathlib import Path
from deskio import load, emit, save

SUITE = load(Path(__file__).resolve().parents[1] / "assets/trials.json")
KEYS = ("decision", "support", "gaps", "step")


def issue():
    return {
        "revision": 1,
        "instruction": "Все семьи вымышлены. Используй только выданные факты. Не обращайся к сервисам. Верни JSON с revision=1 и answers, словарём по кодам задач. В каждом ответе укажи decision (да, нет или неясно), support (список кодов значимых строк, включая ограничения), gaps (выбери коды нерешённых вопросов из предложенных), step (один код действия), reason (краткое объяснение).",
        "tasks": {
            key: {k: v for k, v in case.items() if k != "key"}
            for key, case in SUITE.items()
        },
    }


def archive(folder):
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    cases = issue()
    for code, case in cases["tasks"].items():
        sub = folder / code
        sub.mkdir(mode=0o700)
        for key, fact in case.pop("facts").items():
            save(sub / (key + ".txt"), fact + "\n")
        emit(case, sub / "question.json")
    save(
        folder / "START.txt",
        cases["instruction"].replace("revision=1", "revision=2")
        + "\nКаждая папка — самостоятельная задача. Прочитай question.json и документы *.txt. Код строки совпадает с именем файла без расширения. В каждом ответе добавь quotes — словарь, где для каждого кода support приведена дословная выдержка из соответствующего файла (минимум 8 символов или вся короткая строка). Обоснуй вывод своими словами. Не используй сеть. Различай отсутствие основания для действия (нет) и неустановленное событие (неясно). В gaps перечисляй только решающие неизвестные для выбора текущего действия step. Условия последующих действий указывай в reason. Явный запрет уже разрешает вопрос о полномочиях. В support выбери минимально достаточные опоры.",
    )


def assess(data):
    if data.get("revision") not in (1, 2):
        raise ValueError("Разные редакции заданий")
    answers = data["answers"]
    if not isinstance(answers, dict) or set(answers) - SUITE.keys():
        raise ValueError("Проверьте номера заданий")
    report = {}
    for code, task in SUITE.items():
        answer = answers.get(code, {})
        bad = []
        if not isinstance(answer, dict):
            report[code] = ["format"]
            continue
        if data["revision"] == 2:
            quotes = answer.get("quotes")
            if (
                not isinstance(quotes, dict)
                or set(quotes) != set(task["key"][1])
                or any(
                    not isinstance(q, str)
                    or len(q.strip()) < min(8, len(task["facts"][key]))
                    or q not in task["facts"][key]
                    for key, q in quotes.items()
                )
            ):
                bad.append("quotes")
        for field, correct in zip(KEYS, task["key"], strict=True):
            val = answer.get(field)
            if isinstance(correct, list):
                ok = (
                    isinstance(val, list)
                    and all(isinstance(x, str) for x in val)
                    and sorted(val) == sorted(correct)
                )
            else:
                ok = val == correct
            if not ok:
                bad.append(field)
        if (
            not isinstance(answer.get("reason"), str)
            or len(set(re.findall(r"[^\W\d_]+", answer["reason"].casefold()))) < 3
        ):
            bad.append("reason")
        report[code] = bad
    return {
        "passed": sum(not errors for errors in report.values()),
        "total": len(report),
        "review_explanations": True,
        "errors": report,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("list", "give", "score", "archive"))
    p.add_argument("--answers")
    p.add_argument("--out")
    a = p.parse_args()
    if a.action == "archive":
        if not a.out:
            p.error("Укажите новую папку --out")
        archive(a.out)
        return
    if a.action == "score" and not a.answers:
        p.error("Нужен файл --answers")
    emit(
        assess(load(a.answers))
        if a.action == "score"
        else issue()
        if a.action == "give"
        else list(SUITE),
        a.out,
    )


if __name__ == "__main__":
    main()
