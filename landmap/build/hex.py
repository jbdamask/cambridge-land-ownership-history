"""Hex tiles over the city outline, and in each era each tile's majority owner or shade.

The grid is laid in EPSG:26986: pointy-top hexagons of center-to-corner distance hex_radius_m
(config/map.json), axial coordinates `q`, `r` with the tile `q, r` centered at
x = radius * sqrt(3) * (q + r / 2), y = radius * 3/2 * r from the origin of that system. A tile is in the
grid when it overlaps the city outline with area, so the tiles cover the whole outline.

In each era a tile takes the owner, or the shade (condominium, fog, "not yet transcribed"), covering most
of its area among that era's lots and ground; an owner's area is the sum of its lots (each lot counted
under its `owner`). `share` is the winner's fraction of the whole tile's area. On a tie the owner or shade
whose key sorts first wins. A tile nothing in the era covers (streets, water) is left out of that era's
hex.json and drawn empty.

Reads: build/city.geojson, build/eras.json and each era's lots.geojson (with color_index, so colors runs
first). Writes: build/hex/grid.geojson and build/eras/<era>/hex.json (docs/DATA.md "Built files").
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Polygon, mapping, shape

from landmap.build import geo
from landmap.build import today as T

SHARE_DIGITS = 4  # significant digits, so a tile only slightly covered keeps a share above 0


def hexagon(q: int, r: int, radius: float) -> Polygon:
    cx = radius * math.sqrt(3) * (q + r / 2)
    cy = radius * 1.5 * r
    pts = [(cx + radius * math.cos(math.radians(60 * k + 30)), cy + radius * math.sin(math.radians(60 * k + 30)))
           for k in range(6)]
    return Polygon(pts + [pts[0]])


def grid(city, radius: float) -> list[tuple[str, Polygon]]:
    """Every tile overlapping `city` (EPSG:26986) with area, as ("q,r", hexagon), in order of r then q."""
    x0, y0, x1, y1 = city.bounds
    w = radius * math.sqrt(3)
    r_lo, r_hi = math.floor(y0 / (1.5 * radius)) - 1, math.ceil(y1 / (1.5 * radius)) + 1
    tiles = []
    for r in range(r_lo, r_hi + 1):
        q_lo = math.floor(x0 / w - r / 2) - 1
        q_hi = math.ceil(x1 / w - r / 2) + 1
        tiles.extend((q, r) for q in range(q_lo, q_hi + 1))
    polys = np.array([hexagon(q, r, radius) for q, r in tiles], dtype=object)
    shapely.prepare(city)
    hit = shapely.intersects(city, polys)
    keep = [i for i in np.flatnonzero(hit) if shapely.area(shapely.intersection(city, polys[i])) > 0]
    return [(f"{tiles[i][0]},{tiles[i][1]}", polys[i]) for i in keep]


def _key(p: dict) -> tuple[str, str | None]:
    shade = p.get("shade")
    return (shade, p.get("owner")) if shade == "owner" else (shade, None)


def majority(tiles: list[tuple[str, Polygon]], feats: list[dict], geoms: np.ndarray) -> dict[str, dict]:
    """Each tile's winner among the features (EPSG:26986 geometries in `geoms`)."""
    if not tiles or len(feats) == 0:
        return {}
    polys = np.array([t for _, t in tiles], dtype=object)
    tree = shapely.STRtree(polys)
    fi, ti = tree.query(geoms, predicate="intersects")
    areas = shapely.area(shapely.intersection(geoms[fi], polys[ti]))
    sums: dict[int, dict[tuple, float]] = {}
    for f, t, a in zip(fi, ti, areas):
        if a > 0:
            k = _key(feats[f]["properties"])
            sums.setdefault(int(t), {}).setdefault(k, 0.0)
            sums[int(t)][k] += float(a)
    color = {}
    for f in feats:
        p = f["properties"]
        if p.get("shade") == "owner":
            color.setdefault(p.get("owner"), p.get("color_index"))
    out = {}
    tile_area = {i: polys[i].area for i in sums}
    for t in sorted(sums):
        (shade, owner), a = min(sums[t].items(), key=lambda kv: (-kv[1], kv[0][0] or "", kv[0][1] or ""))
        out[tiles[t][0]] = {"shade": shade, "owner": owner, "color_index": color.get(owner) if owner else None,
                            "share": float(f"{min(1.0, a / tile_area[t]):.{SHARE_DIGITS}g}")}
    return out


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    out_dir = Path(out_dir)
    radius = float(geo.config()["hex_radius_m"])
    city_fc = geo.load(out_dir / "city.geojson")
    city = shapely.union_all(geo.to_map([shape(f["geometry"]) for f in city_fc["features"]]))
    tiles = grid(city, radius)
    wgs = geo.to_wgs84([t for _, t in tiles])
    T._write_json(out_dir / "hex" / "grid.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"hex": hid}, "geometry": mapping(g)} for (hid, _), g in zip(tiles, wgs)]})
    for e in geo.era_list(out_dir):
        feats = geo.features(out_dir, e["era"])
        if not geo.era_dir(out_dir, e["era"]).is_dir():
            continue
        T._write_json(geo.era_dir(out_dir, e["era"]) / "hex.json", majority(tiles, feats, geo.shapes_map(feats)))
