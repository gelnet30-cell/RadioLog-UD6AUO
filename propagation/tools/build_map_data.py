#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Готовит упрощённые контуры субъектов РФ для встраивания в отчёт.

Источник: https://github.com/imsha/russia_geojson_regions_2021 (ru.json).
Выход: map_data.json в папке проекта.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = Path(__file__).resolve().parent.parent
URL = "https://raw.githubusercontent.com/imsha/russia_geojson_regions_2021/master/ru.json"
TOLERANCE = 0.10          # градусы, упрощение контуров
LON_MIN, LON_MAX = 15.0, 192.0
LAT_MAX, LAT_MIN = 82.0, 40.0
W, H = 1000, 520

ALIASES = {
    "Кемеровская область - Кузбасс": "Кемеровская область",
    "Еврейская АО": "Еврейская автономная область",
    "Ненецкий АО": "Ненецкий автономный округ",
    "Ханты-Мансийский АО — Югра": "Ханты-Мансийский автономный округ — Югра",
    "Чукотский АО": "Чукотский автономный округ",
    "Ямало-Ненецкий АО": "Ямало-Ненецкий автономный округ",
}


def norm_lon(lon: float) -> float:
    while lon < LON_MIN:
        lon += 360
    while lon > LON_MAX:
        lon -= 360
    return lon


def project(lon: float, lat: float) -> tuple[float, float]:
    x = (norm_lon(lon) - LON_MIN) / (LON_MAX - LON_MIN) * W
    y = (LAT_MAX - lat) / (LAT_MAX - LAT_MIN) * H
    return round(x, 1), round(y, 1)


def perp_dist(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0 and dy == 0:
        return ((p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return ((p[0] - (a[0] + t * dx)) ** 2 + (p[1] - (a[1] + t * dy)) ** 2) ** 0.5


def simplify(points: list, tol: float) -> list:
    if len(points) < 3:
        return points
    dmax, index = 0.0, 0
    for i in range(1, len(points) - 1):
        d = perp_dist(points[i], points[0], points[-1])
        if d > dmax:
            dmax, index = d, i
    if dmax <= tol:
        return [points[0], points[-1]]
    left = simplify(points[: index + 1], tol)
    right = simplify(points[index:], tol)
    return left[:-1] + right


def main() -> int:
    print("Скачивание GeoJSON ...")
    req = urllib.request.Request(URL, headers={"User-Agent": "ham-propagation-ru/1.0"})
    data = json.load(urllib.request.urlopen(req, timeout=90))

    out = []
    used = set()
    for feature in data.get("features", []):
        props = feature.get("properties", {})
        raw_name = props.get("name", "")
        name = ALIASES.get(raw_name, raw_name)
        geom = feature.get("geometry", {})
        gtype = geom.get("type")
        coords = geom.get("coordinates", [])
        polygons = coords if gtype == "MultiPolygon" else [coords] if gtype == "Polygon" else []

        rings = []
        for polygon in polygons:
            for ring in polygon:
                pts = [(norm_lon(float(p[0])), float(p[1])) for p in ring]
                # убираем микро-дырки и выбросы
                if len(pts) < 4:
                    continue
                pts = simplify(pts, TOLERANCE)
                if len(pts) < 3:
                    continue
                projected = [project(lon, lat) for lon, lat in pts]
                # замыкание
                if projected[0] != projected[-1]:
                    projected.append(projected[0])
                rings.append(projected)
        if not rings:
            continue
        used.add(name)
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        out.append({
            "region": name,
            "d": " ".join("M" + " L".join(f"{x},{y}" for x, y in r) + " Z" for r in rings),
            "c": [round(sum(xs) / len(xs), 1), round(sum(ys) / len(ys), 1)],
        })

    # Севастополь отдельным маркером (в наборе полигонов отсутствует)
    known = {r["name"] for r in json.loads((BASE / "regions.json").read_text(encoding="utf-8"))}
    sevastopol = next(r for r in json.loads((BASE / "regions.json").read_text(encoding="utf-8"))
                      if r["name"] == "Севастополь")
    out.append({
        "region": "Севастополь",
        "d": "",
        "c": list(project(sevastopol["lon"], sevastopol["lat"])),
        "point": True,
    })

    missing = sorted(known - used - {"Севастополь"})
    if missing:
        print("Внимание, нет контуров для:", ", ".join(missing))

    target = BASE / "map_data.json"
    target.write_text(json.dumps({"w": W, "h": H, "paths": out}, ensure_ascii=False,
                                 separators=(",", ":")), encoding="utf-8")
    print(f"Записано {len(out)} контуров -> {target} ({target.stat().st_size // 1024} КБ)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
