"""The search index: today's addresses (each to today's lot), streets (each to its lots), and every owner
spelling of every era, unit owners included, each with its eras and lots (spec "What the user sees",
rule 1, acceptance 7).

- **Addresses** come from the newest city data: every `Address` of the property database's rows (buildings
  and condominium units) joined to today's lot by `GISID`, and, when the city's address points are saved
  (`city-address-points` in data/manifest/city.jsonl), every `Full_Addr` joined by `ml`. An address whose
  lot has no parcel on the map is left out, since there is nothing to go to. `center` is the address
  point, or else the lot's representative point.
- **Streets** are the addresses' streets: an address point's `StName`, or a property row's `Address` with
  its leading house number (its first word, when that holds a digit) taken off. Spellings that differ only
  in case or spacing are one street, shown in its most frequent spelling. `bbox` bounds the street's lots.
- **Owners** are grouped by spelling, exactly as each source spells it. Each row is one era's owner record
  (owner records never span eras), with its lots and units and today's addresses at them: in the today era
  the addresses of its lots (a unit's own address when the city gives one); in a past era the addresses of
  the today's lots that list its lots under rule 8 (landmap.build.overlap), and for a name point, which
  has no area, of the today's lots it lies in. A spelling found in more than
  one era is flagged `same_name_not_confirmed`, which the screen shows as "same name, not confirmed the
  same person".

`lookup(index, text)` matches text to the index as the assistant's search tool does: whole entries,
ignoring case and runs of spaces.

Reads: build/eras.json and each era's lots.geojson and owners.json; data/manifest/city.jsonl and the saved
property database and address points. Writes: build/search.json.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

from landmap.build import geo, overlap
from landmap.build import today as T
from landmap.store import Store

ADDRESS_POINTS = "city-address-points"
NUMBER = re.compile(r"\d")


def norm(text: str | None) -> str:
    return " ".join((text or "").split()).casefold()


def street_of(address: str | None) -> str | None:
    """The street of an address as the city writes it: the address without its leading house number."""
    words = (address or "").split()
    if words and NUMBER.search(words[0]):
        words = words[1:]
    return " ".join(words) or None


def _lot_centers(feats: list[dict]) -> dict[str, tuple]:
    lots: dict[str, list] = {}
    for f in feats:
        p = f["properties"]
        if p.get("kind") == "lot" and p.get("lot") is not None and f.get("geometry"):
            lots.setdefault(p["lot"], []).append(shape(f["geometry"]))
    out = {}
    for lot, gs in lots.items():
        g = gs[0] if len(gs) == 1 else shapely.union_all(gs)
        out[lot] = (g.representative_point(), g.bounds)
    return out


def _point(pt) -> list[float]:
    return [round(pt.x, 7), round(pt.y, 7)]


def _city_rows(data_dir: Path, store_dir: Path) -> tuple[dict[str, list[dict]], list[dict]]:
    """The newest property database's rows by GISID, and the saved address points (empty if none)."""
    rows = T._read_jsonl(Path(data_dir) / T.MANIFEST)
    fy = T._fiscal_year(rows)
    prop = T._newest(rows, f"city-property-fy{fy}", ".csv")
    store = Store(root=store_dir, data_dir=data_dir)  # a copy evicted from the cache comes back from the bucket
    by_lot = T._read_property(store.path(prop))
    pts: list[dict] = []
    if any(r.get("dataset") == ADDRESS_POINTS and r.get("store_path", "").lower().endswith(".geojson") for r in rows):
        row = T._newest(rows, ADDRESS_POINTS, ".geojson")
        pts = T._read_geojson_wgs84(store.path(row)).get("features", [])
    return by_lot, pts


def _addresses_and_streets(today_feats, by_lot, pts):
    centers = _lot_centers(today_feats)
    seen: dict[tuple[str, str], dict] = {}
    street_lots: dict[str, set[str]] = {}
    spellings: dict[str, Counter] = {}
    skipped = 0

    def add(address, lot, center, street):
        nonlocal skipped
        address = " ".join((address or "").split())
        if not address or lot is None:
            return
        if lot not in centers:
            skipped += 1
            return
        seen.setdefault((norm(address), lot), {"address": address, "lot": lot, "center": center or _point(centers[lot][0])})
        if street:
            street_lots.setdefault(norm(street), set()).add(lot)
            spellings.setdefault(norm(street), Counter())[street] += 1

    for f in pts:
        p = f.get("properties") or {}
        g = shape(f["geometry"]) if f.get("geometry") else None
        add(p.get("Full_Addr"), p.get("ml"), _point(g) if g is not None and g.geom_type == "Point" else None,
            " ".join((p.get("StName") or "").split()) or street_of(p.get("Full_Addr")))
    for lot, rows in by_lot.items():
        for r in rows:
            add(r.get("Address"), lot, None, street_of(r.get("Address")))

    addresses = sorted(seen.values(), key=lambda a: (norm(a["address"]), a["lot"]))
    streets = []
    for key in sorted(street_lots):
        lots = sorted(street_lots[key])
        b = np.array([centers[x][1] for x in lots])
        name = min(spellings[key].items(), key=lambda kv: (-kv[1], kv[0]))[0]
        streets.append({"street": name, "lots": lots,
                        "bbox": [round(float(v), 7) for v in (b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max())]})
    return addresses, streets, skipped


def _owners(out_dir: Path, data_dir: Path, today_feats, by_lot) -> list[dict]:
    lot_address = {}
    for f in today_feats:
        p = f["properties"]
        if p.get("kind") == "lot" and p.get("address"):
            lot_address.setdefault(p["lot"], p["address"])
    unit_address = {}
    for lot, rows in by_lot.items():
        for r in rows:
            unit = (r.get("Unit") or "").strip()
            if unit and (r.get("Address") or "").strip():
                unit_address.setdefault((lot, unit), " ".join(r["Address"].split()))

    # past lot -> today's lots that list it under rule 8, per era
    listed: dict[str, dict[str, list[str]]] = {}
    for t, eras in sorted(overlap.compute(data_dir, out_dir).items()):
        for era, rows in eras.items():
            for row in rows:
                listed.setdefault(era, {}).setdefault(row["lot"], []).append(t)
    # a name point has no area for rule 8: it takes the today's lots it lies in
    t_lots = [f["properties"]["lot"] for f in today_feats if f["properties"].get("kind") == "lot"]
    if t_lots:
        tree = shapely.STRtree(np.array([shape(f["geometry"]) for f in today_feats
                                         if f["properties"].get("kind") == "lot"], dtype=object))
        for e in geo.era_list(out_dir):
            if e["era"] == T.ERA:
                continue
            for f in geo.features(out_dir, e["era"]):
                p = f["properties"]
                if p.get("kind") == "name_point" and p.get("lot"):
                    hits = tree.query(shape(f["geometry"]), predicate="intersects")
                    listed.setdefault(e["era"], {})[p["lot"]] = sorted({t_lots[i] for i in hits})

    groups: dict[str, dict] = {}
    for e in geo.era_list(out_dir):
        era = e["era"]
        owners = geo.load(geo.era_dir(out_dir, era) / "owners.json") or {}
        for oid in sorted(owners):
            rec = owners[oid]
            addrs: list[str] = []
            if era == T.ERA:
                addrs += [lot_address[x] for x in rec.get("lots", []) if x in lot_address]
                addrs += [unit_address.get((x, u)) or lot_address.get(x) for x, u in rec.get("units", [])]
            else:
                for x in rec.get("lots", []) + [lu[0] for lu in rec.get("units", [])]:
                    addrs += [lot_address[t] for t in listed.get(era, {}).get(x, []) if t in lot_address]
            g = groups.setdefault(rec["name"], {"spelling": rec["name"], "same_name_not_confirmed": False, "rows": []})
            g["rows"].append({"era": era, "owner": oid, "lots": list(rec.get("lots", [])),
                              "units": [list(u) for u in rec.get("units", [])],
                              "today_addresses": list(dict.fromkeys(a for a in addrs if a))})
    out = []
    for name in sorted(groups, key=lambda s: (norm(s), s)):
        g = groups[name]
        g["same_name_not_confirmed"] = len({r["era"] for r in g["rows"]}) > 1
        out.append(g)
    return out


def index(data_dir: Path, store_dir: Path, out_dir: Path) -> dict:
    today_feats = geo.features(out_dir, T.ERA)
    by_lot, pts = _city_rows(data_dir, store_dir)
    addresses, streets, _ = _addresses_and_streets(today_feats, by_lot, pts)
    return {"addresses": addresses, "streets": streets, "owners": _owners(Path(out_dir), Path(data_dir), today_feats, by_lot)}


def lookup(idx: dict, text: str) -> dict:
    """Entries of each group whose address, street or spelling equals `text`, ignoring case and spacing."""
    q = norm(text)
    return {"addresses": [a for a in idx["addresses"] if norm(a["address"]) == q],
            "streets": [s for s in idx["streets"] if norm(s["street"]) == q],
            "owners": [o for o in idx["owners"] if norm(o["spelling"]) == q]}


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    T._write_json(Path(out_dir) / "search.json", index(data_dir, store_dir, out_dir))
