"""Build the today era from the newest city data year: every parcel with its owner, the condominium shade
with every unit owner, or fog with a note; and the city outline.

Reads (docs/DATA.md "City data"): the parcels and the property database of the newest fiscal year that has
both in data/manifest/city.jsonl, the city boundary, data/city/condo-classes.json and data/areas/areas.geojson.
A parcel polygon whose id is listed in data/city/not-lots.json (the city's street polygon) is not a lot and is
left out (`not_lots`; every city era's build uses it).
Parcels join to property rows by map-lot ID (parcels `ML`, rows `GISID`). A parcel is a condominium when one
of its rows has a PropertyClass listed in condo-classes.json; the owner field never decides it, and a
condominium building's own row (whose owner field holds the city's placeholder text) is never shown.
An owner or co-owner value that starts with a prefix in data/city/mailing-contacts.json is a mailing contact,
not an owner, and is read as empty (`mailing_contact`; every city era's build uses it).
Every unit row of a condominium is listed on its card. A unit whose owner field is empty or a mailing contact
is listed with name null and a note saying what its row holds, under the note id that is its source id.

Each note (a fog lot, a condominium with no unit rows, or a unit with no owner named) carries the reason code that says why, and its one
searched entry, the property database, carries as its result that reason's sentence in data/gaps/reasons.json
(docs/DATA.md "Gap log"): codes and wording are data, never code.

Writes (docs/DATA.md "Built files"): city.geojson, eras/today/lots.geojson, owners.json, sources.json,
notes.json. Each owner keeps only its name and co-owner as the city spells them, with the dataset, fiscal
year and fetch date as its source: no mailing address, value, sale price or deed (spec DECIDED on living
owners).

A non-condominium parcel whose rows name more than one owner lists them all in the lot's `owners`; `owner`
and `source` are the first (rows without a unit first, then file order).

The era logic (`_Era`, `lot_features`, `write_era`, `report`) is shared with landmap.build.city_eras, which
builds the 2014 and 2020 eras the same way from headers named in data/city/eras.json (`Columns`).

CLI:
  .venv/bin/python -m landmap.build.today [--report] [--data DIR] [--store DIR] [--out DIR]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import shape

from landmap import paths
from landmap.store import Store

ERA = "today"
MANIFEST = "manifest/city.jsonl"
CONDO_CLASSES = "city/condo-classes.json"
MAILING_CONTACTS = "city/mailing-contacts.json"
NOT_LOTS = "city/not-lots.json"
AREAS = "areas/areas.geojson"
REASONS = "gaps/reasons.json"
NO_ROW, NO_NAME, NO_UNIT = "no_city_row", "no_name_on_city_row", "no_unit_row"  # codes in REASONS
NO_UNIT_NAME = "no_name_on_unit_row"
PROPERTY = re.compile(r"^city-property-fy(\d{4})$")
PARCELS = re.compile(r"^city-parcels-fy(\d{4})$")
BOUNDARY = "city-boundary"
WGS84_NAMES = {"EPSG:4326", "urn:ogc:def:crs:OGC:1.3:CRS84", "urn:ogc:def:crs:EPSG::4326", "OGC:CRS84"}
MAP_CRS = 26986  # Massachusetts State Plane Mainland meters (docs/DATA.md "Coordinates")


# ---- reading ---------------------------------------------------------------
def _read_jsonl(p: Path) -> list[dict]:
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def _newest(rows: list[dict], dataset: str, suffix: str) -> dict:
    hits = [r for r in rows if r.get("dataset") == dataset and r.get("store_path", "").lower().endswith(suffix)]
    if not hits:
        raise SystemExit(f"no manifest row for {dataset} ending {suffix}")
    return max(hits, key=lambda r: r.get("fetched_at", ""))


def _fiscal_year(rows: list[dict]) -> int:
    """The newest fiscal year with both a property database CSV and a parcels GeoJSON saved."""
    def years(pattern: re.Pattern, suffix: str) -> set[int]:
        return {int(m.group(1)) for r in rows
                if (m := pattern.match(r.get("dataset", ""))) and r.get("store_path", "").lower().endswith(suffix)}
    both = years(PROPERTY, ".csv") & years(PARCELS, ".geojson")
    if not both:
        raise SystemExit("no fiscal year has both a property database CSV and a parcels GeoJSON in the manifest")
    return max(both)


def _read_geojson_wgs84(p: Path) -> dict:
    """A GeoJSON FeatureCollection in WGS84 [lon, lat]: a copy that declares another system is converted."""
    fc = json.loads(p.read_text(encoding="utf-8"))
    crs = ((fc.get("crs") or {}).get("properties") or {}).get("name")
    if crs and crs not in WGS84_NAMES:
        t = Transformer.from_crs(crs, 4326, always_xy=True)
        for f in fc.get("features", []):
            if f.get("geometry"):
                g = shapely.transform(shape(f["geometry"]), lambda c: np.column_stack(t.transform(c[:, 0], c[:, 1])))
                f["geometry"] = shapely.geometry.mapping(g)
        fc.pop("crs", None)
    return fc


def _to_map(geoms: list) -> list:
    t = Transformer.from_crs(4326, MAP_CRS, always_xy=True)
    return [shapely.transform(g, lambda c: np.column_stack(t.transform(c[:, 0], c[:, 1]))) for g in geoms]


def _read_property(p: Path, lot_id: str = "GISID") -> dict[str, list[dict]]:
    """Rows grouped by their lot id header (GISID for today), in file order. Header names are read as the
    saved copy spells them; a copy with no byte order mark reads the same under utf-8-sig."""
    by_lot: dict[str, list[dict]] = {}
    with open(p, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            by_lot.setdefault(row[lot_id], []).append(row)
    return by_lot


def _blank(v: str | None) -> str | None:
    return v if v and v.strip() else None


def mailing_prefixes(data_dir: Path) -> tuple[str, ...]:
    """The prefixes that mark a city owner or co-owner value as a mailing contact, from data/city/mailing-contacts.json."""
    raw = json.loads((Path(data_dir) / MAILING_CONTACTS).read_text(encoding="utf-8"))["prefixes"]
    return tuple(p.casefold() for p in raw)


def mailing_contact(v: str | None, prefixes: tuple[str, ...]) -> bool:
    """True when the value starts (leading spaces and letter case ignored) with a mailing-contact prefix."""
    return bool(v) and v.lstrip().casefold().startswith(prefixes)


def not_lots(data_dir: Path) -> frozenset[str]:
    """The parcel-layer ids that name no lot (data/city/not-lots.json): every city era's build leaves their
    polygons out, so they are not lots, not fog and have no note."""
    raw = json.loads((Path(data_dir) / NOT_LOTS).read_text(encoding="utf-8"))["lot_ids"]
    return frozenset(raw)


# ---- building --------------------------------------------------------------
@dataclass(frozen=True)
class Columns:
    """Which header of a property database copy plays each part (docs/DATA.md "Past city eras"), spelled as
    the saved copy spells it; None when the copy has no such column. The defaults are the today era's."""
    lot_id: str = "GISID"
    pid: str | None = "PID"
    unit: str | None = "Unit"
    address: str | None = "Address"
    property_class: str = "PropertyClass"
    owner: str = "Owner_Name"
    co_owner: str | None = "Owner_CoOwnerName"
    map_lot: str | None = "MapLot"
    fiscal_year: str | None = "YearOfAssessment"
    repeat: str = "PID"  # the header added to a repeated source id ("Ids" in docs/DATA.md)
    no_value: frozenset = frozenset()  # cell texts read as empty in every column kept
    unit_classes: frozenset | None = None  # condo_units.classes: a row of one of these classes is a unit row
    unit_from: str | None = None  # condo_units.unit: the header holding a unit row's unit
    book_page: str | None = "BookPage"  # the deed the row cites; read only by landmap.build.city_links


class _Era:
    def __init__(self, prop: dict, year: int, reasons: dict[str, str], mailing: tuple[str, ...] = (),
                 era: str = ERA, cols: Columns = Columns(), row_address: bool = False):
        self.prop = prop  # the property database's manifest row
        self.year = year  # the fiscal year, when a row gives none
        self.reasons = reasons  # reason code -> sentence, from data/gaps/reasons.json
        self.mailing = mailing  # mailing-contact prefixes (mailing_prefixes)
        self.era = era
        self.cols = cols
        self.row_address = row_address  # source records keep their row's address (the past city eras)
        self.owners: dict[str, dict] = {}
        self.sources: dict[str, dict] = {}
        self.notes: dict[str, dict] = {}
        self._co: dict[str, set] = {}

    def _cell(self, row: dict | None, header: str | None) -> str | None:
        """A cell as written, or None when the copy has no such column or the cell holds a no-value text."""
        if header is None or row is None:
            return None
        v = row.get(header)
        return None if v in self.cols.no_value else v

    def _unit(self, row: dict) -> str | None:
        """The row's unit as the city designates it, or None for a row that is not a unit."""
        c = self.cols
        if c.unit_classes is not None:
            return _blank(self._cell(row, c.unit_from)) if row.get(c.property_class) in c.unit_classes else None
        return _blank(self._cell(row, c.unit))

    def _address(self, row: dict | None) -> str | None:
        return _blank(self._cell(row, self.cols.address))

    def _source(self, sid: str, row: dict | None, unit: str | None, name: str | None, co: str | None,
                address: str | None = None) -> dict:
        fy = self._cell(row, self.cols.fiscal_year) or ""
        src = {
            "id": sid,
            "kind": "city",
            "era": self.era,
            "dataset": self.prop["dataset"],
            "title": self.prop["title"],
            "url": self.prop["url"],
            "store_path": self.prop["store_path"],
            "fetched_at": self.prop["fetched_at"],
            "fiscal_year": int(fy) if fy.isdigit() else self.year,
            "pid": self._cell(row, self.cols.pid),
            "map_lot": self._cell(row, self.cols.map_lot),
            "unit": unit,
            "name": name,
            "co_owner": co,
        }
        if self.row_address:
            src["address"] = address
        self.sources[sid] = src
        return src

    def _person(self, v: str | None) -> str | None:
        """An owner or co-owner field as the city spells it, or None when empty or a mailing contact."""
        return None if mailing_contact(v, self.mailing) else _blank(v)

    def _owner_of(self, row: dict) -> str | None:
        return self._person(self._cell(row, self.cols.owner))

    def _co_owner_of(self, row: dict) -> str | None:
        return self._person(self._cell(row, self.cols.co_owner))

    def _unique(self, sid: str, row: dict) -> str:
        return sid if sid not in self.sources else f"{sid}:{row[self.cols.repeat]}"

    def _owner(self, name: str, co: str | None, sid: str, lot: str, unit: str | None) -> str:
        oid = f"{self.era}:{name}"
        rec = self.owners.setdefault(oid, {"id": oid, "era": self.era, "name": name, "co_owner": None,
                                           "lots": [], "units": [], "sources": [], "color_index": None})
        self._co.setdefault(oid, set()).add(co)
        if unit is None:
            if lot not in rec["lots"]:
                rec["lots"].append(lot)
        else:
            rec["units"].append([lot, unit])
        rec["sources"].append(sid)
        return oid

    def _note(self, lot: str, text: str, reason: str, nid: str | None = None) -> str:
        nid = nid or f"{self.era}:{lot}"
        self.notes[nid] = {"id": nid, "era": self.era, "text": text, "reason": reason, "searched": [{
            "dataset": self.prop["dataset"], "sheet": None, "query": None,
            "title": self.prop["title"], "url": self.prop["url"], "store_path": self.prop["store_path"],
            "result": self.reasons[reason]}]}
        return nid

    def lot(self, lot: str, rows: list[dict], condo_classes: set[str]) -> dict:
        """The lot's properties (without area), recording its owners, sources and notes.

        A condominium is a lot with a row of a `condo_classes` class (its building row); or, in an era whose
        copy marks units but no building (`Columns.unit_classes`), a lot with rows, every one a unit row,
        whose source record is its first unit row and whose address is null (a unit's address is not the
        building's)."""
        base = {"kind": "lot", "lot": lot, "shade": None, "owner": None, "owners": [], "color_index": None,
                "source": None, "note": None, "sheets": [], "area": None, "address": None}
        label = f"the city's {self.prop['title']}"
        cls = self.cols.property_class
        uc = self.cols.unit_classes

        bldg = next((r for r in rows if r[cls] in condo_classes), None)
        units_only = uc is not None and bool(rows) and all(r[cls] in uc for r in rows)
        if bldg is not None or units_only:
            sid = f"{self.era}:{lot}"
            head = bldg if bldg is not None else rows[0]
            address = self._address(bldg) if bldg is not None else None
            src = self._source(sid, head, None, None, None, address)
            units = []
            for r in rows:
                unit = self._unit(r)
                if unit is None or r[cls] in condo_classes:
                    continue
                name = self._owner_of(r)
                co = self._co_owner_of(r)
                usid = self._unique(f"{sid}:{unit}", r)
                self._source(usid, r, unit, name, co, self._address(r))
                note = None
                if name is None:
                    # Listed with no owner named, never dropped; its note id is its source id.
                    what = ("names only a mailing contact, not an owner" if _blank(self._cell(r, self.cols.owner))
                            else "is empty")
                    note = self._note(lot, f"No owner named: {label} has a row for unit {unit} of map-lot ID "
                                           f"{lot}, and its owner field {what}.", NO_UNIT_NAME, nid=usid)
                else:
                    self._owner(name, co, usid, lot, unit)
                units.append({"unit": unit, "name": name, "co_owner": co, "source": usid, "note": note})
            src["units"] = units
            base.update(shade="condo", source=sid, address=address)
            if not units:
                base["note"] = self._note(lot, f"No unit owners found: {label} marks map-lot ID {lot} as a "
                                               f"condominium building but has no unit row for it.", NO_UNIT)
            return base

        named = [r for r in rows if self._owner_of(r)]
        if not named:
            if not rows:
                why, reason = "has no row for", NO_ROW
            elif any(_blank(self._cell(r, self.cols.owner)) for r in rows):
                why, reason = "names only a mailing contact, not an owner, on its rows for", NO_NAME
            else:
                why, reason = "names no owner on any row for", NO_NAME
            base.update(shade="fog", note=self._note(lot, f"No owner found: {label} {why} map-lot ID {lot}.", reason))
            return base

        named.sort(key=lambda r: 1 if self._unit(r) else 0)  # stable: rows without a unit first
        seen: dict[tuple, str] = {}
        for r in named:
            name, co, unit = self._cell(r, self.cols.owner), self._co_owner_of(r), self._unit(r)
            if (name, co) in seen:
                continue
            sid = (f"{self.era}:{lot}" if not seen
                   else self._unique(f"{self.era}:{lot}:{unit or self._cell(r, self.cols.pid)}", r))
            self._source(sid, r, unit, name, co, self._address(r))
            seen[(name, co)] = self._owner(name, co, sid, lot, None)
            if base["owner"] is None:
                base.update(owner=seen[(name, co)], source=sid)
        base["owners"] = list(dict.fromkeys(seen.values()))
        first = next((r for r in rows if not self._unit(r)), rows[0])
        base.update(shade="owner", address=self._address(first))
        return base

    def finish(self) -> None:
        for oid, rec in self.owners.items():
            cos = self._co[oid]
            rec["co_owner"] = next(iter(cos)) if len(cos) == 1 else None


def _reasons(data_dir: Path) -> dict[str, str]:
    """data/gaps/reasons.json's sentences; the build stops when it is missing or lacks a code this module writes."""
    p = data_dir / REASONS
    if not p.is_file():
        raise SystemExit(f"{p} is missing: the today era's notes take their reasons from it")
    reasons = json.loads(p.read_text(encoding="utf-8"))["reasons"]
    missing = [c for c in (NO_ROW, NO_NAME, NO_UNIT, NO_UNIT_NAME) if not (reasons.get(c) or "").strip()]
    if missing:
        raise SystemExit(f"{p} gives no sentence for {', '.join(missing)}")
    return reasons


def _areas(data_dir: Path) -> list[tuple[str, object]]:
    p = data_dir / AREAS
    if not p.is_file():
        return []
    fc = _read_geojson_wgs84(p)
    feats = fc.get("features", [])
    geoms = _to_map([shape(f["geometry"]) for f in feats])
    for g in geoms:
        shapely.prepare(g)
    return [(f["properties"]["id"], g) for f, g in zip(feats, geoms)]


def _write_json(p: Path, obj) -> None:
    """Built files are written compact (docs/DATA.md "Built files"): the browser downloads them, nobody diffs them."""
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")


def lot_features(era: _Era, parcels: dict, by_lot: dict[str, list[dict]], condo_classes: set[str],
                 areas: list[tuple[str, object]], lot_id: str = "ML",
                 skip: frozenset[str] = frozenset()) -> list[dict]:
    """One feature per parcel polygon, each lot id's properties made once (several polygons can share an
    id), with the area its representative point lies in. A polygon whose id is in `skip` (`not_lots`) is
    left out."""
    feats = [f for f in parcels.get("features", [])
             if f.get("geometry") and str(f["properties"].get(lot_id) or "") not in skip]
    points = []
    if areas and feats:
        points = [g.representative_point() for g in _to_map([shape(f["geometry"]) for f in feats])]
    done: dict[str, dict] = {}
    out_feats = []
    for i, f in enumerate(feats):
        lot = str(f["properties"].get(lot_id) or "")
        if lot not in done:
            done[lot] = era.lot(lot, by_lot.get(lot, []), condo_classes)
        props = dict(done[lot])
        if areas:
            props["area"] = next((aid for aid, g in areas if g.contains(points[i])), None)
        out_feats.append({"type": "Feature", "properties": props, "geometry": f["geometry"]})
    era.finish()
    return out_feats


def write_era(out_dir: Path, era: _Era, out_feats: list[dict]) -> None:
    d = Path(out_dir) / "eras" / era.era
    _write_json(d / "lots.geojson", {"type": "FeatureCollection", "features": out_feats})
    _write_json(d / "owners.json", era.owners)
    _write_json(d / "sources.json", era.sources)
    _write_json(d / "notes.json", era.notes)


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    data_dir, store_dir, out_dir = Path(data_dir), Path(store_dir), Path(out_dir)
    rows = _read_jsonl(data_dir / MANIFEST)
    year = _fiscal_year(rows)
    prop = _newest(rows, f"city-property-fy{year}", ".csv")
    parcels_row = _newest(rows, f"city-parcels-fy{year}", ".geojson")
    boundary_row = _newest(rows, BOUNDARY, ".geojson")
    condo_classes = set(json.loads((data_dir / CONDO_CLASSES).read_text(encoding="utf-8"))["building_classes"])

    store = Store(root=store_dir, data_dir=data_dir)  # a copy evicted from the cache comes back from S3
    by_lot = _read_property(store.path(prop))
    parcels = _read_geojson_wgs84(store.path(parcels_row))
    era = _Era(prop, year, _reasons(data_dir), mailing_prefixes(data_dir))
    out_feats = lot_features(era, parcels, by_lot, condo_classes, _areas(data_dir), skip=not_lots(data_dir))

    boundary = _read_geojson_wgs84(store.path(boundary_row))
    outline = [f for f in boundary.get("features", []) if f.get("geometry")]
    if len(outline) != 1:
        geom = shapely.geometry.mapping(shapely.union_all([shape(f["geometry"]) for f in outline]))
    else:
        geom = outline[0]["geometry"]
    _write_json(out_dir / "city.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"dataset": boundary_row["dataset"]}, "geometry": geom}]})

    write_era(out_dir, era, out_feats)


# ---- report ----------------------------------------------------------------
def report(data_dir: Path, out_dir: Path, era: str = ERA) -> dict:
    """Counts read back from one city era's built files."""
    d = Path(out_dir) / "eras" / era
    lots = json.loads((d / "lots.geojson").read_text(encoding="utf-8"))["features"]
    sources = json.loads((d / "sources.json").read_text(encoding="utf-8"))
    owners = json.loads((d / "owners.json").read_text(encoding="utf-8"))
    shades = [f["properties"]["shade"] for f in lots]
    condo_lots = {f["properties"]["lot"] for f in lots if f["properties"]["shade"] == "condo"}
    areas = []
    p = Path(data_dir) / AREAS
    if p.is_file():
        for f in json.loads(p.read_text(encoding="utf-8"))["features"]:
            aid = f["properties"]["id"]
            areas.append({"id": aid, "label": f["properties"].get("label"),
                          "parcels": sum(1 for x in lots if x["properties"]["area"] == aid)})
    any_src = next(iter(sources.values()), {})
    return {
        "dataset": any_src.get("dataset"),
        "fiscal_year": any_src.get("fiscal_year"),
        "parcels": len(lots),
        "owners": shades.count("owner"),
        "condominiums": shades.count("condo"),
        "fog": shades.count("fog"),
        "units": sum(len(sources[f"{era}:{lot}"].get("units", [])) for lot in condo_lots),
        "units_with_no_owner_named": sum(1 for lot in condo_lots for u in sources[f"{era}:{lot}"].get("units", [])
                                         if u["name"] is None),
        "owner_records": len(owners),
        "parcels_with_several_owners": sum(1 for f in lots if len(f["properties"]["owners"]) > 1),
        "condominiums_with_no_unit_rows": sum(1 for f in lots if f["properties"]["shade"] == "condo"
                                              and f["properties"]["note"]),
        "areas": areas,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.build.today", description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true", help="print the counts after building")
    ap.add_argument("--data", type=Path, default=paths.DATA_DIR)
    ap.add_argument("--store", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=paths.BUILD_DIR)
    args = ap.parse_args(argv)
    store = args.store or paths.source_store()
    build(args.data, store, args.out)
    if args.report:
        r = report(args.data, args.out)
        print(f"today era: {r['dataset']}, fiscal year {r['fiscal_year']}")
        print(f"parcels: {r['parcels']}")
        print(f"owners: {r['owners']} (owner records: {r['owner_records']}; "
              f"parcels listing more than one owner: {r['parcels_with_several_owners']})")
        print(f"condominiums: {r['condominiums']} (with no unit rows: {r['condominiums_with_no_unit_rows']})")
        print(f"units: {r['units']} (with no owner named: {r['units_with_no_owner_named']})")
        print(f"fog: {r['fog']}")
        total = r["owners"] + r["condominiums"] + r["fog"]
        print(f"owners + condominiums + fog = {total} ({'equals' if total == r['parcels'] else 'DIFFERS FROM'} parcels)")
        for a in r["areas"]:
            print(f"area {a['id']} ({a['label']}): {a['parcels']} parcels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
