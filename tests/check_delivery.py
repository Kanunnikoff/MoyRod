"""Независимая проверка архива перед выпуском и при изменении состава поставки."""

import hashlib, json, subprocess, sys, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def validate(folder):
    with zipfile.ZipFile(folder / "MoyRod.zip") as z:
        data = json.loads(z.read("moyrod/contents.json"))
        expected = {"moyrod/" + x for x in data} | {"moyrod/contents.json"}
        if len(expected) != len(z.namelist()) or expected != set(z.namelist()):
            raise ValueError("Неверная опись")
        if (folder / "MoyRod-Lite.md").stat().st_size > 16384:
            raise ValueError("Слишком длинное введение")
        for name, sha in data.items():
            if (
                ".." in name.split("/")
                or "\\" in name
                or name.startswith("/")
                or ":" in name
            ):
                raise ValueError("Путь за пределами комплекта")
            content = z.read("moyrod/" + name)
            origin = ROOT / name if name == "LICENSE" else ROOT / "skills/moyrod" / name
            if (
                content != origin.read_bytes()
                or hashlib.sha256(content).hexdigest() != sha
            ):
                raise ValueError(name)
        with tempfile.TemporaryDirectory() as d:
            z.extractall(d)
            for args in (
                ["firststeps", "check"],
                ["trials", "list"],
                ["guide", "paths"],
            ):
                subprocess.run(
                    [sys.executable, "moyrod/scripts/studio.py", *args],
                    cwd=d,
                    check=True,
                    stdout=subprocess.DEVNULL,
                )


if __name__ == "__main__":
    validate(ROOT / "dist")
