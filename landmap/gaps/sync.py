"""landmap.gaps sync: keep the gap log's lot and ground rows in step with the built eras (docs/DATA.md "Gap log",
"Commands"; spec "Kept in step with the fog"; acceptance 29).

For every era in build/eras.json whose lots.geojson is built, each gap the era shows is a note id: a fog lot or
fog ground's note, a condominium's note (a `condo` lot with no unit rows) and each unit note in its unit list in
sources.json (a unit whose row names no owner). sync
- opens a row for each such note with no row (or adds an `open` event to a closed row with its id), filled from
  the note (`reason`, `searched`), data/gaps/where.json (`might_exist`) and today's lots and neighborhoods;
- refreshes the geometry, `today_lots`, `addresses`, `neighborhoods` and `searched` of each open row whose note
  is still shown, keeping `might_exist` and the rest;
- closes each open lot or ground row whose note its era no longer shows, with the `how` and `sources` that
  match what the era now shows there: an owner (`owner_shown`, its source ids), "not yet transcribed" under a
  placed sheet (`sheet_placed`, the manifest URL of each sheet's saved copy) or under a deed (`deed_found`, the
  manifest URL of the deed's first page image), or no lot with that id (`lot_retraced`, the lot ids and gap ids
  now over its ground).
A wider row is never touched, but for a partial era's `gap-<era>-outside-map` area row, which sync opens and
refreshes like a ground row ("Partial eras"), and closes `source_found` with the same sources when that fog goes.

A lot or ground row whose ground holds nothing sync can name as filling it is left open and reported, so a
closed event never names no source. Rows of an era that is not built are left as they are.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import mapping, shape

from landmap import gaps as G
from landmap.build import geo
from landmap.build import sources as S
from landmap.store import Store, StoreError

NEIGHBORHOODS = "city-neighborhoods"
NAME_FIELD = "NAME"  # the neighborhood's name, as the saved copy spells it (docs/DATA.md "Neighborhoods")
TODAY = "today"
GROUND_ID_RE = re.compile(r"^.+:ground-\d{4}$")
# Two polygons "overlap with area" when their intersection, in EPSG:26986, is larger than this. Lots that
# only share a lot line meet in a sliver below it: on the 2026-12-07 build the 2014 lot 117-74 meets today's
# neighbor 117-20 in 0.01 m², while it overlaps today's 117-74 in 429 m².
MIN_OVERLAP_M2 = 1.0


def _wgs_geometry(raw: list[dict]) -> dict:
    """A gap's geometry: one feature's geometry as the build wrote it, or the union of several features'
    as a GeoJSON Polygon or MultiPolygon with list coordinates, at the precision built geometry is written at."""
    if len(raw) == 1:
        return json.loads(json.dumps(raw[0]))
    g = shapely.set_precision(shapely.union_all([shape(r) for r in raw]), geo.WGS84_GRID)
    if g.geom_type not in G.GEOMETRY_TYPES:
        polys = [p for p in getattr(g, "geoms", [g]) if p.geom_type in G.GEOMETRY_TYPES and not p.is_empty]
        g = shapely.union_all(polys) if polys else g
    return json.loads(json.dumps(mapping(g)))


class _Overlaps:
    """Named shapes in EPSG:26986, queried for those a shape overlaps with area."""

    def __init__(self, names: list, wgs_shapes: list):
        self.names = names
        self.shapes = geo.to_map(wgs_shapes) if wgs_shapes else np.array([], dtype=object)
        self.tree = shapely.STRtree(self.shapes)

    def areas(self, g_map) -> list[tuple[int, float]]:
        """(index, overlap area in m²) of each shape g_map overlaps with area, in index order."""
        if not len(self.shapes):
            return []
        idx = np.sort(self.tree.query(g_map))
        if not len(idx):
            return []
        a = shapely.area(shapely.intersection(self.shapes[idx], g_map))
        return [(int(i), float(x)) for i, x in zip(idx, a) if x > MIN_OVERLAP_M2]


class _Era:
    """One built era: its features, notes and source records, and the gaps it shows."""

    def __init__(self, build_dir: Path, entry: dict):
        self.id = entry["era"]
        self.kind = entry.get("kind")
        self.year = entry.get("year")
        d = geo.era_dir(build_dir, self.id)
        self.feats = geo.features(build_dir, self.id)
        self.notes = geo.load(d / "notes.json") or {}
        self.sources = geo.load(d / "sources.json") or {}
        self.owners = geo.load(d / "owners.json") or {}
        # note id -> {"scope", "lot", "shapes"}
        self.gaps: dict[str, dict] = {}
        for f in self.feats:
            p = f["properties"]
            nid = p.get("note")
            if p.get("shade") == "fog" and nid:
                self._gap(nid, self._scope(nid), self._lot(nid), f)
            elif p.get("shade") == "condo":
                if nid:
                    self._gap(nid, "lot", p.get("lot"), f)
                for u in (self.sources.get(p.get("source")) or {}).get("units") or []:
                    if u.get("note"):
                        self._gap(u["note"], "lot", p.get("lot"), f)
        self._areas: list[dict] | None = None
        self._overlaps: _Overlaps | None = None

    def _scope(self, nid: str) -> str:
        if nid.startswith("gap-"):
            return "area"
        return "ground" if GROUND_ID_RE.match(nid) else "lot"

    def _lot(self, nid: str) -> str | None:
        """A fog lot's lot id is its note id less the era (a deed era's fog is named after today's lot)."""
        return nid[len(self.id) + 1:] if self._scope(nid) == "lot" and nid.startswith(self.id + ":") else None

    def _gap(self, nid: str, scope: str, lot: str | None, f: dict) -> None:
        g = self.gaps.setdefault(nid, {"scope": scope, "lot": lot, "geometries": []})
        if f.get("geometry") and f["geometry"].get("type") in G.GEOMETRY_TYPES:
            g["geometries"].append(f["geometry"])

    def features_of_lot(self, lot: str) -> list[dict]:
        """The era's features drawn for a lot id: its `lot` features, or in a deed era the features whose
        `chain` is that lot."""
        return [f for f in self.feats if f["properties"].get("kind") != "name_point"
                and (f["properties"].get("lot") == lot or f["properties"].get("chain") == lot)]

    def overlapping(self, g_map) -> list[tuple[dict, float]]:
        """(properties, overlap area) of each lot or ground feature the shape overlaps with area."""
        if self._overlaps is None:
            self._areas = [f for f in self.feats if f["properties"].get("kind") in ("lot", "ground")
                           and f.get("geometry")]
            self._overlaps = _Overlaps(list(range(len(self._areas))),
                                       [shape(f["geometry"]) for f in self._areas])
        return [(self._areas[i]["properties"], a) for i, a in self._overlaps.areas(g_map)]


class _Evidence:
    """What fills a gap: source ids, and manifest URLs of sheets and deeds, from data/."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self._rows: list[dict] | None = None
        self._sheets: dict[str, dict] | None = None
        self._deeds: dict[str, dict] | None = None

    @property
    def rows(self) -> list[dict]:
        if self._rows is None:
            self._rows = S.manifest_rows(self.data_dir)
        return self._rows

    def sheet_url(self, sid: str) -> str | None:
        """The manifest URL of a sheet's saved master copy (landmap.build.sources.sheet_row)."""
        if self._sheets is None:
            eds = geo.load(self.data_dir / "atlas" / "editions.json") or {}
            self._sheets = {s["sheet"]: s for e in eds.get("editions", []) for s in e.get("sheets", [])}
        sheet = self._sheets.get(sid) or {"sheet": sid}
        placed = next((geo.load(p) for p in sorted((self.data_dir / "sheets").glob(f"*/{sid}.json"))), None)
        sha = ((placed or {}).get("image") or {}).get("sha256")
        row = S.sheet_row(self.rows, sheet, sha)
        return row["url"] if row else None

    def deed_url(self, deed_id: str) -> str | None:
        """The manifest URL of a deed's first page image, matched by store path and sha256."""
        if self._deeds is None:
            from landmap.build.deeds import load_deeds
            self._deeds = load_deeds(self.data_dir)
        imgs = sorted((self._deeds.get(deed_id) or {}).get("images") or [], key=lambda i: i.get("image_page") or 0)
        if not imgs:
            return None
        row = next((r for r in self.rows if r.get("store_path") == imgs[0].get("store_path")
                    and r.get("sha256") == imgs[0].get("sha256")), None)
        return row["url"] if row else None


# ---------------------------------------------------------------- today's lots and neighborhoods

def _today_lots(build_dir: Path) -> tuple[_Overlaps, dict[str, str | None]]:
    """Today's lots, each lot id's polygons together, and each lot's address in the newest city data."""
    parts: dict[str, list] = {}
    address: dict[str, str | None] = {}
    for f in geo.features(build_dir, TODAY):
        p = f["properties"]
        if p.get("kind") != "lot" or not p.get("lot") or not f.get("geometry"):
            continue
        parts.setdefault(p["lot"], []).append(shape(f["geometry"]))
        if address.get(p["lot"]) is None:
            address[p["lot"]] = p.get("address")
    lots = sorted(parts)
    return _Overlaps(lots, [gs[0] if len(gs) == 1 else shapely.union_all(gs) for gs in (parts[l] for l in lots)]), address


def neighborhoods_copy(data_dir: Path, store_dir: Path) -> Path | None:
    """The saved city-neighborhoods GeoJSON, by its manifest row: from the local cache, else restored from the
    bucket. None when no row's copy is in either."""
    rows = [r for r in S.manifest_rows(data_dir) if r.get("dataset") == NEIGHBORHOODS
            and str(r.get("store_path", "")).endswith(".geojson")]
    store = Store(root=store_dir, data_dir=data_dir)
    for r in reversed(rows):
        try:
            return store.path(r)
        except StoreError:
            continue
    return None


def _neighborhoods(path: Path) -> _Overlaps:
    feats = [f for f in json.loads(path.read_text(encoding="utf-8"))["features"] if f.get("geometry")]
    return _Overlaps([f["properties"][NAME_FIELD] for f in feats], [shape(f["geometry"]) for f in feats])


# ---------------------------------------------------------------- the sync

def _searched(note: dict) -> list[dict]:
    return [{k: e.get(k) for k in G.SEARCHED_KEYS} for e in note.get("searched") or []]


def _closing(era: _Era, row: dict, g_map, ev: _Evidence) -> tuple[str | None, list[str]]:
    """The how and sources that match what the era now shows where an open row's gap was."""
    p = G.props(row)
    if p.get("scope") == "lot" and p.get("lot"):
        lot = p["lot"]
        drawn = era.features_of_lot(lot)
        if drawn:
            fp = drawn[0]["properties"]
            if p["id"] != f"{era.id}:{lot}" and fp.get("shade") == "condo":
                # A condominium unit's note is gone: the unit's row names an owner now. A unit's note id is its
                # source id (docs/DATA.md "Ids").
                units = (era.sources.get(fp.get("source")) or {}).get("units") or []
                named = [u["source"] for u in units if u.get("source") == p["id"] and u.get("name")]
                if named:
                    return "owner_shown", named
            how, srcs = _shown(era, [fp], ev)
            if how:
                return how, srcs
        if not drawn or all(f["properties"].get("shade") == "fog" for f in drawn):
            return _retraced(era, g_map, exclude=p["id"])
        return None, []
    # ground and the outside-map area: what covers most of its ground now
    over = era.overlapping(g_map) if g_map is not None else []
    by_shade: Counter = Counter()
    for fp, a in over:
        by_shade["fog" if fp.get("shade") == "fog" else fp.get("shade")] += a
    if not by_shade:
        return None, []
    top = max(by_shade, key=lambda s: (by_shade[s], s))
    if top == "fog":
        return _retraced(era, g_map, exclude=p["id"])
    return _shown(era, [fp for fp, _ in over if fp.get("shade") == top], ev)


def _shown(era: _Era, fps: list[dict], ev: _Evidence) -> tuple[str | None, list[str]]:
    """owner_shown with the owners' source ids, sheet_placed with the sheets' manifest URLs, or deed_found
    with the deeds' first page URLs, for features of one shade."""
    shade = fps[0].get("shade") if fps else None
    out: list[str] = []
    if shade == "owner":
        for fp in fps:
            if fp.get("source"):
                out.append(fp["source"])
            lot = fp.get("lot")
            for oid in (fp.get("owners") or [])[1:]:
                out.extend(s for s in (era.owners.get(oid) or {}).get("sources") or []
                           if lot and s.startswith(f"{era.id}:{lot}:"))
        return "owner_shown", sorted(set(out), key=out.index)
    if shade == "condo":
        for fp in fps:
            units = (era.sources.get(fp.get("source")) or {}).get("units") or []
            named = [u["source"] for u in units if u.get("name") and u.get("source")]
            out.extend(named or ([fp["source"]] if fp.get("source") else []))
        return "owner_shown", sorted(set(out), key=out.index)
    if shade == "not_yet_transcribed":
        if era.kind == "deed":
            deeds = [(fp.get("registry") or {}).get("deed") for fp in fps]
            out = [u for d in deeds if d and (u := ev.deed_url(d))]
            return "deed_found", sorted(set(out), key=out.index)
        sheets = [s for fp in fps for s in fp.get("sheets") or []]
        out = [u for s in sorted(set(sheets)) if (u := ev.sheet_url(s))]
        return "sheet_placed", sorted(set(out), key=out.index)
    return None, []


def _retraced(era: _Era, g_map, exclude: str) -> tuple[str | None, list[str]]:
    """lot_retraced, naming the lot ids and the gap ids now over the ground."""
    if g_map is None:
        return None, []
    lots, gap_ids = set(), set()
    for fp, _ in era.overlapping(g_map):
        if fp.get("kind") == "lot" and fp.get("lot"):
            lots.add(fp["lot"])
        if fp.get("shade") == "fog" and fp.get("note") and fp["note"] != exclude:
            gap_ids.add(fp["note"])
    return "lot_retraced", sorted(lots) + sorted(gap_ids)


def sync(gaps_dir: Path = G.GAPS_DIR, build_dir: Path | None = None, data_dir: Path | None = None,
         store_dir: Path | None = None, by: str | None = None, date: str | None = None) -> tuple[dict, list[str]]:
    """Open, refresh and close the log's lot and ground rows from the built eras. Returns the count of each
    thing done and the problems found; writes data/gaps/gaps.jsonl unless the log or the build cannot be read."""
    from landmap import paths
    build_dir = Path(build_dir or paths.BUILD_DIR)
    data_dir = Path(data_dir or paths.DATA_DIR)
    store_dir = Path(store_dir) if store_dir else paths.source_store()
    log = gaps_dir / G.LOG
    rows, problems = G.read_rows(log)
    if problems:
        raise G.GapError(problems)
    if not (build_dir / "eras.json").is_file():
        raise G.GapError([f"{build_dir / 'eras.json'} is missing: run make build before sync"])
    hoods_path = neighborhoods_copy(data_dir, store_dir)
    if hoods_path is None:
        raise G.GapError([f"no saved {NEIGHBORHOODS} copy: no manifest row in {data_dir / 'manifest'} names a "
                          f".geojson of that dataset found in the source store {store_dir} or its bucket"])
    if not (geo.era_dir(build_dir, TODAY) / "lots.geojson").is_file():
        raise G.GapError([f"{geo.era_dir(build_dir, TODAY) / 'lots.geojson'} is missing: today's lots and "
                          "addresses come from it"])
    who = G.actor(by)
    when = date or G.today()
    reasons = G.load_reasons(gaps_dir)
    where = G.load_where(gaps_dir)
    today_lots, address = _today_lots(build_dir)
    hoods = _neighborhoods(hoods_path)
    ev = _Evidence(data_dir)

    by_id = {G.row_id(r): r for r in rows}
    done: Counter = Counter()
    problems = []

    def place(geometry: dict | None) -> tuple[list[str], list[str], list[str], object]:
        if geometry is None:
            return [], [], [], None
        g_map = geo.to_map([shape(geometry)])[0]
        lots = sorted(today_lots.names[i] for i, _ in today_lots.areas(g_map))
        addrs: list[str] = []
        for lot in lots:
            a = address.get(lot)
            if a and a not in addrs:
                addrs.append(a)
        names = sorted({hoods.names[i] for i, _ in hoods.areas(g_map)})
        return lots, addrs, names, g_map

    built: dict[str, _Era] = {}
    for entry in geo.era_list(build_dir):
        if (geo.era_dir(build_dir, entry["era"]) / "lots.geojson").is_file():
            built[entry["era"]] = _Era(build_dir, entry)

    # Open and refresh: every gap each era shows.
    for era in built.values():
        for nid in sorted(era.gaps):
            gap = era.gaps[nid]
            note = era.notes.get(nid)
            if note is None:
                problems.append(f"{nid}: shown in era {era.id} with no note in its notes.json; no row written")
                continue
            if not gap["geometries"]:
                problems.append(f"{nid}: shown in era {era.id} with no geometry; no row written")
                continue
            geometry = _wgs_geometry(gap["geometries"])
            lots, addrs, names, _ = place(geometry)
            fresh = {"today_lots": lots, "addresses": addrs, "neighborhoods": names, "searched": _searched(note)}
            row = by_id.get(nid)
            if row is not None and (G.props(row).get("scope") != gap["scope"] or G.props(row).get("era") != era.id):
                problems.append(f"{nid}: the log's row is a {G.props(row).get('scope')} row of era "
                                f"{G.props(row).get('era')}, but era {era.id} shows it as a {gap['scope']} gap; "
                                "left as it is")
                continue
            if row is None:
                p = {"id": nid, "scope": gap["scope"], "era": era.id, "years": [era.year, era.year],
                     "lot": gap["lot"], **fresh, "reason": note.get("reason"),
                     "might_exist": [{"where": e["where"], "what": e["what"], "url": e.get("url"), "checked": None}
                                     for e in where.get(note.get("reason"), [])],
                     "history": [{"date": when, "status": "open", "by": who, "how": None, "sources": []}]}
                row = G._ordered({"type": "Feature", "geometry": geometry, "properties": p})
                rows.append(row)
                by_id[nid] = row
                done["opened"] += 1
            else:
                row["geometry"] = geometry
                G.props(row).update(fresh)
                if G.status(row) != "open":
                    G.props(row)["reason"] = note.get("reason")
                    G.props(row)["history"].append(
                        {"date": when, "status": "open", "by": who, "how": None, "sources": []})
                    done["reopened"] += 1
                else:
                    done["refreshed"] += 1
            problems.extend(G.row_problems(row, reasons))

    # Close: every open lot or ground row (and outside-map area row) whose gap its era no longer shows.
    for row in rows:
        p = G.props(row)
        era = built.get(p.get("era"))
        outside = p.get("scope") == "area" and p.get("era") and p.get("id") == f"gap-{p['era']}-outside-map"
        if era is None or G.status(row) != "open" or not (p.get("scope") in G.NOTE_SCOPES or outside):
            continue
        if p.get("id") in era.gaps:
            continue
        g_map = geo.to_map([shape(row["geometry"])])[0] if row.get("geometry") else None
        how, srcs = _closing(era, row, g_map, ev)
        if not how or not srcs:
            problems.append(f"{p.get('id')}: era {era.id} no longer shows this gap, and nothing sync can name "
                            "fills its ground (an owner, a placed sheet, a deed, or lots and gaps over it); "
                            "left open")
            continue
        if outside:
            how = G.WIDER_HOW
        p["history"].append({"date": when, "status": "closed", "by": who, "how": how, "sources": srcs})
        done[f"closed {how}"] += 1
        problems.extend(G.row_problems(row, reasons))

    G.write_rows(log, rows)
    return dict(done), problems


def summary(done: dict) -> str:
    if not done:
        return "gap log sync: nothing to change"
    return "gap log sync: " + ", ".join(f"{n} {what}" for what, n in sorted(done.items()))
