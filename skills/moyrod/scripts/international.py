"""Параллельные вопросы на языке собеседника."""

import argparse
from pathlib import Path
from deskio import load

LANG = load(Path(__file__).resolve().parents[1] / "assets/welcome.json")


def card(language, parallel=None):
    first = LANG[language]
    if not parallel:
        return "\n\n".join(first)
    return "\n\n".join(a + "\n" + b for a, b in zip(first, LANG[parallel], strict=True))


def main():
    p = argparse.ArgumentParser(description="MoyRod · Questions for a family interview")
    p.add_argument("language", choices=LANG)
    p.add_argument("--parallel", choices=LANG)
    a = p.parse_args()
    print(card(a.language, a.parallel))


if __name__ == "__main__":
    main()
