"""Сохраняем вложения по содержимому. Чужие имена не участвуют в построении путей."""

import hashlib
import io
import stat
import zipfile
import zlib
from pathlib import Path

from evidence import require
from workspace import safe

SUPPORTED = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".tif",
    ".tiff",
    ".pdf",
    ".docx",
    ".xlsx",
    ".txt",
    ".csv",
    ".tsv",
}
MAX_PART = 32 * 1024 * 1024
MAX_EXPANDED = 128 * 1024 * 1024
MAX_FILES = 256


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class Attachments:
    def __init__(self, folder, existing):
        self.folder = folder
        self.known = dict(existing)
        self.remaining = MAX_EXPANDED
        self.count = 0

    def save(self, raw, name, archive=True):
        self.count += 1
        ext = Path(name).suffix.lower()
        code = digest(raw)
        result = {"id": code, "size": len(raw), "name": name}
        if self.count > MAX_FILES or len(raw) > min(MAX_PART, self.remaining):
            return {**result, "state": "лимит"}
        if ext == ".zip" and archive:
            # Содержимое контейнера уже есть в подлиннике письма. Повторная
            # распаковка нужна для привязки каждого листа к письму и контейнеру.
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    entries = [f for f in z.infolist() if not f.is_dir()]
                    require(
                        len(entries) + self.count <= MAX_FILES
                        and sum(f.file_size for f in entries) <= self.remaining,
                        "лимит",
                    )
                    for f in entries:
                        path = Path(f.filename)
                        require(
                            not (
                                path.is_absolute()
                                or ".." in path.parts
                                or "\\" in f.filename
                                or ":" in f.filename
                                or f.flag_bits & 1
                                or stat.S_ISLNK(f.external_attr >> 16)
                            )
                            and f.file_size <= MAX_PART
                            and path.suffix.lower() in SUPPORTED,
                            "архив требует ручной проверки",
                        )
                    result["files"] = [
                        self.save(z.read(f), f.filename, False) for f in entries
                    ]
                    result["state"] = "распаковано"
            except (
                ValueError,
                zipfile.BadZipFile,
                RuntimeError,
                NotImplementedError,
                EOFError,
                OSError,
                zlib.error,
            ):
                result["state"] = "архив требует ручной проверки"
            return result
        if ext not in SUPPORTED:
            return {**result, "state": "только в оригинале"}
        self.remaining -= len(raw)
        if code in self.known:
            return {**result, "state": "повтор", "file": self.known[code]}
        filename = code + ext
        path = safe(self.folder, filename)
        with path.open("xb") as stream:
            stream.write(raw)
        self.known[code] = filename
        return {**result, "state": "сохранено", "file": filename}


def read(path, models=None, lang="rus"):
    from inventories import rows

    require(
        path.is_file()
        and not path.is_symlink()
        and path.suffix.lower() in SUPPORTED
        and path.stat().st_size <= MAX_PART,
        "Проверьте формат вложения",
    )
    return (
        {"at": locator, "text": " ".join(values or [])}
        for locator, values in rows(path, models, lang)
    )
