"""Передача только проверенной выборки, без имён, дат, исходных шифров и адресов."""

import json
import tempfile
from xml.etree import ElementTree as ET

from evidence import require
from journeys import deceased, direct
from settlement import keyed

KML = "http://www.opengis.net/kml/2.2"
GPX = "http://www.topografix.com/GPX/1/1"


def review(data, book, selection):
    marks = keyed(data.get("marks", []))
    require(
        selection and len(selection) == len(set(selection)),
        "Нужен непустой список без повторов",
    )
    blocked = {}
    points = {}
    for i in selection:
        require(
            i in marks,
            "Для передачи нужен код из marks. Перенесите личное событие в реестр и проверьте допуск release · "
            + i,
        )
        r = marks[i]
        site = book.study.places[r["place"]]
        if not (
            direct(r)
            and deceased(book.people[r["person"]])
            and r.get("release") is True
        ):
            blocked[i] = (
                "Нужны личное подтверждение, документированная смерть и допуск release"
            )
        elif "lat" not in site:
            blocked[i] = "Нет координат"
        else:
            # Даже округлённую точку можно узнать. Включаем только после
            # проверки исследователем, что она обозначает поселение целиком.
            points[i] = [round(site["lon"], 2), round(site["lat"], 2)]
    lines = [
        [m["a"], m["b"]]
        for m in data.get("moves", [])
        if m.get("release") is True
        and m["category"] == "record"
        and m["a"] in points
        and m["b"] in points
    ]
    return {
        "blocked": blocked,
        "points": points,
        "lines": lines,
        "warning": "Проверьте, что по сочетанию мест нельзя узнать живущих. Линии условны, это не навигационные пути",
    }


def export(result, dest):
    require(
        not result["blocked"] and result["points"],
        "В выборке есть закрытые или неполные записи",
    )
    require(not dest.exists() and not dest.is_symlink(), "Нужен новый каталог")
    points = result["points"]
    features = []
    kml = ET.Element("kml", xmlns=KML)
    doc = ET.SubElement(kml, "Document")
    gpx = ET.Element("gpx", xmlns=GPX, version="1.1", creator="Genealogy")
    for n, (kind, coords) in enumerate(
        [("Point", [p]) for p in points.values()]
        + [("LineString", [points[a], points[b]]) for a, b in result["lines"]],
        1,
    ):
        single = kind == "Point"
        label = ("Точка " if single else "Условная связь ") + str(n)
        features.append(
            {
                "type": "Feature",
                "properties": {"name": label},
                "geometry": {
                    "type": kind,
                    "coordinates": coords[0] if single else coords,
                },
            }
        )
        mark = ET.SubElement(doc, "Placemark")
        ET.SubElement(mark, "name").text = label
        ET.SubElement(ET.SubElement(mark, kind), "coordinates").text = " ".join(
            f"{x},{y}" for x, y in coords
        )
        if single:
            x, y = coords[0]
            ET.SubElement(
                ET.SubElement(gpx, "wpt", lat=str(y), lon=str(x)), "name"
            ).text = label
        else:
            route = ET.SubElement(gpx, "rte")
            ET.SubElement(route, "name").text = label
            for x, y in coords:
                ET.SubElement(route, "rtept", lat=str(y), lon=str(x))
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        from pathlib import Path

        folder = Path(temp) / "atlas"
        folder.mkdir()
        (folder / "atlas.geojson").write_text(
            json.dumps(
                {"type": "FeatureCollection", "features": features}, ensure_ascii=False
            ),
            encoding="utf8",
        )
        for ext, root in [("kml", kml), ("gpx", gpx)]:
            ET.ElementTree(root).write(
                folder / ("atlas." + ext), encoding="utf-8", xml_declaration=True
            )
        folder.rename(dest)
    return {"features": len(features), "warning": result["warning"]}
