"""Build the past city eras (2014 and 2020) from data/city/eras.json, the way landmap.build.today builds today:
every lot in that year's parcels with its owner from that year's property database, the condominium shade with
every unit owner, or fog with a note.

Reads (docs/DATA.md "Past city eras"): for each era in data/city/eras.json, the parcels and property database
copies it names (their manifest rows in data/manifest/city.jsonl), and, when `address_file` is set, the
addresses of that other copy joined by `address_join`; data/city/mailing-contacts.json, data/city/not-lots.json,
data/gaps/reasons.json and data/areas/areas.geojson. Rows join to parcels by the era's `lot_id` header only:
never by an account number or an address. A parcel polygon whose id is in not-lots.json (2014's street
polygon) is left out, as in the today era.

Keeps only the columns the era's `property` keys name, with `no_value` texts read as empty: no owner address,
value, tax, sale price, sale date or book and page (spec DECIDED on living owners). Each source record keeps its
row's address too, so a 2014 unit's address stays with its owner. A lot with no row whose id begins the
row id (`pid`) of rows that join no parcel (such as the 2014 rows with GIS ID 0) says so in its note, so the gap
log points the next researcher at them; those rows are still never joined.

Writes (docs/DATA.md "Built files"): eras/<era>/lots.geojson, owners.json, sources.json and notes.json for
each era.

CLI:
  .venv/bin/python -m landmap.build.city_eras [--report] [--data DIR] [--store DIR] [--out DIR]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from landmap import paths
from landmap.build import today as T
from landmap.store import Store

ERAS = "city/eras.json"
ROLES = ("lot_id", "pid", "building", "unit", "address", "property_class", "owner", "co_owner")


def _eras(data_dir: Path) -> list[dict]:
    p = Path(data_dir) / ERAS
    if not p.is_file():
        return []
    return json.loads(p.read_text(encoding="utf-8"))["eras"]


def _row_for(rows: list[dict], dataset: str, file: str) -> dict:
    """The newest manifest row of `dataset` whose saved copy is named `file`."""
    hits = [r for r in rows if r.get("dataset") == dataset and r.get("store_path", "").split("/")[-1] == file]
    if not hits:
        raise SystemExit(f"no manifest row for {dataset} file {file}")
    return max(hits, key=lambda r: r.get("fetched_at", ""))


def columns(e: dict) -> T.Columns:
    """The era's headers from data/city/eras.json, as a Columns for the shared builder."""
    p = e["property"]
    missing = [k for k in ROLES + ("no_value",) if k not in p]
    if missing or "condo_building_classes" not in e:
        raise SystemExit(f"data/city/eras.json era {e['era']} lacks {', '.join(missing or ['condo_building_classes'])}")
    units = e.get("condo_units")
    unit_from = units["unit"] if units else None
    # A repeated id gets the row id added; when the row id is the unit itself (2014's Account Number), the
    # building number tells the rows apart instead (docs/DATA.md "Ids").
    repeat = p["building"] if unit_from is not None and unit_from == p["pid"] and p["building"] else p["pid"]
    return T.Columns(lot_id=p["lot_id"], pid=p["pid"], unit=p["unit"], address=p["address"],
                     property_class=p["property_class"], owner=p["owner"], co_owner=p["co_owner"],
                     map_lot=None, fiscal_year=None, repeat=repeat, no_value=frozenset(p["no_value"]),
                     unit_classes=frozenset(units["classes"]) if units else None, unit_from=unit_from)


def _read_rows(store: Store, manifest: list[dict], e: dict) -> tuple[dict, dict[str, list[dict]]]:
    """(property manifest row, rows grouped by lot id). Each row keeps only the headers its role keys name;
    with `address_file`, a row's address is that file's non-blank address for its `address_join` value,
    with runs of spaces collapsed, or none when the file gives none or more than one."""
    p = e["property"]
    prop = _row_for(manifest, p["dataset"], p["file"])
    keep = [h for h in dict.fromkeys(p[k] for k in ROLES) if h]
    addresses: dict[str, str | None] | None = None
    if p.get("address_file"):
        arow = _row_for(manifest, p["dataset"], p["address_file"])
        found: dict[str, set] = {}
        with open(store.path(arow), encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                v = r[p["address"]]
                if v and v.strip() and v not in p["no_value"]:
                    found.setdefault(r[p["address_join"]], set()).add(" ".join(v.split()))
        addresses = {k: next(iter(v)) if len(v) == 1 else None for k, v in found.items()}

    by_lot: dict[str, list[dict]] = {}
    with open(store.path(prop), encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            row = {h: r.get(h) for h in keep if h in r}
            if addresses is not None:
                row[p["address"]] = addresses.get(r[p["address_join"]])
            by_lot.setdefault(row[p["lot_id"]], []).append(row)
    return prop, by_lot


def _unjoined_hint(era: T._Era, lot: str, by_lot: dict[str, list[dict]], parcel_lots: set[str]) -> str | None:
    """A sentence naming the rows that join no parcel but whose row id begins this lot's id, or None."""
    c = era.cols
    hits = [(lid, r) for lid, rs in by_lot.items() if lid not in parcel_lots for r in rs
            if (pid := (r.get(c.pid) or "")) == lot or pid.startswith(f"{lot}-")]
    if not hits:
        return None
    vals = ", ".join(f"'{v}'" for v in dict.fromkeys(lid for lid, _ in hits))
    return (f"{len(hits)} of its rows whose {c.pid} begins {lot} have {c.lot_id} {vals}, which names no lot "
            f"in this year's parcels, so they are not joined here: the build never joins a row by its {c.pid}.")


def build_era(e: dict, data_dir: Path, store: Store, out_dir: Path, manifest: list[dict],
              reasons: dict[str, str], mailing: tuple[str, ...], areas: list,
              skip: frozenset[str] = frozenset()) -> None:
    cols = columns(e)
    prop, by_lot = _read_rows(store, manifest, e)
    parcels_row = _row_for(manifest, e["parcels"]["dataset"], e["parcels"]["file"])
    parcels = T._read_geojson_wgs84(store.path(parcels_row))
    era = T._Era(prop, int(e["fiscal_year"]), reasons, mailing, era=e["era"], cols=cols, row_address=True)
    feats = T.lot_features(era, parcels, by_lot, set(e["condo_building_classes"]), areas,
                           lot_id=e["parcels"]["lot_id"], skip=skip)
    parcel_lots = {f["properties"]["lot"] for f in feats}
    for note in era.notes.values():
        if note["reason"] != T.NO_ROW:
            continue
        hint = _unjoined_hint(era, note["id"].split(":", 1)[1], by_lot, parcel_lots)
        if hint:
            note["text"] += " " + hint
            note["searched"][0]["result"] += " " + hint
    T.write_era(out_dir, era, feats)


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    data_dir, store_dir, out_dir = Path(data_dir), Path(store_dir), Path(out_dir)
    eras = _eras(data_dir)
    if not eras:
        return
    manifest = T._read_jsonl(data_dir / T.MANIFEST)
    reasons = T._reasons(data_dir)
    mailing = T.mailing_prefixes(data_dir)
    areas = T._areas(data_dir)
    skip = T.not_lots(data_dir)
    store = Store(root=store_dir, data_dir=data_dir)  # a copy evicted from the cache comes back from the bucket
    for e in eras:
        build_era(e, data_dir, store, out_dir, manifest, reasons, mailing, areas, skip)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.build.city_eras", description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true", help="print each era's counts after building")
    ap.add_argument("--data", type=Path, default=paths.DATA_DIR)
    ap.add_argument("--store", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=paths.BUILD_DIR)
    args = ap.parse_args(argv)
    store = args.store or paths.source_store()
    build(args.data, store, args.out)
    if args.report:
        for e in _eras(args.data):
            r = T.report(args.data, args.out, e["era"])
            total = r["owners"] + r["condominiums"] + r["fog"]
            print(f"{e['era']} era: {r['dataset']}, fiscal year {r['fiscal_year']}")
            print(f"  parcels: {r['parcels']}")
            print(f"  owners: {r['owners']} (owner records: {r['owner_records']}; "
                  f"parcels listing more than one owner: {r['parcels_with_several_owners']})")
            print(f"  condominiums: {r['condominiums']} (with no unit rows: {r['condominiums_with_no_unit_rows']})")
            print(f"  units: {r['units']} (with no owner named: {r['units_with_no_owner_named']})")
            print(f"  fog: {r['fog']}")
            print(f"  owners + condominiums + fog = {total} "
                  f"({'equals' if total == r['parcels'] else 'DIFFERS FROM'} parcels)")
            for a in r["areas"]:
                print(f"  area {a['id']} ({a['label']}): {a['parcels']} parcels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
