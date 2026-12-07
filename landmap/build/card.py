"""The owner card's lookup files: one small file per grid cell, so a lot click fetches only the ground it
needs (spec "What the user does" item 7, acceptance 34: at most 2 MB before the card lists every era).

The card asks, for every era, what lies under the point clicked (or the lot picked, or the lots rule 8 lists
for today's lot), with each one's owner, source and note records, the era on show's lot details, rule 8's
rows and the chains of title. Reading every era's lots, owners, sources and notes for that was 165 MB on the
build of 2026-12-07. Here the city is cut into cells of `card_cell_deg` (config/map.json, [lon, lat] degrees)
and each cell's file holds, for every era, only what a point inside the cell can need:

- every `lot` and `ground` feature whose polygon touches the cell (a little widened, `EDGE_DEG`), and every
  name point within `POINT_MARGIN_DEG` of it, in the era's file order (the card takes a lot before ground,
  and the first it finds, as map.js does);
- today's lots of the cell: today's lots whose polygon touches it and today's lots of every address whose
  search point (search.json `addresses`) lies in it, since an address search opens the card there;
- for each of those, the lots overlap.json lists in every past era (properties only when their polygon does
  not touch the cell) and its rows;
- each feature's owner records (name, co-owner and only the sources the card can open), its source and note,
  the unit sources that carry `name_from` or `links`, the other year's row each same-deed link names, a city
  lot's details, and the chain of title of each of today's
  lots of the cell and of each deed era feature's `chain`, with the deed sources those chains name.

A polygon whose bounding box leaves the widened cell is clipped to it: the card only tests whether the point,
which lies inside the cell, is inside it. Identical polygons (a deed era draws today's lot polygons) are
written once per file.

Writes build/card/index.json, {"cell": [dlon, dlat], "files": <how many cell files>}, and
build/card/<ix>_<iy>.json for every cell anything touches, where ix = floor(lon / dlon) and iy = floor(lat / dlat);
a cell nothing touches has no file:
  {"cell", "geometries": [GeoJSON geometry, ...],
   "eras": {"<era>": {"features": [{"g": <index into geometries, or null>, "properties": {...}}],
                      "owners": {}, "sources": {}, "notes": {}, "details": {"<lot id>": {...}} or null,
                      "details_head": {"source", "parcels"} or null}},
   "overlap": {"<today's lot id>": rows as in overlap.json},
   "chains": {"<today's lot id>": chain as in chains.json}}
"""
from __future__ import annotations

import json
import math
import shutil
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely
import shapely.errors
from shapely.geometry import box, mapping, shape

from landmap.build import geo
from landmap.build import today as T

TODAY = T.ERA
EDGE_DEG = 1e-5  # about 1 m: a polygon is clipped to its cell widened by this, so a point in the cell is never on a cut
POINT_MARGIN_DEG = 3e-4  # about 25 m: a name point's marker can be clicked from a neighboring cell
COORD_DIGITS = 7  # WGS84 degrees, as geo.WGS84_GRID


def cell_size(config: dict | None = None) -> tuple[float, float]:
    dx, dy = (config or geo.config())["card_cell_deg"]
    return float(dx), float(dy)


def cell_of(lon: float, lat: float, size: tuple[float, float]) -> tuple[int, int]:
    """The cell a point lies in, computed as the browser computes it (web/js/sources.js `cellOf`)."""
    return math.floor(lon / size[0]), math.floor(lat / size[1])


def cell_id(c: tuple[int, int]) -> str:
    return f"{c[0]}_{c[1]}"


def _cell_box(c: tuple[int, int], size: tuple[float, float], pad: float) -> tuple[float, float, float, float]:
    return (c[0] * size[0] - pad, c[1] * size[1] - pad, (c[0] + 1) * size[0] + pad, (c[1] + 1) * size[1] + pad)


def _cells_over(bounds, size, pad) -> list[tuple[int, int]]:
    x0, y0, x1, y1 = bounds
    return [(ix, iy) for ix in range(math.floor((x0 - pad) / size[0]), math.floor((x1 + pad) / size[0]) + 1)
            for iy in range(math.floor((y0 - pad) / size[1]), math.floor((y1 + pad) / size[1]) + 1)]


def _round(coords):
    if isinstance(coords, (int, float)):
        return round(coords, COORD_DIGITS)
    return [_round(c) for c in coords]


def _clipped(g, b) -> dict | None:
    """The polygonal part of g inside box b, as a GeoJSON geometry, or None when nothing is left."""
    part = shapely.clip_by_rect(g, *b)
    polys = [p for p in shapely.get_parts(part) if p.geom_type in ("Polygon", "MultiPolygon") and not p.is_empty]
    flat = [q for p in polys for q in (p.geoms if p.geom_type == "MultiPolygon" else [p])]
    if not flat:
        return None
    m = mapping(flat[0] if len(flat) == 1 else shapely.MultiPolygon(flat))
    return {"type": m["type"], "coordinates": _round(m["coordinates"])}


class _Era:
    """One era's built files, and which of its features touch which cells."""

    def __init__(self, out_dir: Path, era: dict, size):
        self.era = era
        d = geo.era_dir(out_dir, era["era"])
        self.features = geo.features(out_dir, era["era"])
        self.owners = geo.load(d / "owners.json") or {}
        self.sources = geo.load(d / "sources.json") or {}
        self.notes = geo.load(d / "notes.json") or {}
        det = geo.load(d / "details.json")
        self.details = det.get("lots", {}) if det else None
        self.details_head = {"source": det.get("source"), "parcels": det.get("parcels")} if det else None
        self.by_lot: dict[str, list[int]] = defaultdict(list)
        for i, f in enumerate(self.features):
            if f["properties"].get("lot") is not None:
                self.by_lot[f["properties"]["lot"]].append(i)
        self.shapes = [shape(f["geometry"]) if f.get("geometry") else None for f in self.features]
        # cell -> {feature index: geometry to write (the file's own, or clipped), or None for a name point}
        self.touch: dict[tuple[int, int], dict[int, dict | None]] = defaultdict(dict)
        for i, (f, g) in enumerate(zip(self.features, self.shapes)):
            if g is None or g.is_empty:
                continue
            if g.geom_type == "Point":
                for c in _cells_over(g.bounds, size, POINT_MARGIN_DEG):
                    self.touch[c][i] = f["geometry"]
                continue
            for c in _cells_over(g.bounds, size, EDGE_DEG):
                b = _cell_box(c, size, EDGE_DEG)
                try:
                    if not shapely.intersects(g, box(*b)):
                        continue
                except shapely.errors.GEOSException:
                    pass  # an invalid polygon: keep it for every cell its bounding box covers
                gb = g.bounds
                inside = gb[0] >= b[0] and gb[1] >= b[1] and gb[2] <= b[2] and gb[3] <= b[3]
                geom = f["geometry"] if inside else _clipped(g, b)
                if geom is not None:
                    self.touch[c][i] = geom


def _owner_record(rec: dict, era: str, lots: set[str]) -> dict:
    """An owner record as the card reads it: name, co-owner, and the sources it can open for these lots
    (the one `<era>:<lot>:` names for each lot, and the record's first, which the card falls back on)."""
    srcs = rec.get("sources") or []
    keep = [s for s in srcs if any(s.startswith(f"{era}:{lot}:") for lot in lots)]
    if srcs and srcs[0] not in keep:
        keep.insert(0, srcs[0])
    return {"id": rec.get("id"), "era": rec.get("era"), "name": rec.get("name"), "co_owner": rec.get("co_owner"),
            "color_index": rec.get("color_index"), "sources": keep}


def _cell_file(c, size, eras: list[_Era], addr_lots: dict, overlap: dict, chains: dict) -> dict | None:
    today = next((e for e in eras if e.era["era"] == TODAY), None)
    picked: dict[str, dict[int, dict | None]] = {}  # era -> feature index -> geometry or None
    for e in eras:
        picked[e.era["era"]] = dict(e.touch.get(c, {}))
    today_lots: list[str] = []
    if today is not None:
        for i in picked[TODAY]:
            lot = today.features[i]["properties"].get("lot")
            if today.features[i]["properties"].get("kind") == "lot" and lot is not None and lot not in today_lots:
                today_lots.append(lot)
        for lot in addr_lots.get(c, []):
            if lot not in today_lots:
                today_lots.append(lot)
            for i in today.by_lot.get(lot, []):
                picked[TODAY].setdefault(i, None)
    ov = {lot: overlap[lot] for lot in today_lots if lot in overlap}
    by_era = {e.era["era"]: e for e in eras}
    for rows in ov.values():
        for era, lst in rows.items():
            e = by_era.get(era)
            if e is None:
                continue
            for r in lst:
                for i in e.by_lot.get(r["lot"], []):
                    picked[era].setdefault(i, None)
    if not any(picked.values()):
        return None

    chain_ids = list(today_lots)
    for e in eras:
        if e.era["kind"] != "deed":
            continue
        for i in picked[e.era["era"]]:
            ch = e.features[i]["properties"].get("chain")
            if ch and ch not in chain_ids:
                chain_ids.append(ch)
    ch_out = {lot: chains[lot] for lot in chain_ids if lot in chains}
    deed_sources: dict[str, set[str]] = defaultdict(set)
    for ch in ch_out.values():
        for d in (ch.get("deeds") or []) + (ch.get("pending") or []):
            if d.get("source"):
                deed_sources[str(d["source"]).split(":")[0]].add(d["source"])

    geoms: list[dict] = []
    gindex: dict[str, int] = {}
    out_eras = {}
    for e in eras:
        era = e.era["era"]
        idx = sorted(picked[era])
        if not idx and not deed_sources.get(era):
            continue
        feats, owners, srcs, notes, details = [], {}, {}, {}, {}
        lots = {e.features[i]["properties"]["lot"] for i in idx if e.features[i]["properties"].get("lot") is not None}
        for i in idx:
            p = e.features[i]["properties"]
            geom = picked[era][i]
            g = None
            if geom is not None and geom.get("type") != "Point":  # the card finds a name point by its id
                key = json.dumps(geom, separators=(",", ":"))
                if key not in gindex:
                    gindex[key] = len(geoms)
                    geoms.append(geom)
                g = gindex[key]
            feats.append({"g": g, "properties": p})
            for oid in (p.get("owners") or []) + ([p["owner"]] if p.get("owner") else []):
                if oid in e.owners and oid not in owners:
                    owners[oid] = _owner_record(e.owners[oid], era, lots)
            if p.get("source") in e.sources:
                s = e.sources[p["source"]]
                srcs[p["source"]] = s
                for u in s.get("units") or []:
                    us = e.sources.get(u.get("source"))
                    if us and (us.get("name_from") or us.get("links")):
                        srcs[u["source"]] = us
                    if u.get("note") in e.notes:
                        notes[u["note"]] = e.notes[u["note"]]
            if p.get("note") in e.notes:
                notes[p["note"]] = e.notes[p["note"]]
            if e.details is not None and p.get("kind") == "lot" and p.get("lot") in e.details:
                details[p["lot"]] = e.details[p["lot"]]
        for rec in owners.values():
            for sid in rec["sources"]:
                if sid in e.sources:
                    srcs.setdefault(sid, e.sources[sid])
        for sid in deed_sources.get(era, ()):
            if sid in e.sources:
                srcs.setdefault(sid, e.sources[sid])
        out_eras[era] = {"features": feats, "owners": owners, "sources": srcs, "notes": notes,
                         "details": details if e.details is not None else None, "details_head": e.details_head}
    # a city row's same-deed links open the other year's row: bring those rows too
    for era, oe in list(out_eras.items()):
        for s in list(oe["sources"].values()):
            for link in s.get("links") or []:
                other = by_era.get(link.get("era"))
                if other is None or link.get("source") not in other.sources:
                    continue
                if link["era"] not in out_eras:
                    out_eras[link["era"]] = {"features": [], "owners": {}, "sources": {}, "notes": {},
                                             "details": {} if other.details is not None else None,
                                             "details_head": other.details_head}
                out_eras[link["era"]]["sources"].setdefault(link["source"], other.sources[link["source"]])
    return {"cell": cell_id(c), "geometries": geoms, "eras": out_eras, "overlap": ov, "chains": ch_out}


def compute(out_dir: Path, size=None):
    """Yield (cell id, file) for every cell anything touches."""
    out_dir = Path(out_dir)
    size = size or cell_size()
    eras = [_Era(out_dir, e, size) for e in geo.era_list(out_dir)]
    search = geo.load(out_dir / "search.json") or {}
    addr_lots: dict[tuple[int, int], list[str]] = defaultdict(list)
    for a in search.get("addresses", []):
        if a.get("center") and a.get("lot"):
            c = cell_of(a["center"][0], a["center"][1], size)
            if a["lot"] not in addr_lots[c]:
                addr_lots[c].append(a["lot"])
    overlap = geo.load(out_dir / "overlap.json") or {}
    chains = geo.load(out_dir / "chains.json") or {}
    cells = set(addr_lots)
    for e in eras:
        cells.update(e.touch)
    for c in sorted(cells):
        f = _cell_file(c, size, eras, addr_lots, overlap, chains)
        if f is not None:
            yield cell_id(c), f


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    out = Path(out_dir) / "card"
    if out.is_dir():
        shutil.rmtree(out)
    size = cell_size()
    ids = []
    for cid, f in compute(out_dir, size):
        T._write_json(out / f"{cid}.json", f)
        ids.append(cid)
    T._write_json(out / "index.json", {"cell": list(size), "files": len(ids)})
