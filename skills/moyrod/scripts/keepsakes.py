"""Целостность личного хранилища, рабочие копии и сопоставление отпечатков."""

import json
import os
import shutil
import tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

from evidence import require
from PIL import Image, ImageOps
from plates import pages, read, sha, write
from voices import file_in, fingerprint, journal
from workspace import locked, safe

MANIFEST = "inventory.json"
FORMAT = "family-archive-1"
IMAGES = {".jpg", ".png", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
RESERVE = 64 * 1024 * 1024


def paths(root, full):
    # Этот архив закрытый. Копируем весь проект, включая исходные имена,
    # переписку и историю. Повторно создаваемые временные файлы исключены.
    for current, dirs, files in os.walk(root, onerror=fail):
        here = Path(current)
        if here == root:
            dirs[:] = [
                d for d in dirs if d not in {"tmp", ".venv", ".git", "__pycache__"}
            ]
        for name in dirs + files:
            require(not (here / name).is_symlink(), "Ссылка в проекте")
        for name in files:
            path = here / name
            key = path.relative_to(root).as_posix()
            if key == ".book.lock" or not full and key == "vault/" + MANIFEST:
                continue
            require(
                path.is_file() and "\\" not in key and ":" not in key,
                "Проверьте имя и тип файла",
            )
            if name.endswith(("-wal", "-journal")):
                require(
                    not path.stat().st_size,
                    "Закройте библиотеку и завершите запись SQLite",
                )
            yield key, path


def fail(exc):
    raise exc


def inventory(root, full=False):
    require(safe(root, "family.json").is_file(), "Нет family.json")
    return {key: sha(file) for key, file in paths(root, full)}


def difference(old, new):
    grouped = defaultdict(list)
    for name, digest in new.items():
        grouped[digest].append(name)
    return {
        "missing": sorted(old.keys() - new.keys()),
        "changed": sorted(k for k in old.keys() & new.keys() if old[k] != new[k]),
        "added": sorted(new.keys() - old.keys()),
        "duplicates": [sorted(g) for g in grouped.values() if len(g) > 1],
    }


def audit(root, save=False):
    with locked(root):
        file = safe(journal(root), MANIFEST)
        old = read(file) if file.exists() else {}
        now = inventory(root)
        result = difference(old, now)
        result["unreadable"] = []
        for name in now:
            path = root / name
            try:
                if path.suffix.lower() in IMAGES:
                    with Image.open(path) as picture:
                        picture.load()
                if path.suffix.lower() == ".json":
                    read(path)
            except (ValueError, OSError, Image.DecompressionBombError, SyntaxError):
                result["unreadable"].append(name)
        result.update(baseline=bool(old), files=len(now), saved=False)
        if save and not result["unreadable"]:
            if old and old != now:
                previous = safe(file.parent, "previous-" + fingerprint(old) + ".json")
                if not previous.exists():
                    write(previous, old)
                now = inventory(root)
            write(file, now)
            result["saved"] = True
        return result


def backup(root, dest):
    dest = dest.absolute()
    require(
        root not in dest.resolve().parents and not dest.exists(),
        "Выберите новый ZIP вне проекта",
    )
    with locked(root), tempfile.TemporaryDirectory(dir=dest.parent) as work:
        checks = inventory(root, True)
        zipfile = Path(work) / "archive.zip"
        with ZipFile(zipfile, "x", compression=ZIP_DEFLATED) as z:
            z.writestr(
                MANIFEST,
                json.dumps({"format": FORMAT, "files": checks}, ensure_ascii=False),
            )
            for name in checks:
                z.write(root / name, "project/" + name)
        require(
            inventory(root, True) == checks, "Файлы изменились во время копирования"
        )
        verify(zipfile)
        # Эксклюзивное создание защищает ранее проверенные архивы от перезаписи.
        with dest.open("xb") as output, zipfile.open("rb") as stream:
            shutil.copyfileobj(stream, output)
        require(sha(dest) == sha(zipfile), "Ошибка записи на носитель")
        return {"sha256": sha(dest), "files": len(checks)}


def verify(archive, target=None):
    with ZipFile(archive) as z:
        names = z.namelist()
        require(
            len(names) == len(set(names)) and z.getinfo(MANIFEST).file_size <= RESERVE,
            "Неверная опись",
        )
        data = json.loads(z.read(MANIFEST))
        files = data["files"]
        require(
            data["format"] == FORMAT
            and "family.json" in files
            and set(names) == {MANIFEST} | {"project/" + k for k in files},
            "Состав архива расходится с описью",
        )
        for key in files:
            path = PurePosixPath(key)
            require(
                path.parts
                and path.as_posix() == key
                and not path.is_absolute()
                and ".." not in path.parts
                and "\\" not in key
                and ":" not in key,
                "Опасный путь в архиве",
            )
        if target is not None:
            require(
                not target.exists() and not target.is_symlink(),
                "Восстановление только в новый каталог",
            )
            require(
                shutil.disk_usage(target.parent).free
                > sum(r.file_size for r in z.infolist()) + RESERVE,
                "Недостаточно места",
            )
        with tempfile.TemporaryDirectory(dir=target.parent if target else None) as tmp:
            out = Path(tmp) / "project"
            for key, digest in files.items():
                path = out / key if target else Path(tmp) / "sample"
                path.parent.mkdir(parents=True, exist_ok=True)
                with z.open("project/" + key) as src, path.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                require(sha(path) == digest, "Контрольная сумма не совпала")
                if not target:
                    path.unlink()
            if target:
                require(
                    inventory(out, True) == files,
                    "Сверка после восстановления не пройдена",
                )
                for d in (
                    "media",
                    "art",
                    "notes",
                    "letters",
                    "history",
                    "tmp",
                    "originals",
                ):
                    (out / d).mkdir(exist_ok=True)
                out.rename(target)
        return {"files": len(files), "verified": True}


def photo_copy(root, name, mode, angle=0, mask=None, palette=None):
    src = file_in(root, name)
    require(src.suffix.lower() in IMAGES, "Нужна фотография")
    info = {"original": name, "sha256": sha(src), "mode": mode, "angle": angle}
    require(not palette or mode == "art", "Палитра только для художественного варианта")
    require(not mask or mode == "restore", "Маска только для восстановления")
    if mode == "archive":
        require(not angle and not mask, "Архивная копия должна быть точной")
    else:
        require(angle in (0, 90, 180, 270), "Используйте четверти оборота")
        im = next(pages(src))[1].rotate(angle, expand=True)
        im = ImageOps.autocontrast(im, cutoff=0.25)
        if mode == "restore":
            # Заполняются только белые участки явно заданной маски.
            # Интерполяция необратимо меняет детали, поэтому не служит уликой.
            import cv2
            import numpy as np

            patch = file_in(root, mask)
            selected = next(pages(patch))[1].convert("L")
            require(
                selected.size == im.size and selected.getextrema() == (0, 255),
                "Нужна маска повреждений размера повёрнутого снимка",
            )
            im = Image.fromarray(
                cv2.inpaint(
                    np.asarray(im),
                    np.uint8(np.asarray(selected) > 127),
                    3,
                    cv2.INPAINT_TELEA,
                )
            )
            info.update(mask=mask, mask_sha=sha(patch))
        elif mode == "art":
            gray = im.convert("L")
            im = ImageOps.colorize(gray, "#21160e", "#fff4cf")
            if palette:
                # Яркость берём из исходного кадра. Для каждого оттенка
                # сохраняем основание, область применения и порядок слоёв.
                info["layers"] = []
                for layer in read(palette):
                    require(
                        layer.get("basis") and layer["basis"].strip(),
                        "Объясните выбор цвета",
                    )
                    patch = file_in(root, layer["mask"])
                    area = next(pages(patch))[1].convert("L")
                    require(area.size == im.size, "Размер маски отличается")
                    color = ImageOps.colorize(
                        gray, "black", "white", mid=layer["color"]
                    )
                    im = Image.composite(color, im, area)
                    info["layers"].append({**layer, "sha256": sha(patch)})
        else:
            require(mode == "technical", "Неизвестная обработка")
    info["interpretation"] = mode in {"restore", "art"}
    with locked(root):
        base = safe(journal(root), "copies")
        base.mkdir(exist_ok=True)
        dest = safe(base, fingerprint(info))
        if dest.exists():
            saved = read(safe(dest, "history.json"))
            require(
                sha(safe(dest, saved["file"])) == saved["result"], "Повреждена копия"
            )
            return saved
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            part = Path(tmp) / "result"
            part.mkdir()
            out = part / (src.name if mode == "archive" else "copy.png")
            if mode == "archive":
                shutil.copyfile(src, out)
            else:
                im.save(out)
            require(sha(src) == info["sha256"], "Изменился оригинал")
            info.update(file=out.name, result=sha(out), directory=dest.name)
            write(part / "history.json", info)
            part.rename(dest)
    return info


def similar(root, names):
    import cv2
    import numpy as np

    # Сравниваем характерные точки всего кадра, без распознавания лиц.
    # Геометрическая проверка отсекает часть случайных совпадений орнаментов.
    detector = cv2.SIFT_create(nfeatures=900)
    records = {}
    for name in names:
        path = file_in(root, name)
        im = next(pages(path))[1].convert("L")
        im.thumbnail((1400, 1400))
        key, desc = detector.detectAndCompute(np.asarray(im), None)
        records[name] = sha(path), key, desc
    result = []
    for a, b in combinations(records, 2):
        ha, ka, da = records[a]
        hb, kb, db = records[b]
        if ha == hb:
            result.append({"pair": [a, b], "exact": True})
            continue
        if min(len(ka), len(kb)) < 10:
            continue
        matches = [
            m
            for m, n in cv2.BFMatcher().knnMatch(da, db, k=2)
            if m.distance < 0.72 * n.distance
        ]
        if len(matches) < 10:
            continue
        matrix, mask = cv2.estimateAffinePartial2D(
            np.float32([ka[m.queryIdx].pt for m in matches]),
            np.float32([kb[m.trainIdx].pt for m in matches]),
        )
        if matrix is not None and mask.sum() >= max(9, len(matches) * 0.6):
            result.append({"pair": [a, b], "exact": False, "inliers": int(mask.sum())})
    return result


def date_photo(clues):
    require(clues, "Нужны датирующие признаки")
    windows = []
    for clue in clues:
        require(clue.get("ref") and clue.get("label"), "Укажите основание и источник")
        if "birth" in clue:
            low, high = clue["age"]
            require(0 <= low <= high, "Проверьте возраст")
            first, last = clue["birth"] + low, clue["birth"] + high + 1
        else:
            first, last = clue["years"]
        require(first <= last, "Проверьте интервал")
        windows.append({"first": first, "last": last, "clue": clue})

    def overlap(rows):
        if not rows:
            return None
        lo = max(x["first"] for x in rows)
        hi = min(x["last"] for x in rows)
        return [lo, hi] if lo <= hi else None

    # Альтернативы показывают влияние каждого допущения, не выбирают истину.
    return {
        "window": overlap(windows),
        "basis": windows,
        "alternatives": [
            {
                "without": w["clue"]["label"],
                "window": overlap(windows[:i] + windows[i + 1 :]),
            }
            for i, w in enumerate(windows)
        ],
    }


def studio(profile):
    """Раздельные поиски по адресу и владельцу находят смену вывески или переезд."""
    names = profile["names"]
    places = profile["towns"]
    streets = profile.get("addresses", [])
    require(names and places, "Укажите чтение клейма и предполагаемый город")
    terms = ["фотография", "фотографъ", "светопись", "ателье", "фотокомбинат"]
    queries = [
        f'"{place}" "{name}" {word}'
        for place in places
        for name in names
        for word in terms
    ]
    queries.extend(
        f'"{place}" "{street}" фотограф' for place in places for street in streets
    )
    periods = []
    for item in profile.get("evidence", []):
        year = item["year"]
        require(item["ref"] and type(year) is int, "Нужна дата и ссылка на источник")
        periods.append(
            {
                "year": year,
                "name": item["name"],
                "address": item.get("address"),
                "ref": item["ref"],
            }
        )
        queries.append(f'"{item["name"]}" {year} объявление')
    return {
        "queries": list(dict.fromkeys(queries)),
        "timeline": sorted(periods, key=lambda x: x["year"]),
        "note": "Проверьте каждый год отдельно. Клеймо может относиться к перепечатке.",
    }


def catalogue(root, records):
    # Код сохраняется при замене скана, предыдущая опись остаётся доступной.
    # Хэш связывает описание с конкретным файлом даже при смене его имени.
    from evidence import valid_id

    dest = safe(journal(root), "album")
    dest.mkdir(exist_ok=True)
    result = {}
    for entry in records:
        key = entry["id"]
        require(
            valid_id(key)
            and key not in result
            and entry.get("source")
            and entry.get("access"),
            "Проверьте код, происхождение и доступ",
        )
        files = {}
        for field in ("front", "back"):
            if field not in entry:
                continue
            src = file_in(root, entry[field])
            with Image.open(src) as pic:
                pic.load()
                files[field] = {
                    "original": entry[field],
                    "size": list(pic.size),
                    "sha256": sha(src),
                }
        require("front" in files, "Нет лицевой стороны")
        result[key] = {"record": entry, "files": files}
    require(result, "Пустая опись")
    target = safe(dest, fingerprint(result) + ".json")
    if not target.exists():
        write(target, result)
    return {"count": len(result), "inventory": target.name}
