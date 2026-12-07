"""The owner card's lookup files (landmap/build/card.py, bead arm.40) on the fixture: for any point, the one
cell file gives the card exactly what every era's whole files gave it, and no cell file comes near the 2 MB a
click may fetch (spec item 7, acceptance 34).

The card's own lookup (web/js/card.js `under` and `byLot`, the same ray test) is ported here and run on both:
the lot or ground under the point in every era, its owner records, source, note and lot details, rule 8's rows
for an address's lot with every lot they list, and the chains of title. The points: one inside every polygon
of every era, every name point, every address point, and a grid over the whole city.

`check(out_dir, points)` is also run on the real build for the bead's evidence.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import shapely
from shapely.geometry import shape

from landmap.build import __main__ as B
from landmap.build import card, geo

FIX = Path(__file__).parent / "fixtures"
BUDGET = 2_000_000  # bytes a lot click may fetch before the card lists every era (spec item 7)


def _in_ring(pt, ring) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > pt[1]) != (yj > pt[1]) and pt[0] < (xj - xi) * (pt[1] - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _contains(f, pt) -> bool:
    g = f.get("geometry")
    if not g:
        return False
    in_poly = lambda rings: _in_ring(pt, rings[0]) and not any(_in_ring(pt, r) for r in rings[1:])  # noqa: E731
    if g["type"] == "Polygon":
        return in_poly(g["coordinates"])
    if g["type"] == "MultiPolygon":
        return any(in_poly(p) for p in g["coordinates"])
    return False


def under(features, pt):
    ground = None
    for f in features:
        if not _contains(f, pt):
            continue
        if f["properties"]["kind"] == "lot":
            return f["properties"]
        if ground is None:
            ground = f["properties"]
    return ground


def by_lot(features, lot):
    every = [f for f in features if f["properties"].get("lot") == lot]
    f = next((x for x in every if x["properties"]["kind"] == "lot"), every[0] if every else None)
    return f["properties"] if f else None


def _decode(raw) -> dict:
    geoms = raw["geometries"]
    return {era: [{"geometry": None if f["g"] is None else geoms[f["g"]], "properties": f["properties"]}
                  for f in e["features"]] for era, e in raw["eras"].items()}


class _Full:
    def __init__(self, out: Path):
        self.eras = geo.era_list(out)
        self.files = {}
        for e in self.eras:
            d = geo.era_dir(out, e["era"])
            det = geo.load(d / "details.json")
            self.files[e["era"]] = {"features": geo.features(out, e["era"]), "owners": geo.load(d / "owners.json") or {},
                                    "sources": geo.load(d / "sources.json") or {}, "notes": geo.load(d / "notes.json") or {},
                                    "details": det["lots"] if det else None}
        self.overlap = geo.load(out / "overlap.json") or {}
        self.chains = geo.load(out / "chains.json") or {}


def _records(p, era: str, files: dict) -> dict:
    """What the card shows from one feature's records (card.js entriesOf, cityLot)."""
    out = {"owners": [], "source": None, "note": None, "details": None}
    for i, oid in enumerate(p.get("owners") or ([p["owner"]] if p.get("owner") else [])):
        rec = files["owners"].get(oid) or {}
        prefix = f"{era}:{p['lot']}:"
        srcs = rec.get("sources") or []
        sid = p.get("source") if i == 0 else next((x for x in srcs if x.startswith(prefix)), srcs[0] if srcs else None)
        out["owners"].append((rec.get("name"), rec.get("co_owner"), sid, files["sources"].get(sid)))
    if p.get("source"):
        s = files["sources"].get(p["source"])
        out["source"] = s
        for u in (s or {}).get("units") or []:
            us = files["sources"].get(u.get("source"))
            if us and (us.get("name_from") or us.get("links")):
                out.setdefault("units", []).append(us)
    if p.get("note"):
        out["note"] = files["notes"].get(p["note"])
    if files["details"] is not None and p.get("kind") == "lot":
        out["details"] = files["details"].get(p["lot"])
    return out


def check(out: Path, points, addresses) -> list[str]:
    """Every difference between what the card reads from the cell files and from the whole files, for each
    point (and each address: (center, today's lot id)). Empty when they agree."""
    out = Path(out)
    full = _Full(out)
    index = json.loads((out / "card" / "index.json").read_text())
    size = tuple(index["cell"])
    cache: dict[str, dict] = {}

    def cell(pt):
        cid = card.cell_id(card.cell_of(pt[0], pt[1], size))
        if cid not in cache:
            p = out / "card" / f"{cid}.json"
            raw = json.loads(p.read_text()) if p.is_file() else {"geometries": [], "eras": {}, "overlap": {}, "chains": {}}
            cache[cid] = {"raw": raw, "features": _decode(raw)}
        return cache[cid]

    def cell_files(c, era):
        e = c["raw"]["eras"].get(era) or {"owners": {}, "sources": {}, "notes": {}, "details": None}
        return {"owners": e["owners"], "sources": e["sources"], "notes": e["notes"], "details": e["details"]}

    problems = []
    for pt, lot in [(p, None) for p in points] + list(addresses):
        c = cell(pt)
        chain_ids = []
        for e in full.eras:
            era = e["era"]
            ff = full.files[era]
            cf = c["features"].get(era, [])
            a = (lot and era == "today" and by_lot(ff["features"], lot)) or under(ff["features"], pt)
            b = (lot and era == "today" and by_lot(cf, lot)) or under(cf, pt)
            if a != b:
                problems.append(f"{pt} {era}: {a and a.get('lot')} != {b and b.get('lot')}")
                continue
            if a and _records(a, era, ff) != _records(b, era, cell_files(c, era)):
                problems.append(f"{pt} {era} lot {a.get('lot')}: records differ")
            # a city row's same-deed links open the other year's row
            rec = _records(a, era, ff) if a else {}
            for s in [rec.get("source")] + rec.get("units", []) + [o[3] for o in rec.get("owners", [])]:
                for link in (s or {}).get("links") or []:
                    want = full.files[link["era"]]["sources"].get(link["source"])
                    if want != cell_files(c, link["era"])["sources"].get(link["source"]):
                        problems.append(f"{pt} {era}: linked row {link['source']} differs")
            if a and e["kind"] == "deed" and a.get("chain"):
                chain_ids.append(a["chain"])
            if lot and era != "today":
                for r in full.overlap.get(lot, {}).get(era, []):
                    pa, pb = by_lot(ff["features"], r["lot"]), by_lot(cf, r["lot"])
                    if pa != pb or (pa and _records(pa, era, ff) != _records(pb, era, cell_files(c, era))):
                        problems.append(f"{pt} {era}: rule 8 lot {r['lot']} differs")
        if lot and full.overlap.get(lot) != c["raw"]["overlap"].get(lot):
            problems.append(f"{pt}: rule 8 rows of {lot} differ")
        today = under(full.files["today"]["features"], pt) if "today" in full.files else None
        for cid in ([lot] if lot else []) + ([today["lot"]] if today else []) + chain_ids:
            if full.chains.get(cid) != c["raw"]["chains"].get(cid):
                problems.append(f"{pt}: chain of {cid} differs")
    return problems


def sample_points(out: Path, grid: int = 60) -> tuple[list, list]:
    """A point inside every polygon and every name point of every era, a grid over the city, and every
    address point with its lot."""
    pts = []
    for e in geo.era_list(out):
        for f in geo.features(out, e["era"]):
            if not f.get("geometry"):
                continue
            g = shape(f["geometry"])
            p = g if g.geom_type == "Point" else shapely.point_on_surface(g)
            pts.append((p.x, p.y))
    city = shape(geo.load(out / "city.geojson")["features"][0]["geometry"])
    x0, y0, x1, y1 = city.bounds
    pts += [(x0 + (x1 - x0) * (i + 0.5) / grid, y0 + (y1 - y0) * (j + 0.5) / grid)
            for i in range(grid) for j in range(grid)]
    addrs = [((a["center"][0], a["center"][1]), a["lot"]) for a in (geo.load(out / "search.json") or {}).get("addresses", [])]
    return pts, addrs


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    B.run(FIX / "data", FIX / "store", out, log=lambda *_: None)
    return out


def test_every_point_gets_from_its_cell_what_the_whole_files_give(out):
    pts, addrs = sample_points(out)
    assert len(pts) > 1000 and addrs
    assert check(out, pts, addrs) == []


def test_every_cell_file_fits_well_inside_what_a_click_may_fetch(out):
    files = sorted((out / "card").glob("*.json"))
    index = json.loads((out / "card" / "index.json").read_text())
    assert index["files"] == len(files) - 1 > 0
    worst = max(p.stat().st_size for p in files)
    assert worst + (out / "card" / "index.json").stat().st_size < BUDGET / 2, worst


def test_a_polygon_leaving_its_cell_is_cut_to_it(out):
    """A big polygon (the city-wide ground of an atlas era) is written cut to each cell, not whole."""
    index = json.loads((out / "card" / "index.json").read_text())
    dx, dy = index["cell"]
    pad = card.EDGE_DEG + 1e-7
    cut = 0
    for p in (out / "card").glob("*_*.json"):
        ix, iy = (int(v) for v in p.stem.split("_"))
        for g in json.loads(p.read_text())["geometries"]:
            x0, y0, x1, y1 = shape(g).bounds
            assert x0 >= ix * dx - pad and y0 >= iy * dy - pad, (p.name, g["type"])
            assert x1 <= (ix + 1) * dx + pad and y1 <= (iy + 1) * dy + pad, (p.name, g["type"])
            cut += x1 - x0 > dx * 0.99
    assert cut, "the fixture has a polygon wider than a cell"
