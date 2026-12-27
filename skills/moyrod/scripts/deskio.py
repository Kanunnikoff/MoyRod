"""Закрытые местные файлы. Создание без замены существующих материалов."""

import json, os
from pathlib import Path

MAX = 32 * 1024 * 1024


def read_bytes(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX:
        raise ValueError("Нужен файл до 32 МиБ")
    return path.read_bytes()


def load(path):
    return json.loads(read_bytes(path).decode("utf-8-sig"))


def save(path, data):
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
    ) as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf8"))


def emit(data, path=None):
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    if path:
        save(path, text + "\n")
    else:
        print(text)
