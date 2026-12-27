"""Автономная карта. Координаты не передаются внешним службам."""

import base64, io, json, math, zlib
from functools import lru_cache
from html import escape
from pathlib import Path
from PIL import Image, ImageDraw

W, H = 960, 390
MARGIN = 54
KM = 111.195
PAPER = "#f5eedb"
WATER = "#cfdee1"


@lru_cache(maxsize=1)
def layers():
    return json.loads(
        zlib.decompress(
            (Path(__file__).resolve().parents[1] / "assets/earth.dat").read_bytes()
        )
    )


def bounds(coords):
    # Разрез в самом большом промежутке долгот оставляет Чукотку и Аляску рядом.
    lons = sorted(lon % 360 for lat, lon in coords)
    end = max(range(len(lons)), key=lambda i: (lons[i] - lons[i - 1]) % 360)
    start = lons[end]
    span = max((x - start) % 360 for x in lons)
    center = (start + span / 2 + 180) % 360 - 180
    low, high = min(lat for lat, lon in coords), max(lat for lat, lon in coords)
    lat = (low + high) / 2
    aspect = max(0.04, math.cos(math.radians(lat)))
    scale = min(
        (W - 2 * MARGIN) / max(0.002, span * aspect),
        (H - 2 * MARGIN) / max(0.002, high - low),
    )
    if len(set(coords)) == 1:
        scale = 1200
    return center, lat, scale, aspect


@lru_cache(maxsize=24)
def terrain(center, lat, scale, aspect):
    # Отрисовываем основу один раз, независимо от числа событий в точке.
    # Контуры в тысячных долях градуса. Рамки отбрасывают невидимые объекты.
    factor = 2
    layer = Image.new("RGB", (W * factor, H * factor), WATER)
    pen = ImageDraw.Draw(layer)
    dx, dy = W / (2 * scale * aspect), H / (2 * scale)
    for name, objects in layers().items():
        for west, south, east, north, pts in objects:
            if north / 1000 < lat - dy or south / 1000 > lat + dy:
                continue
            for shift in (-360, 0, 360):
                lon = center + shift
                if east / 1000 < lon - dx or west / 1000 > lon + dx:
                    continue
                ring = [
                    (
                        (W / 2 + (x / 1000 - lon) * aspect * scale) * factor,
                        (H / 2 - (y / 1000 - lat) * scale) * factor,
                    )
                    for x, y in pts
                ]
                if name == "rivers_lake_centerlines":
                    pen.line(ring, fill="#92b7c2", width=3)
                else:
                    pen.polygon(
                        ring, fill=PAPER if name == "land" else WATER, outline="#aac5c3"
                    )
    for x in range(0, W, 96):
        pen.line([(x * factor, 0), (x * factor, H * factor)], fill="#d2d4c5")
    for y in range(0, H, 78):
        pen.line([(0, y * factor), (W * factor, y * factor)], fill="#d2d4c5")
    buf = io.BytesIO()
    layer.resize((W, H), Image.Resampling.LANCZOS).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def layout(coords):
    center, lat, scale, aspect = bounds(coords)
    labels = []
    for y, x in coords:
        px = W / 2 + ((x - center + 180) % 360 - 180) * aspect * scale
        py = H / 2 - (y - lat) * scale

        # Точка остаётся в исходной позиции. Сдвигаем только номер и
        # соединяем его выноской с местом события.
        def positions():
            yield px, py
            for radius in range(36, W, 20):
                for i in range(24):
                    angle = i * math.pi / 12
                    yield px + radius * math.cos(angle), py + radius * math.sin(angle)

        u, v = next(
            (
                (u, v)
                for u, v in positions()
                if 19 < u < W - 20
                and 22 < v < H - 34
                and all((u - a) ** 2 + (v - b) ** 2 > 36**2 for _, _, a, b in labels)
            ),
            (px, py),
        )
        labels.append((px, py, u, v))
    return labels, terrain(center, lat, scale, aspect), scale


def locator(coords):
    # Для локального масштаба показываем контекст крупнее района.
    # Географический центр рамки не является дополнительным событием.
    center, lat, _, aspect = bounds(coords)
    raw = terrain(center, lat, 10, aspect)
    return (
        f'<svg class="mr-region" viewBox="0 0 960 390" aria-label="Обзорная карта · центр рамки">'
        f'<image width="960" height="390" href="data:image/png;base64,{raw}"/>'
        '<circle cx="480" cy="195" r="24" style="fill:#ac4626;stroke:white;stroke-width:8"/></svg>'
        f"<div><small>Центр карты</small><br>{lat:.2f}° · {center:.2f}°</div>"
    )


def diagram(locations, links, scope):
    if not locations:
        return ""
    coords = [(v["lat"], v["lon"]) for v in locations.values()]
    points, background, scale = layout(coords)
    by = dict(zip(locations, points))
    steps = 10 ** math.floor(math.log10(125 * KM / scale))
    km = max(k * steps for k in [1, 2, 5] if k * steps <= 125 * KM / scale)
    width = km * scale / KM
    unit = f"{km:g} км" if km >= 1 else f"{km * 1000:g} м"
    inset = locator(coords) if scale > 30 else ""
    parts = [
        f'<svg viewBox="0 0 {W} {H}" role="group" aria-label="Карта мест и перемещений"><image width="{W}" height="{H}" href="data:image/png;base64,{background}"/>',
        f'<path d="M20 368v6h{width:.2f}v-6" stroke="#27483e" stroke-width="2" fill="none"/><text x="20" y="362">≈ {unit}</text><text x="930" y="30" text-anchor="end">С ↑</text>',
    ]
    for a, b in dict.fromkeys(links):
        if a not in by or b not in by:
            continue
        x, y = by[a][:2]
        u, v = by[b][:2]
        if math.hypot(x - u, y - v) < 3:
            continue
        # Изгиб разделяет встречные направления. Стрелка в середине не перекрыта номером.
        mid_x, mid_y = (x + u) / 2, (y + v) / 2
        cx, cy = mid_x + (v - y) * 0.11, mid_y - (u - x) * 0.11
        deg = math.degrees(math.atan2(v - y, u - x))
        parts.append(
            f'<path d="M{x:.2f} {y:.2f} Q{cx:.2f} {cy:.2f} {u:.2f} {v:.2f}" fill="none" stroke="#ab4b26" stroke-width="3"/><path transform="translate({(mid_x + cx) / 2:.2f} {(mid_y + cy) / 2:.2f}) rotate({deg:.2f})" d="M9 0L-8 -7L-5 0L-8 7Z" fill="#ab4b26"/>'
        )
    legend = []
    for n, (key, row) in enumerate(locations.items(), 1):
        x, y, u, v = by[key]
        title = escape(row["name"])
        if (x, y) != (u, v):
            parts.append(
                f'<path d="M{x:.2f} {y:.2f}L{u:.2f} {v:.2f}" stroke="#635742"/><circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="#543e24"/>'
            )
        parts.append(
            f'<a href="#{scope}-{n}"><title>{title}</title><circle cx="{u:.2f}" cy="{v:.2f}" r="16"/><text x="{u:.2f}" y="{v + 5:.2f}" text-anchor="middle">{n}</text></a>'
        )
        legend.append(
            f'<li id="{scope}-{n}"><b>{n}</b> {title} · {escape(row["precision"])}</li>'
        )
    parts.append("</svg>")
    return (
        '<div class="mr-map"><div class="mr-scroll">'
        + "".join(parts)
        + f'</div><div class="mr-geokey">{inset}<small>Natural Earth · север вверху · масштаб по центру. Стрелки показывают направление, без реконструкции пути.</small></div><ul>'
        + "".join(legend)
        + "</ul></div>"
    )
