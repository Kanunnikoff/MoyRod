"""Локальная опись оригиналов и изготовление рабочих копий без дорисовки."""

import hashlib
import json
import math
import os
import re
import statistics
import tempfile
from collections import Counter, defaultdict

from evidence import require
from PIL import Image, ImageFilter, ImageOps, ImageStat
from workspace import safe

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".pdf", ".jp2", ".bmp"}
MAX_PIXELS = 60_000_000
MAX_DIM = 32000
PDF_SCALE = 300 / 72
NEAR_BITS = 5
VISION_SIZE = 1600


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, data):
    # Атомарная замена сохраняет последний целый результат при остановке разбора.
    with tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, mode="w", encoding="utf8"
    ) as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
        out.write("\n")
    os.replace(out.name, path)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def bounds(w, h):
    require(
        0 < w <= MAX_DIM and 0 < h <= MAX_DIM and w * h <= MAX_PIXELS,
        "Слишком большой или пустой лист. Разделите локально",
    )


def region(size, box):
    require(
        isinstance(box, list)
        and len(box) == 4
        and all(type(v) in (int, float) and 0 <= v <= 1 for v in box),
        "Область задаётся четырьмя долями листа",
    )
    x, y, w, h = box
    require(x + w <= 1.0000001 and y + h <= 1.0000001, "Выход за границы листа")
    a, b = size
    rect = round(x * a), round(y * b), round((x + w) * a), round((y + h) * b)
    require(rect[2] > rect[0] and rect[3] > rect[1], "Пустая область")
    return rect


def pages(path, only=None):
    """Не загружаем целую книгу в память. Нумерация листов файла начинается с единицы."""
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdf

        with pdf.PdfDocument(str(path)) as doc:
            for n in [only] if only else range(1, len(doc) + 1):
                page = doc[n - 1]
                try:
                    w, h = page.get_size()
                    require(w > 0 and h > 0, "Пустая страница PDF")
                    scale = min(
                        PDF_SCALE,
                        math.sqrt((MAX_PIXELS * 0.98) / (w * h)),
                        MAX_DIM / max(w, h),
                    )
                    bounds(math.ceil(w * scale), math.ceil(h * scale))
                    bitmap = page.render(scale=scale)
                    im = bitmap.to_pil().convert("RGB")
                    bitmap.close()
                finally:
                    page.close()
                yield n, im
        return
    with Image.open(path) as doc:
        for n in [only] if only else range(1, getattr(doc, "n_frames", 1) + 1):
            doc.seek(n - 1)
            bounds(*doc.size)
            page = ImageOps.exif_transpose(doc).convert("RGBA")
            im = Image.new("RGB", page.size, "white")
            im.paste(page, mask=page.getchannel("A"))
            yield n, im


def describe(im):
    small = im.convert("L")
    small.thumbnail((VISION_SIZE, VISION_SIZE))
    pixels = small.resize((9, 8)).tobytes()
    bits = "".join(str(int(pixels[i] > pixels[i + 1])) for i in range(72) if i % 9 != 8)
    edges = small.filter(ImageFilter.FIND_EDGES)
    if min(edges.size) > 4:
        edges = edges.crop((1, 1, edges.width - 1, edges.height - 1))
    return {
        "size": list(im.size),
        "contrast": round(ImageStat.Stat(small).stddev[0], 2),
        "edges": round(ImageStat.Stat(edges).mean[0], 2),
        "fingerprint": int(bits, 2),
    }


def gaps(names):
    groups = defaultdict(set)
    for name in names:
        parts = re.fullmatch(r"(.*?)(\d{1,12})(\.[^.]+)", name)
        if parts:
            groups[parts[1] + "…" + parts[3]].add(int(parts[2]))
    return [
        [key, a + 1, b - 1]
        for key, ns in groups.items()
        for a, b in zip(sorted(ns), sorted(ns)[1:])
        if b > a + 1
    ]


def compare(records):
    # Хеш яркости даёт только кандидатов. Одинаковый бланк ещё не означает дубль.
    groups = defaultdict(list)
    for row in records:
        w, h = row["size"]
        choices = []
        bucket = round(w / h * 20)
        for b in range(bucket - 1, bucket + 2):
            for other in groups[b]:
                if (row["fingerprint"] ^ other["fingerprint"]).bit_count() <= NEAR_BITS:
                    choices.append(other)
        groups[bucket].append(row)
        if choices:
            best = max([*choices, row], key=lambda x: math.prod(x["size"]))
            yield [row["id"], choices[0]["id"], best["id"]]


class Collection:
    def __init__(self, folder):
        self.root = safe(folder, "originals")
        require(
            self.root.is_dir() and safe(folder, "family.json").is_file(),
            "Нужен рабочий каталог проекта",
        )
        self.work = safe(folder, "notes/scans")
        self.work.mkdir(mode=0o700, exist_ok=True)
        self.manifest = safe(self.work, "inventory.json")
        self.files = read(self.manifest) if self.manifest.exists() else {}

    def path(self, key):
        require(re.fullmatch("[a-f0-9]{64}-[1-9][0-9]*", key), "Неверный код листа")
        return safe(self.work, key + ".json")

    def records(self):
        seen = set()
        for info in self.files.values():
            for key in info["frames"]:
                if key not in seen:
                    seen.add(key)
                    yield read(self.path(key))

    def scan(self, limit=None):
        paths = sorted(
            p
            for p in self.root.rglob("*")
            if p.suffix.lower() in EXTENSIONS and p.is_file()
        )
        files = {}
        remaining = limit
        by_hash = {}
        for path in paths:
            name = path.relative_to(self.root).as_posix()
            safe(self.root, name)
            info = files[name] = {"frames": [], "pending": True}
            try:
                digest = sha(path)
                if digest in by_hash:
                    files[name] = dict(by_hash[digest], duplicate=True)
                    continue
                by_hash[digest] = info
                info["sha"] = digest
                prior = self.files.get(name, {})
                if (
                    prior.get("sha") == digest
                    and prior.get("complete")
                    and all(self.path(k).exists() for k in prior["frames"])
                ):
                    info.update(frames=prior["frames"], pending=False, complete=True)
                    continue
                if remaining == 0:
                    continue
                for n, im in pages(path):
                    key = f"{digest}-{n}"
                    target = self.path(key)
                    if not target.exists():
                        if remaining == 0:
                            break
                        write(
                            target,
                            dict(
                                id=key,
                                page=n,
                                status="pending",
                                passes=[],
                                **describe(im),
                            ),
                        )
                        if remaining is not None:
                            remaining -= 1
                    info["frames"].append(key)
                else:
                    require(info["frames"], "Пустой документ")
                    info.update(pending=False, complete=True)
            except (ImportError, MemoryError):
                raise
            except (
                OSError,
                ValueError,
                SyntaxError,
                RuntimeError,
                EOFError,
                Image.DecompressionBombError,
            ) as exc:
                # Ошибка одного повреждённого файла не останавливает всю опись.
                info["error"] = str(exc)
        self.files = files
        write(self.manifest, files)
        return self.report()

    def report(self):
        # Содержимое всех расшифровок большой серии не загружаем одновременно.
        records = [
            {k: r[k] for k in ("id", "size", "fingerprint", "status")}
            for r in self.records()
        ]
        return {
            "files": len(self.files),
            "incomplete": [n for n, f in self.files.items() if f["pending"]],
            "duplicates": [n for n, f in self.files.items() if f.get("duplicate")],
            "gaps": gaps(self.files),
            "similar": list(compare(records)),
            "frames": len(records),
            "statuses": dict(Counter(r["status"] for r in records)),
            "queue": [r["id"] for r in records if r["status"] not in ("read", "blank")],
        }

    def load(self, key):
        row = read(self.path(key))
        for name, info in self.files.items():
            if key in info["frames"]:
                path = safe(self.root, name)
                require(
                    f"{sha(path)}-{row['page']}" == key == row["id"],
                    "Изменён оригинал. Повторите inventory",
                )
                return row, next(pages(path, row["page"]))[1]
        raise ValueError("Кадра нет в текущей описи")


def tilt(im):
    import cv2
    import numpy as np

    small = im.convert("L")
    small.thumbnail((VISION_SIZE, VISION_SIZE))
    edges = cv2.Canny(np.array(small), 40, 150)
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 720,
        threshold=35,
        minLineLength=max(30, small.width // 10),
        maxLineGap=12,
    )
    angles = (
        []
        if lines is None
        else [
            math.degrees(math.atan2(y2 - y, x2 - x))
            for x, y, x2, y2 in lines.reshape(-1, 4)
            if x2 > x
        ]
    )
    return statistics.median([a for a in angles if abs(a) < 15] or [0])


def flatten(im, quad):
    import cv2
    import numpy as np

    require(
        len(quad) == 8 and all(0 <= v <= 1 for v in quad),
        "Задайте четыре угла в долях листа",
    )
    pts = np.float32(quad).reshape(4, 2) * np.float32(im.size)
    require(
        cv2.isContourConvex(pts) and cv2.contourArea(pts, oriented=True) > 10,
        "Углы от левого верхнего по часовой стрелке",
    )
    w, h = im.size
    matrix = cv2.getPerspectiveTransform(
        pts, np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    )
    return Image.fromarray(
        cv2.warpPerspective(np.array(im), matrix, (w, h), borderValue=(255, 255, 255))
    )


def variants(im, box=None, quad=None, deskew=False, split=False, zoom=1):
    if quad:
        im = flatten(im, quad)
    if deskew:
        angle = tilt(im)
        a = math.radians(abs(angle))
        w, h = im.size
        bounds(
            int(w * math.cos(a) + h * math.sin(a)) + 3,
            int(h * math.cos(a) + w * math.sin(a)) + 3,
        )
        im = im.rotate(
            angle, expand=True, resample=Image.Resampling.BICUBIC, fillcolor="white"
        )
    if split:
        for label, side in [("left", [0, 0, 0.52, 1]), ("right", [0.48, 0, 0.52, 1])]:
            yield from (
                (label + "-" + k, v)
                for k, v in variants(im.crop(region(im.size, side)), box, zoom=zoom)
            )
        return
    if box:
        im = im.crop(region(im.size, box))
    if zoom != 1:
        size = tuple(round(x * zoom) for x in im.size)
        bounds(*size)
        im = im.resize(size, Image.Resampling.LANCZOS)
    yield "base", im
    gray = im.convert("L")
    yield "gray", gray
    yield "contrast", ImageOps.autocontrast(gray, cutoff=0.3)
    yield "negative", ImageOps.invert(gray)
    clean = gray.filter(ImageFilter.MedianFilter(3))
    yield "clean", clean
    # Выравнивание фона по уменьшенной копии. Бледные штрихи могут исчезнуть.
    from PIL import ImageMath

    background = (
        clean.resize(tuple(max(1, v // 32) for v in im.size))
        .filter(ImageFilter.GaussianBlur(2))
        .resize(im.size)
    )
    flat = ImageMath.lambda_eval(
        lambda p: p["a"] * 240 / (p["b"] + 1), a=gray, b=background
    ).convert("L")
    yield "light", flat
    yield "bleed", flat.point(lambda v: min(255, max(0, 2 * v - 160)))
