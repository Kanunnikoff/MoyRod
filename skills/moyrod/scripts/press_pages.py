"""Извлечение страниц для личной библиотеки. Файлы источников не изменяются."""

import io
import posixpath
import shutil
import subprocess
from html.parser import HTMLParser
from urllib.parse import unquote
from zipfile import ZipFile

import plates
from defusedxml import ElementTree as ET
from evidence import require
from inventories import office
from PIL import Image, ImageOps
from pypdf import PdfReader
from reading import recognize

MAX_MEMBER = 24 * 1024 * 1024
MAX_BOOK = 256 * 1024 * 1024
MAX_PARTS = 10000
IMAGES = {".png", ".tiff", ".tif", ".jpg", ".jpeg", ".webp", ".bmp"}
ALL = IMAGES | {".pdf", ".djvu", ".djv", ".txt", ".html", ".htm", ".epub", ".docx"}
WHOLE = [0, 0, 1, 1]


class Content(HTMLParser):
    """Не загружаем внешнее содержимое и не сохраняем разметку из книги."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "head", "noscript"}:
            self.skip += 1
        if tag in {
            "p",
            "div",
            "h1",
            "h2",
            "h3",
            "section",
            "li",
            "tr",
            "br",
            "article",
        }:
            self.parts.append("\n")
        if tag in {"td", "th"}:
            self.parts.append("\t")
        if tag == "img" and not self.skip:
            self.parts.extend([" ", dict(attrs).get("alt") or "", " "])

    def handle_endtag(self, tag):
        if tag in {"script", "style", "head", "noscript"}:
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_text(text):
    parser = Content()
    parser.feed(text)
    parser.close()
    return "".join(parser.parts).strip()


def chapters(path):
    # Порядок файлов в ZIP часто не совпадает с порядком чтения EPUB.
    with ZipFile(path) as z:
        require(
            len(z.filelist) <= MAX_PARTS and len(set(z.namelist())) == len(z.filelist),
            "Проверьте состав EPUB",
        )
        remaining = MAX_BOOK

        def read(name):
            nonlocal remaining
            info = z.getinfo(name)
            require(
                not info.flag_bits & 1 and info.file_size <= min(remaining, MAX_MEMBER),
                "Защищённый или слишком большой компонент EPUB",
            )
            remaining -= info.file_size
            return z.read(info)

        root = ET.fromstring(read("META-INF/container.xml"))
        opf = next(iter(root.iterfind(".//{*}rootfile")), None)
        require(opf is not None, "Нет описания EPUB")
        name = opf.attrib["full-path"]
        package = ET.fromstring(read(name))
        files = {
            i.attrib["id"]: i.attrib["href"]
            for i in package.findall(".//{*}manifest/{*}item")
        }
        for ref in package.findall(".//{*}spine/{*}itemref"):
            link = unquote(files[ref.attrib["idref"]].split("#")[0])
            part = posixpath.normpath(posixpath.join(posixpath.dirname(name), link))
            require(
                not part.startswith(("../", "/"))
                and ":" not in part
                and "\\" not in part,
                "Неожиданный путь в EPUB",
            )
            yield part, html_text(read(part).decode("utf-8-sig"))


def djvu(tool, path, *args):
    program = shutil.which(tool)
    require(program is not None, "Установите DjVuLibre для " + tool)
    return subprocess.run(
        [program, *args, str(path.resolve())],
        check=True,
        timeout=90,
        capture_output=True,
    ).stdout


def raster(path, page):
    if path.suffix.lower() in {".djvu", ".djv"}:
        data = djvu("ddjvu", path, "-format=ppm", f"-page={page}", "-size=3000x4000")
        with Image.open(io.BytesIO(data)) as im:
            plates.bounds(*im.size)
            return im.convert("RGB")
    return next(plates.pages(path, page))[1]


def areas(options, page):
    layout = options.get("layout", {}).get(str(page))
    if layout is not None:
        require(
            isinstance(layout, list) and 0 < len(layout) <= 64,
            "Укажите области в порядке чтения",
        )
        return layout
    n = options.get("columns", 1)
    require(type(n) is int and 1 <= n <= 12, "Укажите от одной до двенадцати колонок")
    return [{"box": [i / n, 0, 1 / n, 1], "role": "колонка"} for i in range(n)]


def newspaper(im, options, page, models, lang):
    # Координаты храним в долях исходного листа. После поворота строки
    # относятся к выровненной вырезке, для оригинала оставляем рамку колонки.
    blocks = []
    for area in areas(options, page):
        box = area["box"]
        clip = im.crop(plates.region(im.size, box))
        role = area.get("role", "текст")
        block = {"role": role, "box": box, "lines": []}
        if role == "фото":
            blocks.append(block)
            continue
        if models is not None:
            deskew = options.get("deskew", False)
            variant = options.get("variant", "contrast")
            block.update(variant=variant, deskew=deskew)
            require(
                variant
                in {"base", "contrast", "clean", "gray", "negative", "light", "bleed"},
                "Неизвестный вариант обработки",
            )
            variants = plates.variants(clip, deskew=deskew)
            work = next((image for key, image in variants if key == variant), None)
            require(work is not None, "Нет заданного варианта")
            if role == "таблица":
                work = ImageOps.autocontrast(work.convert("L"))
            try:
                result = recognize(work, models, lang)
            except ValueError as error:
                if str(error) != "Нет прочитанных строк":
                    raise
                block["unread"] = True
            else:
                block.update(result)
                for line in block["lines"]:
                    if not deskew:
                        x, y, w, h = line["box"]
                        line["original"] = [
                            box[0] + x * box[2],
                            box[1] + y * box[3],
                            w * box[2],
                            h * box[3],
                        ]
        else:
            block["unread"] = True
        blocks.append(block)
    raw = "\n\n".join("\n".join(line["literal"] for line in b["lines"]) for b in blocks)
    return raw, blocks


def extract(path, options, models=None, lang="rus"):
    ext = path.suffix.lower()
    require(
        ext in ALL and path.is_file() and not path.is_symlink(),
        "Проверьте тип и путь документа",
    )
    if ext in {".txt", ".htm", ".html", ".docx", ".epub"}:
        require(path.stat().st_size <= MAX_BOOK, "Разделите большой текстовый документ")
        if ext == ".docx":
            for loc, values in office(path):
                yield str(loc), "\t".join(values), []
        elif ext == ".epub":
            for loc, body in chapters(path):
                yield loc, body, []
        else:
            data = path.read_text(encoding=options.get("encoding", "utf-8-sig"))
            for i, part in enumerate(data.split("\f"), 1):
                yield str(i), part if ext == ".txt" else html_text(part), []
        return
    if ext in IMAGES:
        require(not options.get("force_ocr") or models, "Укажите папку моделей")
        for page, im in plates.pages(path):
            yield str(page), *newspaper(im, options, page, models, lang)
        return
    pdf = PdfReader(path) if ext == ".pdf" else None
    if pdf is not None:
        require(not pdf.is_encrypted, "Не обрабатываем защищённый PDF")
        count = len(pdf.pages)
    else:
        count = int(djvu("djvused", path, "-e", "n"))
    require(0 < count <= MAX_PARTS, "Проверьте число страниц")
    for i in range(1, count + 1):
        if pdf is not None:
            body = pdf.pages[i - 1].extract_text() or ""
        else:
            body = djvu("djvutxt", path, f"-page={i}").decode("utf8").rstrip("\f")
        blocks = []
        if not body.strip() or options.get("force_ocr"):
            if models:
                original = body
                body, blocks = newspaper(raster(path, i), options, i, models, lang)
                if original:
                    blocks.append({"role": "исходный текстовый слой", "text": original})
            else:
                require(not options.get("force_ocr"), "Укажите папку моделей")
        yield str(i), body, blocks
