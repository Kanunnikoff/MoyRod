"""Воспроизводимые задачи для сравнения решений помощников."""

import argparse, json
from pathlib import Path
from deskio import load, emit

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


def assess(data):
    if data.get("revision") != 1:
        raise ValueError("Разные редакции заданий")
    answers = data["answers"]
    if not isinstance(answers, dict) or set(answers) - SUITE.keys():
        raise ValueError("Проверьте номера заданий")
    report = {}
    for code, task in SUITE.items():
        answer = answers.get(code, {})
        bad = []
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
        if not isinstance(answer.get("reason"), str) or not answer["reason"].strip():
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
    p.add_argument("action", choices=("list", "give", "score"))
    p.add_argument("--answers")
    p.add_argument("--out")
    a = p.parse_args()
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
