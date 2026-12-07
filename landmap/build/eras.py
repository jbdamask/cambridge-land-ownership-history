"""Build the era list and every atlas era from committed data: traced lots with their checked owners, fog
with notes, and "not yet transcribed" ground.

The era list (build/eras.json) is every edition in data/atlas/editions.json (the 1854 map is one of them),
every deed era in data/deeds/eras.json, every past city era in data/city/eras.json and the today era, in
year order. The today era's as_of is the assessment date data/city/today.json gives its fiscal year, from a
saved copy listed in a manifest; null when it gives none. No year is written here.

An atlas era, for each edition (spec "Eras", "How a name gets onto the map" step 4; docs/DATA.md):
- An area is transcribed in the era only when data/checks/<era>.json lists it in `areas_done`.
- Inside a transcribed area, each traced lot of data/transcription/<era>/lots.geojson whose latest verdict
  on its latest reading passes both name and line shows its owner, as spelled, with a source record
  (landmap.build.sources); a passed lot with no name is fog with a note naming its sheet. A lot not yet
  passed is "not yet transcribed". A lot counts as inside an area when its representative point is.
- A lot named through a tie mark (`held_with`, docs/DATA.md "Tie marks") shows the owner of the lot it is
  held with, its source naming that lot, only while that lot has passed with the same name; until then it
  is "not yet transcribed". A no-name lot with `held_with` set (a possible tie mark the check could not
  confirm) is fog, and its note says the mark is there.
- Ground inside a transcribed area with no lot shown is fog, with a note naming the sheets searched.
- A name point (a name the sheet writes with no lot line around it) inside a transcribed area whose latest
  verdict on its latest reading passes the name shows its owner as a Point feature, kind `name_point`, with
  a source record. No lot line is drawn for it: the fog piece it lies on stays fog, and its note says the
  sheet writes the name there with no lot line (reason `no_lot_line_on_sheet`). A name point not yet
  passed turns the fog piece it lies on "not yet transcribed".
- A name read from a key list (the lot's or name point's `key`: the key page's row, matched by the lot's
  printed number) has its source record name the key page too, from that page's manifest row, with the
  row's crop. A name read from a key page with no manifest row is not shown: it stays "not yet transcribed".
- Ground a placed sheet's footprint (data/sheets/<era>/*.json) covers outside every transcribed area is
  "not yet transcribed", naming the covering sheets; never fog.
- Ground inside the city outline that no placed sheet covers is fog, with a note naming the edition. In a
  partial era (an edition with `partial: true`, docs/DATA.md "Partial eras") all of it shares one note,
  `gap-<era>-outside-map`, "no map of this year covers this ground", logged as one area row in the gap
  log, never one row per piece of ground.
- Owner records belong to the era: id `<era>:<name exactly as spelled>`. No record spans two eras; links
  between eras come only from data/links/ (written to build/links.json by the deeds module).

Fog ground is named after the open ground rows of data/gaps/gaps.jsonl as docs/DATA.md "Fog ground ids"
says, so a ground gap keeps its id from one build to the next.

Writes: eras.json, areas.geojson, eras/<era>/lots.geojson, owners.json, sources.json and notes.json for
each atlas era, and sheets/<sheet id>.jpg for each sheet an owner shown comes from.

CLI:
  .venv/bin/python -m landmap.build.eras [--report] [--data DIR] [--store DIR] [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import mapping, shape

from landmap import paths
from landmap.build import sources as S
from landmap.build import today as T
from landmap.store import Store

EDITIONS = "atlas/editions.json"
DEED_ERAS = "deeds/eras.json"
CITY_ERAS = "city/eras.json"
TODAY_AS_OF = "city/today.json"  # docs/DATA.md "The today era's assessment date"
GAPS = "gaps/gaps.jsonl"
DEED_DATASET = "registry-recorded"  # docs/DATA.md "eras.json": a deed era's dataset
MAP_CRS = T.MAP_CRS
SLIVER_M = 0.05  # ground narrower than this everywhere is a seam between traced lines, not ground
WGS84_GRID = 1e-7  # degrees, about 1 cm: the precision ground is written at

NO_NAME_ON_LOT = "The sheet covers the lot and writes no name on it."
POSSIBLE_TIE = ("A mark that may tie it to lot {lot} is drawn across its line, but the check against the image "
                "could not confirm it, so that lot's owner is not shown here.")
NO_LOT_ON_GROUND ="The sheet covers this ground and draws no lot or name on it."
NO_SHEET = "No placed sheet of this edition covers this ground."
OUTSIDE_MAP_TEXT = "No owner found: no map of this year covers this ground."  # docs/DATA.md "Partial eras"


def outside_map_id(era: str) -> str:
    """The note id, and gap id, of a partial era's fog outside its map (docs/DATA.md "Partial eras")."""
    return f"gap-{era}-outside-map"

_to_wgs = Transformer.from_crs(MAP_CRS, 4326, always_xy=True)


# ---- reading ---------------------------------------------------------------
def _json(p: Path, default=None):
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else default


def _read_jsonl(p: Path) -> list[dict]:
    if not p.is_file():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def editions(data_dir: Path) -> list[dict]:
    return (_json(Path(data_dir) / EDITIONS) or {}).get("editions", [])


def _to_map(g):
    return T._to_map([g])[0]


def _to_wgs84(g):
    """g in WGS84, on the WGS84_GRID.

    A piece valid in the map CRS can cross itself once projected: a seam of almost no width, a spike out
    and back along one traced line, folds over and GEOS cannot snap it to the grid. Such a piece is mended
    and the parts narrower than SLIVER_M, the folded seam, are left out, as _pieces leaves seams out."""
    w = shapely.transform(g, lambda c: np.column_stack(_to_wgs.transform(c[:, 0], c[:, 1])))
    try:
        return shapely.set_precision(w, WGS84_GRID)
    except shapely.errors.GEOSException:
        pass
    w = shapely.set_precision(shapely.make_valid(w, method="structure", keep_collapsed=False), WGS84_GRID)
    parts = [p for p in shapely.get_parts(w) if p.geom_type == "Polygon"]
    kept = [p for p in parts if not _to_map(p).buffer(-SLIVER_M).is_empty] or [max(parts, key=lambda p: p.area)]
    return kept[0] if len(kept) == 1 else shapely.MultiPolygon(kept)


def _pieces(g) -> list:
    """The connected Polygons of g, leaving out seams narrower than SLIVER_M."""
    if g is None or g.is_empty:
        return []
    parts = shapely.get_parts(shapely.make_valid(g))
    out = []
    for p in parts:
        if p.geom_type == "Polygon":
            out.append(p)
        elif p.geom_type in ("MultiPolygon", "GeometryCollection"):
            out.extend(q for q in shapely.get_parts(p) if q.geom_type == "Polygon")
    out = [p for p in out if not p.buffer(-SLIVER_M).is_empty]
    return sorted(out, key=lambda p: (round(p.bounds[0], 3), round(p.bounds[1], 3)))


def _names(names: list[str]) -> str:
    """Names as spelled, each in quotation marks, joined for a sentence."""
    q = [f"“{n}”" for n in names]
    return q[0] if len(q) == 1 else ", ".join(q[:-1]) + " and " + q[-1]


def _union(geoms: list):
    return shapely.union_all(geoms) if geoms else shapely.geometry.Polygon()


# ---- the era list ----------------------------------------------------------
def era_list(data_dir: Path) -> list[dict]:
    """Every era, in year order (an era id `<year>b` after `<year>`), each as docs/DATA.md "eras.json"."""
    data_dir = Path(data_dir)
    rows = S.manifest_rows(data_dir)
    titles = {}
    for r in rows:
        titles.setdefault(r["dataset"], r.get("title"))
    out = []
    for ed in editions(data_dir):
        out.append({"era": ed["era"], "year": ed["year"], "kind": "atlas", "label": str(ed["year"]),
                    "dataset": ed["dataset"], "title": ed["title"], "as_of": None, "fiscal_year": None})
    deeds = _json(data_dir / DEED_ERAS) or {}
    for e in deeds.get("eras", []):
        out.append({"era": e["era"], "year": e["year"], "kind": "deed", "label": str(e["year"]),
                    "dataset": e.get("dataset") or DEED_DATASET, "title": e.get("title") or deeds.get("note"),
                    "as_of": e.get("as_of"), "fiscal_year": None})
    for e in (_json(data_dir / CITY_ERAS) or {}).get("eras", []):
        ds = e["property"]["dataset"]
        out.append({"era": e["era"], "year": e["year"], "kind": "city", "label": str(e["year"]),
                    "dataset": ds, "title": titles.get(ds) or ds, "as_of": e.get("as_of"),
                    "fiscal_year": e.get("fiscal_year")})
    city = T._read_jsonl(data_dir / T.MANIFEST)
    fy = T._fiscal_year(city)
    prop = T._newest(city, f"city-property-fy{fy}", ".csv")
    out.append({"era": T.ERA, "year": fy, "kind": "city", "label": "Today", "dataset": prop["dataset"],
                "title": prop["title"], "as_of": today_as_of(data_dir, fy, rows), "fiscal_year": fy})
    return sorted(out, key=lambda e: (e["year"], e["era"]))


def today_as_of(data_dir: Path, fy: int, rows: list[dict]) -> str | None:
    """The assessment date data/city/today.json gives fiscal year fy, or None when it gives none.

    The entry must name a saved copy listed in a manifest (url and sha256), so the date keeps its source."""
    hits = [e for e in (_json(Path(data_dir) / TODAY_AS_OF) or {}).get("as_of", []) if e.get("fiscal_year") == fy]
    if not hits:
        return None
    if len(hits) > 1:
        raise SystemExit(f"{TODAY_AS_OF}: more than one as_of for fiscal year {fy}")
    e = hits[0]
    if not any(r.get("url") == e.get("url") and r.get("sha256") == e.get("sha256") for r in rows):
        raise SystemExit(f"{TODAY_AS_OF}: the source of fiscal year {fy}'s as_of has no manifest row: {e.get('url')}")
    return e["as_of"]


# ---- fog ground ids --------------------------------------------------------
def _status(row: dict) -> str | None:
    hist = row.get("properties", {}).get("history") or []
    return hist[-1].get("status") if hist else None


def ground_ids(era: str, pieces: list, gap_rows: list[dict]) -> list[str]:
    """Ids for the era's fog ground pieces (EPSG:26986 Polygons), as docs/DATA.md "Fog ground ids" says."""
    prefix = f"{era}:ground-"
    serials = [int(m.group(1)) for r in gap_rows
               if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", r.get("properties", {}).get("id", "")))]
    open_rows = [(r["properties"]["id"], _to_map(shape(r["geometry"]))) for r in gap_rows
                 if r.get("properties", {}).get("era") == era and r["properties"].get("scope") == "ground"
                 and _status(r) == "open" and r.get("geometry")]
    pairs = []
    for i, p in enumerate(pieces):
        for rid, g in open_rows:
            ov = g.intersection(p).area
            if ov >= 0.5 * p.area:
                pairs.append((-ov, rid, i))
    ids: list[str | None] = [None] * len(pieces)
    used: set[str] = set()
    for _, rid, i in sorted(pairs):
        if ids[i] is None and rid not in used:
            ids[i] = rid
            used.add(rid)
    nxt = max(serials, default=0)
    for i in range(len(pieces)):
        if ids[i] is None:
            nxt += 1
            ids[i] = f"{prefix}{nxt:04d}"
    return ids


# ---- one atlas era ---------------------------------------------------------
def _passes(verdicts: list[dict], lot: str, reading: int, line: bool = True) -> bool:
    """A lot counts by the last verdict on its latest reading (docs/DATA.md "Checks"); a name point has no
    line, so `line=False` judges the name alone."""
    mine = [v for v in verdicts if v.get("lot") == lot and v.get("reading") == reading]
    return bool(mine) and mine[-1].get("name") == "pass" and (not line or mine[-1].get("line") == "pass")


def _tie_holds(p: dict, by_lot: dict[str, dict], verdicts: list[dict]) -> bool:
    """A lot named through a tie mark (docs/DATA.md "Tie marks") shows its owner only while the lot it is
    held with is traced, has passed, and still carries the same name as spelled; a lot with no tie, or a
    no-name lot that notes a possible tie, is not held back here."""
    other = p.get("held_with")
    if not other or p.get("name") is None:
        return True
    q = by_lot.get(other)
    return bool(q) and q.get("status") == "traced" and not q.get("held_with") and q.get("name") == p["name"] \
        and _passes(verdicts, other, q.get("reading", 0))


class _AtlasEra:
    def __init__(self, ed: dict, data_dir: Path, store: Store, out_dir: Path, rows: list[dict],
                 city, areas: list[tuple[str, object]], gap_rows: list[dict]):
        self.ed, self.era = ed, ed["era"]
        self.data_dir, self.store, self.out_dir = data_dir, store, out_dir
        self.rows, self.city, self.areas, self.gap_rows = rows, city, areas, gap_rows
        self.sheet_entries = {s["sheet"]: s for s in ed.get("sheets", [])}
        self.owners: dict[str, dict] = {}
        self.sources: dict[str, dict] = {}
        self.notes: dict[str, dict] = {}
        self.features: list[dict] = []
        self.web: dict[str, float] = {}
        self.pending = 0
        self.placed: dict[str, dict] = {}

    def _area_of(self, g) -> str | None:
        pt = g.representative_point()
        return next((aid for aid, a in self.areas if a.contains(pt)), None)

    def _sheet(self, sid: str) -> dict:
        return self.sheet_entries.get(sid) or {"sheet": sid, "plate": None, "title": None, "image_url": None}

    def placements(self) -> dict[str, dict]:
        """Placed map sheets of the era: id -> {placement, row, footprint (map)}."""
        out = {}
        for p in sorted((self.data_dir / "sheets" / self.era).glob("*.json")):
            pl = _json(p)
            if not pl or not pl.get("transform") or not pl.get("footprint"):
                continue
            if self._sheet(pl["sheet"]).get("kind", "map") != "map":
                continue
            row = S.sheet_row(self.rows, self._sheet(pl["sheet"]), pl.get("image", {}).get("sha256"))
            out[pl["sheet"]] = {"placement": pl, "row": row, "footprint": _to_map(shape(pl["footprint"]))}
        return out

    def _props(self, **kw) -> dict:
        base = {"kind": "lot", "lot": None, "shade": None, "owner": None, "owners": [], "color_index": None,
                "source": None, "note": None, "sheets": [], "area": None, "address": None}
        base.update(kw)
        return base

    def _note(self, nid: str, text: str, reason: str, searched: list[dict]) -> str:
        self.notes[nid] = {"id": nid, "era": self.era, "text": text, "reason": reason, "searched": searched}
        return nid

    def build(self) -> None:
        placed = self.placed = self.placements()
        checks = _json(self.data_dir / "checks" / f"{self.era}.json") or {}
        verdicts = checks.get("verdicts", [])
        done = [g for aid, g in self.areas if aid in set(checks.get("areas_done", []))]
        done_union = _union(done)
        trans = (_json(self.data_dir / "transcription" / self.era / "lots.geojson") or {}).get("features", [])
        by_lot = {f["properties"]["lot"]: f["properties"] for f in trans if f["properties"].get("kind") == "lot"}

        shown, pending = [], []
        points = []  # name points shown: (feature, map point, manifest row)
        pending_points = []  # map points of name points not yet passed
        for f in trans:
            p = f["properties"]
            kind = p.get("kind")
            if kind not in ("lot", "name_point") or not f.get("geometry"):
                continue
            g = _to_map(shape(f["geometry"]))
            if done_union.is_empty or not done_union.contains(g.representative_point()):
                continue  # outside every transcribed area: its ground is "not yet transcribed"
            info = placed.get(p["sheet"])
            row = info["row"] if info else S.sheet_row(self.rows, self._sheet(p["sheet"]))
            if p.get("key") and self._key_row(p) is None:
                row = None  # read from a key page with no saved copy: no source can name it, so not shown
            if kind == "name_point":
                if not p.get("name") or not _passes(verdicts, p["id"], p.get("reading", 0), line=False) \
                        or row is None:
                    pending_points.append(g)
                    self.pending += 1
                else:
                    points.append((f, g, row))
                continue
            if p.get("status") != "traced" or not _passes(verdicts, p["lot"], p.get("reading", 0)) or row is None \
                    or not _tie_holds(p, by_lot, verdicts):
                pending.append(g)
                self.pending += 1
                continue
            shown.append(g)
            self._lot(f, g, row)

        foot = {sid: i["footprint"] for sid, i in placed.items()}
        covered_by_sheets = _union(list(foot.values())).intersection(self.city)
        covered = _union(shown)
        fog_in = done_union.intersection(covered_by_sheets).difference(covered).difference(_union(pending))
        # a name not yet checked lies on this ground: a record naming its owner exists but is not yet read
        held = [q for q in _pieces(fog_in) if any(q.intersects(pt) for pt in pending_points)]
        fog_in = fog_in.difference(_union(held))
        nyt = covered_by_sheets.difference(covered).difference(fog_in)
        fog_out = self.city.difference(covered_by_sheets).difference(covered)

        def over(piece) -> list[str]:
            return sorted(sid for sid, g in foot.items() if g.intersection(piece).area > 0)

        for piece in _pieces(nyt):
            self.features.append({"type": "Feature", "geometry": mapping(_to_wgs84(piece)), "properties": self._props(
                kind="ground", shade="not_yet_transcribed", sheets=over(piece), area=self._area_of(piece))})

        fog = [(p, "in") for p in _pieces(fog_in)]
        outside = []  # a partial era's fog outside its map: one note and one area gap row, no ground ids
        if self.ed.get("partial"):
            outside = _pieces(fog_out)
        else:
            fog += [(p, "out") for p in _pieces(fog_out)]
        ids = ground_ids(self.era, [p for p, _ in fog], self.gap_rows)
        if outside:
            nid = self._note(outside_map_id(self.era), OUTSIDE_MAP_TEXT, "no_sheet_covers",
                             [S.edition_searched(self.ed, NO_SHEET)])
            for piece in outside:
                self.features.append({"type": "Feature", "geometry": mapping(_to_wgs84(piece)),
                                      "properties": self._props(kind="ground", shade="fog", note=nid,
                                                                area=self._area_of(piece))})
        for (piece, where), nid in zip(fog, ids):
            if where == "in":
                sheets = over(piece)
                named = [(f["properties"], g) for f, g, _ in points if piece.intersects(g)]
                if named:
                    self._named_ground_note(nid, sheets, [p for p, _ in named])
                else:
                    searched = [S.sheet_searched(placed[s]["row"], self._sheet(s), NO_LOT_ON_GROUND)
                                for s in sheets]
                    text = (f"No owner found: no lot or name is drawn on this ground on "
                            f"{self._sheet_names(sheets)} of the {self.ed['title']}.")
                    self._note(nid, text, "no_name_on_sheet", searched)
            else:
                text = f"No owner found: no placed sheet of the {self.ed['title']} covers this ground."
                self._note(nid, text, "no_sheet_covers", [S.edition_searched(self.ed, NO_SHEET)])
            self.features.append({"type": "Feature", "geometry": mapping(_to_wgs84(piece)), "properties": self._props(
                kind="ground", shade="fog", note=nid, area=self._area_of(piece))})

        for f, g, row in points:  # drawn over the ground they lie on
            self._name_point(f, g, row)

    def _sheet_names(self, sheets: list[str]) -> str:
        return ", ".join(f"sheet {s}" + (f" (plate {self._sheet(s)['plate']})" if self._sheet(s).get("plate") else "")
                         for s in sheets)

    def _named_ground_note(self, nid: str, sheets: list[str], named: list[dict]) -> None:
        """The note of fog ground a sheet writes owners' names on with no lot line around them."""
        placed = self.placed
        on = sorted({p["sheet"] for p in named} | set(sheets))
        searched = []
        for s in on:
            mine = [p["name"] for p in named if p["sheet"] == s]
            result = (f"The sheet writes {_names(mine)} on this ground and draws no lot line around "
                      f"{'it' if len(mine) == 1 else 'them'}." if mine else NO_LOT_ON_GROUND)
            row = placed[s]["row"] if s in placed else S.sheet_row(self.rows, self._sheet(s))
            searched.append(S.sheet_searched(row, self._sheet(s), result))
        names = [p["name"] for p in named]
        one = len(names) == 1
        text = (f"No lot line found: {self._sheet_names(on)} of the {self.ed['title']} writes {_names(names)} on "
                f"this ground but draws no lot line around {'it' if one else 'them'}, so where "
                f"{'that owner' if one else 'each owner'}'s ground ends is not known.")
        self._note(nid, text, "no_lot_line_on_sheet", searched)

    def _key_row(self, p: dict) -> dict | None:
        """The manifest row of the key page a lot's name was read from (its `key`), or None."""
        key = p.get("key")
        return S.sheet_row(self.rows, self._sheet(key["sheet"])) if key else None

    def _owner(self, p: dict, item: str, row: dict) -> tuple[str, str]:
        """The owner record and source record of a passed lot or name point with a name: (owner id, source id)."""
        era = self.era
        if p["sheet"] not in self.web:
            self.web[p["sheet"]] = S.sheet_web_copy(self.store, row, self.out_dir)
        src = S.atlas_source(era, p, row, self._sheet(p["sheet"]), self.web[p["sheet"]], self._key_row(p))
        self.sources[src["id"]] = src
        oid = f"{era}:{p['name']}"
        rec = self.owners.setdefault(oid, {"id": oid, "era": era, "name": p["name"], "co_owner": None,
                                           "lots": [], "units": [], "sources": [], "color_index": None})
        rec["lots"].append(item)
        rec["sources"].append(src["id"])
        return oid, src["id"]

    def _name_point(self, f: dict, g, row: dict) -> None:
        p = f["properties"]
        oid, sid = self._owner(p, p["id"], row)
        props = self._props(kind="name_point", lot=p["id"], shade="owner", owner=oid, owners=[oid], source=sid,
                            area=self._area_of(g))
        self.features.append({"type": "Feature", "geometry": f["geometry"], "properties": props})

    def _lot(self, f: dict, g, row: dict) -> None:
        p = f["properties"]
        lot, era = p["lot"], self.era
        props = self._props(lot=lot, area=self._area_of(g))
        if p.get("name") is None:
            text = (f"No owner found: {self._sheet_names([p['sheet']])} of the {self.ed['title']} covers this lot "
                    f"and writes no name on it.")
            result = NO_NAME_ON_LOT
            if p.get("held_with"):
                tie = POSSIBLE_TIE.format(lot=p["held_with"])
                text, result = f"{text} {tie}", f"{result} {tie}"
            nid = self._note(f"{era}:{lot}", text, "no_name_on_sheet",
                             [S.sheet_searched(row, self._sheet(p["sheet"]), result)])
            props.update(shade="fog", note=nid)
        else:
            oid, sid = self._owner(p, lot, row)
            props.update(shade="owner", owner=oid, owners=[oid], source=sid)
        self.features.append({"type": "Feature", "geometry": f["geometry"], "properties": props})

    def write(self) -> None:
        d = self.out_dir / "eras" / self.era
        T._write_json(d / "lots.geojson", {"type": "FeatureCollection", "features": self.features})
        T._write_json(d / "owners.json", self.owners)
        T._write_json(d / "sources.json", self.sources)
        T._write_json(d / "notes.json", self.notes)


def _city(data_dir: Path, store: Store):
    rows = T._read_jsonl(Path(data_dir) / T.MANIFEST)
    row = T._newest(rows, T.BOUNDARY, ".geojson")
    fc = T._read_geojson_wgs84(store.path(row))
    return _to_map(shapely.union_all([shape(f["geometry"]) for f in fc["features"] if f.get("geometry")]))


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    data_dir, store_dir, out_dir = Path(data_dir), Path(store_dir), Path(out_dir)
    eras = era_list(data_dir)
    T._write_json(out_dir / "eras.json", {"eras": eras})

    rows = S.manifest_rows(data_dir)
    store = Store(root=store_dir, data_dir=data_dir)  # a copy evicted from the cache comes back from the bucket
    city = _city(data_dir, store)
    area_fc = T._read_geojson_wgs84(data_dir / T.AREAS) if (data_dir / T.AREAS).is_file() else {"features": []}
    areas = [(f["properties"]["id"], _to_map(shape(f["geometry"]))) for f in area_fc["features"]]
    gap_rows = _read_jsonl(data_dir / GAPS)

    done_in: dict[str, list[str]] = {aid: [] for aid, _ in areas}
    for ed in editions(data_dir):
        era = _AtlasEra(ed, data_dir, store, out_dir, rows, city, areas, gap_rows)
        era.build()
        era.write()
        for aid in (_json(data_dir / "checks" / f"{ed['era']}.json") or {}).get("areas_done", []):
            if aid in done_in:
                done_in[aid].append(ed["era"])
    T._write_json(out_dir / "areas.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": f["geometry"], "properties": {
            "id": f["properties"]["id"], "label": f["properties"].get("label"),
            "done_in": done_in[f["properties"]["id"]]}} for f in area_fc["features"]]})


# ---- report ----------------------------------------------------------------
def report(out_dir: Path) -> list[dict]:
    """Per atlas era, counts read back from the built files."""
    out = []
    for e in _json(Path(out_dir) / "eras.json")["eras"]:
        if e["kind"] != "atlas":
            continue
        d = Path(out_dir) / "eras" / e["era"]
        feats = _json(d / "lots.geojson")["features"]
        count = lambda kind, shade: sum(1 for f in feats  # noqa: E731
                                        if f["properties"]["kind"] == kind and f["properties"]["shade"] == shade)
        out.append({"era": e["era"], "title": e["title"], "owner_lots": count("lot", "owner"),
                    "name_points": count("name_point", "owner"),
                    "fog_lots": count("lot", "fog"), "fog_ground": count("ground", "fog"),
                    "not_yet_transcribed": count("ground", "not_yet_transcribed"),
                    "owner_records": len(_json(d / "owners.json")), "notes": len(_json(d / "notes.json"))})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.build.eras", description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true", help="print the counts after building")
    ap.add_argument("--data", type=Path, default=paths.DATA_DIR)
    ap.add_argument("--store", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=paths.BUILD_DIR)
    args = ap.parse_args(argv)
    build(args.data, args.store or paths.source_store(), args.out)
    if args.report:
        for e in _json(args.out / "eras.json")["eras"]:
            print(f"{e['era']}: {e['kind']}, {e['title']}")
        for r in report(args.out):
            print(f"{r['era']}: {r['owner_lots']} lots with owners, {r['name_points']} names with no lot line "
                  f"({r['owner_records']} owner records), "
                  f"{r['fog_lots']} fog lots, {r['fog_ground']} fog ground, "
                  f"{r['not_yet_transcribed']} not yet transcribed, {r['notes']} notes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
