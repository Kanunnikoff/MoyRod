"""Печатный блок и разворот обложки. Исходное электронное издание сохраняется."""

import argparse
import io
import json
import os
import tempfile
from html import escape
from pathlib import Path

from book import read_project, text
from evidence import require
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import RectangleObject
from workspace import locked

MM = 72 / 25.4
SIZES = {"a4": (297, 210), "album": (300, 240), "a3": (420, 297)}
STYLES = {
    "forest": ("#103a32", "#e8c67c", "#fffdf6"),
    "wine": ("#502338", "#f0cd8c", "#fcf7ef"),
    "ink": ("#192b43", "#c6d4e9", "#ffffff"),
}


def jacket(title, subtitle, theme, size, bleed, spine, art):
    w, h = size
    color, gold, paper = STYLES[theme]
    full = 2 * w + 2 * bleed + spine
    height = h + 2 * bleed
    css = f"""
    @page{{size:{full}mm {height}mm;margin:0}}
    *{{box-sizing:border-box}}
    body{{margin:0;color:{paper};background:{color};font:16pt Georgia,serif;print-color-adjust:exact;-webkit-print-color-adjust:exact}}
    main{{display:flex;position:absolute;left:{bleed}mm;top:{bleed}mm}}
    section{{width:{w}mm;height:{h}mm;padding:10mm;text-align:center}}
    article{{height:100%;border:1pt solid {gold};outline:.3pt solid {gold};outline-offset:2mm;display:flex;flex-direction:column;justify-content:center;align-items:center}}
    .tree{{width:122mm;height:88mm;object-fit:cover;border-radius:60mm 60mm 1mm 1mm;border:1.5pt solid {gold};margin-bottom:7mm}}
    h1{{font-size:32pt;font-weight:normal;margin:4mm auto;max-width:90%;overflow-wrap:anywhere}}
    p{{margin:0;color:{gold};font-size:13pt;letter-spacing:3pt;text-transform:uppercase}}
    aside{{width:{spine}mm;height:{h}mm;display:flex;align-items:center;justify-content:center;writing-mode:vertical-rl;letter-spacing:4pt;color:{gold};font-size:12pt}}
    .seal{{border:1pt solid {gold};display:grid;place-items:center;width:30mm;height:30mm;border-radius:50%;font-size:23pt;color:{gold};margin:6mm}}
    .subtitle{{max-width:85%;overflow-wrap:anywhere;font-style:italic}}
    """
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><style>{css}</style><main>
    <section><article><div class="seal">МР</div><p>Мой Род</p></article></section>
    <aside>{"МОЙ РОД" if spine >= 9 else ""}</aside>
    <section><article><img class="tree" src="{art}" alt=""><p>Семейный архив</p>
    <h1>{escape(title)}</h1><div class="subtitle">{escape(subtitle)}</div></article></section></main></html>"""


def page_box(page, width, height, bleed):
    page.mediabox = RectangleObject(
        [0, 0, (width + 2 * bleed) * MM, (height + 2 * bleed) * MM]
    )
    page.bleedbox = page.mediabox
    page.trimbox = RectangleObject(
        [bleed * MM, bleed * MM, (width + bleed) * MM, (height + bleed) * MM]
    )


def resource(parent, key):
    # Индексный доступ pypdf раскрывает косвенные ссылки словаря PDF.
    if key not in parent:
        return {}
    return parent[key]


def compose(raw, dest, size, bleed, inside, outside, multiple):
    reader = PdfReader(io.BytesIO(raw))
    w, h = size
    writer = PdfWriter()
    minimum = 1
    fonts = set()
    low = []
    for i, page in enumerate(reader.pages):
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        # Оставляем место для переплёта с разных сторон лицевого и оборотного листа.
        scale = min(
            (w - inside - outside) * MM / width, (h - 2 * outside) * MM / height
        )
        require(scale > 0, "Слишком широкие поля")
        minimum = min(minimum, scale)
        x = (bleed + (outside if i % 2 else inside)) * MM + (
            (w - inside - outside) * MM - width * scale
        ) / 2
        y = (bleed + h / 2) * MM - height * scale / 2
        target = writer.add_blank_page(
            width=(w + 2 * bleed) * MM, height=(h + 2 * bleed) * MM
        )
        page_box(target, w, h, bleed)
        page.pop("/Annots", None)
        target.merge_transformed_page(
            page, Transformation().scale(scale).translate(x, y)
        )
        resources = page["/Resources"]
        for obj in (
            resources.get("/Font", {}).get_object().values()
            if "/Font" in resources
            else []
        ):
            font = obj.get_object()
            for child in font.get("/DescendantFonts", [obj]):
                child = child.get_object()
                descriptor = resource(child, "/FontDescriptor")
                if child.get("/Subtype") != "/Type3" and not any(
                    k in descriptor for k in ("/FontFile", "/FontFile2", "/FontFile3")
                ):
                    fonts.add(str(font.get("/BaseFont", "?")))
        # Консервативная оценка для растров во всю полосу. Маленькая
        # иллюстрация может иметь достаточную плотность при реальном размере.
        objects = resource(resources, "/XObject")
        for obj in objects.values():
            image = obj.get_object()
            if (
                image.get("/Subtype") == "/Image"
                and image["/Width"] * 72 / (width * scale) < 300
            ):
                low.append(i + 1)
                break
    original = len(reader.pages)
    for _ in range(-original % multiple):
        blank = writer.add_blank_page(
            width=(w + 2 * bleed) * MM, height=(h + 2 * bleed) * MM
        )
        page_box(blank, w, h, bleed)
    writer.write(str(dest))
    return {
        "pages": original,
        "printed": len(writer.pages),
        "added": len(writer.pages) - original,
        "estimated_body_pt": round(minimum * 13.5, 1),
        "fonts_to_check": sorted(fonts),
        "check_if_full_width": low,
    }


def press(
    root,
    dest,
    browser=None,
    theme="forest",
    size="a4",
    bleed=3,
    spine=0,
    inside=16,
    outside=10,
    multiple=2,
    subtitle="Семейная летопись",
):
    require(not dest.exists() and not dest.is_symlink(), "Нужна новая папка")
    require(
        0 <= bleed <= 10
        and 0 <= spine <= 100
        and 6 <= outside <= inside <= 40
        and multiple in (1, 2, 4, 8, 16),
        "Уточните размеры в миллиметрах и кратность",
    )
    w, h = SIZES[size]
    text(subtitle)
    with locked(root), tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp) / "press"
        folder.mkdir()
        book, _ = read_project(root)
        html = book.html()
        cover = jacket(
            book.d["title"], subtitle, theme, (w, h), bleed, spine, book.background()
        )
        color, _, paper = STYLES[theme]
        with sync_playwright() as api:
            chromium = api.chromium.launch(executable_path=browser)
            page = chromium.new_page(
                offline=True, viewport={"width": 1200, "height": 840}
            )
            page.emulate_media(media="print")
            page.set_content(html)
            page.add_style_tag(
                content=f":root{{--paper:{paper};--forest:{color}}} .tree header a,.tree footer a,.tree footer span:last-child,.back,.screen{{display:none!important}} a{{color:{color};text-decoration:none}}"
            )
            require(
                not page.evaluate(
                    "async()=>{await document.fonts.ready;return audit()}"
                ),
                "Сверьте книгу перед печатью",
            )
            raw = page.pdf(
                prefer_css_page_size=True, print_background=True, tagged=False
            )
            page.set_content(cover)
            require(
                page.evaluate(
                    "async()=>{await document.fonts.ready;let a=document.querySelector('section:last-child article');return a.scrollHeight<=a.clientHeight+1 && a.querySelector('img').naturalWidth>0 && a.querySelector('img').height>300}"
                ),
                "Сократите название или подзаголовок",
            )
            wrap = PdfReader(
                io.BytesIO(
                    page.pdf(
                        prefer_css_page_size=True, print_background=True, tagged=False
                    )
                )
            )
            chromium.close()
        require(len(wrap.pages) == 1, "Разворот не поместился")
        writer = PdfWriter()
        page_box(writer.add_page(wrap.pages[0]), 2 * w + spine, h, bleed)
        writer.write(str(folder / "cover.pdf"))
        report = compose(
            raw, folder / "block.pdf", (w, h), bleed, inside, outside, multiple
        )
        for name, expected in (("cover", 2 * w + spine), ("block", w)):
            pdf = PdfReader(folder / (name + ".pdf"), strict=True)
            require(
                not pdf.attachments
                and all(
                    abs(float(p.trimbox.width) / MM - expected) < 0.01
                    and abs(float(p.trimbox.height) / MM - h) < 0.01
                    and not p.get("/Annots")
                    for p in pdf.pages
                ),
                "Ошибка проверки печатных листов",
            )
        report.update(
            trim_mm=[w, h],
            bleed_mm=bleed,
            spine_mm=spine,
            inside_mm=inside,
            outside_mm=outside,
            theme=theme,
            cover_mm=[2 * w + spine + 2 * bleed, h + 2 * bleed],
            note="RGB. До тиража согласовать профиль, корешок, размеры и пробный оттиск. Проверить иллюстрации на перечисленных полосах.",
        )
        (folder / "proof.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
        )
        require(not dest.exists() and not dest.is_symlink(), "Каталог занят")
        folder.rename(dest)
        return report


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dest", type=Path)
    cli.add_argument("--size", choices=SIZES, default="a4")
    cli.add_argument("--theme", choices=STYLES, default="forest")
    cli.add_argument("--browser")
    cli.add_argument("--subtitle", default="Семейная летопись")
    for name, value in (("bleed", 3), ("spine", 0), ("inside", 16), ("outside", 10)):
        cli.add_argument("--" + name, type=float, default=value)
    cli.add_argument("--multiple", type=int, default=2)
    try:
        print(json.dumps(press(**vars(cli.parse_args())), ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError) as e:
        cli.error(str(e))


if __name__ == "__main__":
    main()
