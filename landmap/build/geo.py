"""Helpers the colors, hex, search and overlap modules share: config/map.json, the built era list, one
era's built files, and conversion between WGS84 and EPSG:26986 for many geometries at once.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import shape

from landmap import paths

MAP_CRS = 26986  # Massachusetts State Plane Mainland meters (docs/DATA.md "Coordinates")
WGS84_GRID = 1e-7  # degrees, about 1 cm: the precision built geometry is written at
CONFIG = paths.ROOT / "config" / "map.json"

_to_map = Transformer.from_crs(4326, MAP_CRS, always_xy=True)
_to_wgs = Transformer.from_crs(MAP_CRS, 4326, always_xy=True)


def config(p: Path | None = None) -> dict:
    return json.loads((p or CONFIG).read_text(encoding="utf-8"))


def load(p: Path, default=None):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else default


def era_list(out_dir: Path) -> list[dict]:
    return (load(Path(out_dir) / "eras.json") or {}).get("eras", [])


def era_dir(out_dir: Path, era: str) -> Path:
    return Path(out_dir) / "eras" / era


def to_map(geoms) -> np.ndarray:
    """WGS84 geometries to EPSG:26986, made valid so overlaps can be computed."""
    arr = np.asarray(shapely.transform(np.asarray(geoms, dtype=object),
                                       lambda c: np.column_stack(_to_map.transform(c[:, 0], c[:, 1]))), dtype=object)
    bad = ~shapely.is_valid(arr)
    if bad.any():
        arr[bad] = shapely.make_valid(arr[bad])
    return arr


def to_wgs84(geoms) -> np.ndarray:
    arr = shapely.transform(np.asarray(geoms, dtype=object),
                            lambda c: np.column_stack(_to_wgs.transform(c[:, 0], c[:, 1])))
    return shapely.set_precision(arr, WGS84_GRID)


def features(out_dir: Path, era: str) -> list[dict]:
    p = era_dir(out_dir, era) / "lots.geojson"
    return (load(p) or {}).get("features", [])


def shapes_map(feats: list[dict]) -> np.ndarray:
    return to_map([shape(f["geometry"]) for f in feats]) if feats else np.array([], dtype=object)


def by_lot(feats: list[dict], geoms: np.ndarray) -> dict[str, tuple[dict, object]]:
    """Lot features (kind `lot`) by lot id: the first feature's properties and the union of every polygon
    with that id (a city era can draw one map-lot ID as several polygons)."""
    parts: dict[str, list] = {}
    props: dict[str, dict] = {}
    for f, g in zip(feats, geoms):
        p = f["properties"]
        if p.get("kind") != "lot" or p.get("lot") is None:
            continue
        props.setdefault(p["lot"], p)
        parts.setdefault(p["lot"], []).append(g)
    return {lot: (props[lot], gs[0] if len(gs) == 1 else shapely.union_all(gs)) for lot, gs in parts.items()}
