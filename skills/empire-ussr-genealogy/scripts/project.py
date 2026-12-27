"""Создание закрытого рабочего каталога. Никаких сетевых операций."""

import argparse
import json
import os
from pathlib import Path

from evidence import SCHEMA

FOLDERS = ("art", "originals", "media", "notes", "letters", "tmp", "history")
REGISTRY = (
    "request_id,event_id,date,institution,priority,question,expected,channel,"
    "thread_ref,status,receipt,answer,next_action,next_date,cost,approval,source_id\n"
)
PLAN = "priority,person,question,period,source,url,expected,reason,access,status,next_step\n"


def start(folder, root_name):
    if not root_name.strip():
        raise ValueError("Укажите имя или псевдоним в корне")
    folder = folder.expanduser().resolve()
    if Path(__file__).resolve().parents[1] in (folder, *folder.parents):
        raise ValueError("Семейные данные должны лежать отдельно от навыка")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in FOLDERS:
        (folder / name).mkdir(mode=0o700)
    data = {
        "schema": SCHEMA,
        "coverage": [],
        "hypotheses": [],
        "title": "Семейная книга",
        "root": "P1",
        "people": [
            {
                "id": "P1",
                "name": root_name,
                "status": "family",
                "category": "family",
                "refs": ["S1"],
            }
        ],
        "sources": [
            {
                "id": "S1",
                "origin": "G1",
                "kind": "family",
                "title": "Исходное сообщение",
                "locator": "Имя в корне, со слов составителя",
            }
        ],
        "links": [],
        "entries": [],
        "media": [],
        "log": [],
    }
    for name, content in {
        "family.json": json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        "requests.csv": REGISTRY,
        "plan.csv": PLAN,
        ".gitignore": "*\n",
        "notes/next.md": "# Следующая проверка\n",
    }.items():
        (folder / name).write_text(content, encoding="utf-8")
    print(folder)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--root", required=True, help="Имя или псевдоним составителя")
    args = cli.parse_args()
    start(args.folder, args.root)
