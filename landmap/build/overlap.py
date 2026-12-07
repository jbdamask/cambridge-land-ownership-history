"""Rule 8: for each of today's lots and each past era, the lots of that era it overlaps enough to list.

An older lot is listed for today's lot when (spec "What the user does" rule 8, acceptance 20):
- their overlap covers at least rule8_min_share (config/map.json) of today's lot's area, and
- the overlap, shrunk inward by the placement error of the sheet the older lot was drawn on (a negative
  buffer of that sheet's `residual_m`, in meters), still has area.

The placement error comes from each sheet's file, data/sheets/<era>/<sheet id>.json. An atlas era's lot
takes the sheet it was traced on (data/transcription/<era>/lots.geojson). A deed era's lot takes its
line's sheet (`line.era`, `line.sheet`: a 1930 atlas sheet or a recorded plan); a line drawn from the city's
parcels has none. A city era's lots are the city's parcels: no placement error, `sheet` null. A traced lot
whose sheet has no placement file is not listed, since its error is unknown.

Only `lot` features count (not ground). Every polygon of one lot id is taken together, for today's lot and
the older lot alike. All areas are computed in EPSG:26986.

Reads: build/eras.json, each era's lots.geojson, data/transcription/<era>/lots.geojson, data/sheets/.
Writes: build/overlap.json, `{"<today's lot id>": {"<past era>": [{"lot", "owner", "share", "sheet"}]}}`,
lots in order of share, largest first. A today's lot with nothing listed in an era has no key for that era,
and one with nothing listed in any era has no entry.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import shapely

from landmap.build import geo
from landmap.build import today as T

TODAY = T.ERA
SHARE_DIGITS = 4


def _residuals(data_dir: Path) -> dict[tuple[str, str], float]:
    out = {}
    for p in sorted(Path(data_dir).glob("sheets/*/*.json")):
        pl = geo.load(p) or {}
        if pl.get("sheet") and pl.get("residual_m") is not None and pl.get("transform"):
            out[(p.parent.name, pl["sheet"])] = float(pl["residual_m"])
    return out


def _traced_sheets(data_dir: Path, era: str) -> dict[str, str]:
    fc = geo.load(Path(data_dir) / "transcription" / era / "lots.geojson") or {}
    return {f["properties"]["lot"]: f["properties"]["sheet"] for f in fc.get("features", [])
            if f["properties"].get("kind") == "lot"}


def _sheet_error(era: dict, props: dict, traced: dict[str, str],
                 residuals: dict[tuple[str, str], float]) -> tuple[str | None, float | None]:
    """(sheet id or None, placement error in meters), or (sheet, None) when the error is unknown."""
    if era["kind"] == "city":
        return None, 0.0
    if era["kind"] == "deed":
        line = props.get("line") or {}
        if not line.get("sheet"):
            return None, 0.0
        return line["sheet"], residuals.get((str(line.get("era")), line["sheet"]))
    sheet = traced.get(props["lot"])
    return sheet, residuals.get((era["era"], sheet)) if sheet else None


def compute(data_dir: Path, out_dir: Path, min_share: float | None = None) -> dict[str, dict[str, list[dict]]]:
    if min_share is None:
        min_share = float(geo.config()["rule8_min_share"])
    eras = geo.era_list(out_dir)
    feats = geo.features(out_dir, TODAY)
    today = geo.by_lot(feats, geo.shapes_map(feats))
    t_ids = sorted(today)
    t_geoms = np.array([today[i][1] for i in t_ids], dtype=object)
    t_area = shapely.area(t_geoms)
    residuals = _residuals(data_dir)
    out: dict[str, dict[str, list[dict]]] = {}
    for e in eras:
        if e["era"] == TODAY:
            continue
        pf = geo.features(out_dir, e["era"])
        past = geo.by_lot(pf, geo.shapes_map(pf))
        if not past or not t_ids:
            continue
        traced = _traced_sheets(data_dir, e["era"]) if e["kind"] == "atlas" else {}
        p_ids = sorted(past)
        p_geoms = np.array([past[i][1] for i in p_ids], dtype=object)
        tree = shapely.STRtree(p_geoms)
        ti, pi = tree.query(t_geoms, predicate="intersects")
        inter = shapely.intersection(t_geoms[ti], p_geoms[pi])
        share = np.where(t_area[ti] > 0, shapely.area(inter) / np.where(t_area[ti] > 0, t_area[ti], 1), 0)
        for k in np.flatnonzero(share >= min_share):
            t, p = t_ids[ti[k]], p_ids[pi[k]]
            props = past[p][0]
            sheet, err = _sheet_error(e, props, traced, residuals)
            if err is None:
                continue
            if err > 0 and shapely.buffer(inter[k], -err).is_empty:
                continue
            out.setdefault(t, {}).setdefault(e["era"], []).append({
                "lot": p, "owner": props.get("owner"), "share": round(float(share[k]), SHARE_DIGITS), "sheet": sheet})
    for rows in out.values():
        for lst in rows.values():
            lst.sort(key=lambda r: (-r["share"], r["lot"]))
    return out


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    T._write_json(Path(out_dir) / "overlap.json", compute(data_dir, out_dir))
