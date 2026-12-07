"""Build each city era's lot details for the owner card: the lot's address, property class, land area as the
city gives it, last sale date with its deed book and page, and its area as drawn (docs/DATA.md "Lot details").

Reads data/city/details.json, one entry per city era naming the headers of that era's property copy (or of
another saved copy of the same dataset, `file`), and what today and city_eras wrote: the era's lots.geojson
(its lot ids and polygons) and sources.json (the dataset, fiscal year and saved copy its owners come from).
Rows join to a lot by the entry's `lot_id` header only. A lot's details come from its rows that are not
condominium units (the `unit` cell blank or a `no_value` text): its building rows, or a condominium's
building row; a lot that is not a condominium and has only unit rows (townhouses sold one by one) gives
every row's values. Only the headers the entry names are read: never a sale price, a value, a tax or an owner's
mailing address (spec DECIDED on living owners).

Writes eras/<era>/details.json:
  {"era", "source": {the property copy}, "parcels": {the parcels copy}, "lots": {"<lot id>": {
      "pids", "addresses", "classes", "land_area", "sales": [{"date", "book_page"}], "drawn_m2"}}}

CLI:
  .venv/bin/python -m landmap.build.details [--data DIR] [--store DIR] [--out DIR]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import shapely

from landmap import paths
from landmap.build import geo
from landmap.store import Store

CONFIG = "city/details.json"
MANIFEST = "manifest/city.jsonl"
HEADERS = ("lot_id", "pid", "unit", "address", "property_class", "land_area", "sale_date", "book_page",
           "fiscal_year")
KEYS = HEADERS + ("era", "file", "sale_date_format", "no_value")
COPY = ("dataset", "title", "url", "store_path", "fetched_at")


def entries(data_dir: Path) -> list[dict]:
    p = Path(data_dir) / CONFIG
    if not p.is_file():
        return []
    out = json.loads(p.read_text(encoding="utf-8"))["eras"]
    for e in out:
        missing = [k for k in KEYS if k not in e]
        if missing or not e.get("lot_id"):
            raise SystemExit(f"{CONFIG} era {e.get('era')} lacks {', '.join(missing or ['lot_id'])}")
    return out


def _unwrap(v: str | None) -> str | None:
    """A cell written as a spreadsheet text formula, ="7-18", read as 7-18 (the GIS repository's FY2015 copy)."""
    return v[2:-1] if v and len(v) >= 3 and v.startswith('="') and v.endswith('"') else v


def _rows(path: Path, e: dict) -> dict[str, list[dict]]:
    """The copy's rows grouped by lot id, each keeping only the headers the entry names, every cell read
    through `_unwrap`, blank and `no_value` cells as None, runs of spaces collapsed."""
    named = {k: e[k] for k in HEADERS if e[k]}
    no_value = set(e["no_value"])
    by_lot: dict[str, list[dict]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        lacking = [h for h in named.values() if h not in (rd.fieldnames or [])]
        if lacking:
            raise SystemExit(f"{path} has no header {', '.join(lacking)} ({CONFIG} era {e['era']})")
        for r in rd:
            row = {}
            for role, h in named.items():
                v = _unwrap(r.get(h))
                v = " ".join(v.split()) if v else None
                row[role] = None if not v or v in no_value else v
            by_lot.setdefault(row["lot_id"], []).append(row)
    return by_lot


def _date(v: str | None, fmt: str | None) -> str | None:
    """A sale date as YYYY-MM-DD when it reads in `fmt`; else as written."""
    if not v or not fmt:
        return v
    try:
        return dt.datetime.strptime(v, fmt).date().isoformat()
    except ValueError:
        return v


def _distinct(values) -> list:
    return list(dict.fromkeys(v for v in values if v))


def lot_record(rows: list[dict], e: dict, drawn_m2: float | None, condo: bool = False) -> dict:
    """One lot's details from its rows (all of its rows in the copy). A condominium's units are left out; a lot
    that is not a condominium and whose every row is a unit (each unit sold on its own, as townhouses) gives
    every row's values."""
    own = [r for r in rows if not r.get("unit")] or ([] if condo else rows)
    sales = _distinct((_date(r.get("sale_date"), e["sale_date_format"]), r.get("book_page")) for r in own
                      if r.get("sale_date") or r.get("book_page"))
    return {
        "pids": _distinct(r.get("pid") for r in own),
        "addresses": _distinct(r.get("address") for r in own),
        "classes": _distinct(r.get("property_class") for r in own),
        "land_area": _distinct(r.get("land_area") for r in own),
        "sales": [{"date": d, "book_page": bp} for d, bp in sales],
        "drawn_m2": drawn_m2,
    }


def _copy(row: dict, **extra) -> dict:
    return {**{k: row.get(k) for k in COPY}, **extra}


def _manifest_row(manifest: list[dict], dataset: str, store_path: str | None = None, file: str | None = None,
                  suffix: str | None = None) -> dict:
    hits = [r for r in manifest if r.get("dataset") == dataset
            and (store_path is None or r.get("store_path") == store_path)
            and (file is None or r.get("store_path", "").split("/")[-1] == file)
            and (suffix is None or r.get("store_path", "").lower().endswith(suffix))]
    if not hits:
        raise SystemExit(f"no manifest row for {dataset} {store_path or file or suffix}")
    return max(hits, key=lambda r: r.get("fetched_at", ""))


def build_era(e: dict, store: Store, out_dir: Path, manifest: list[dict]) -> bool:
    """Write eras/<era>/details.json; False (and nothing written) when the era is not built."""
    d = geo.era_dir(out_dir, e["era"])
    feats = geo.features(out_dir, e["era"])
    srcs = geo.load(d / "sources.json") or {}
    own = next((s for s in srcs.values() if s.get("kind") == "city" and not s.get("name_from")), None)
    if not feats or own is None:
        return False
    prop = (_manifest_row(manifest, own["dataset"], store_path=own["store_path"]) if e["file"] is None
            else _manifest_row(manifest, own["dataset"], file=e["file"]))
    fy = own["fiscal_year"]
    parcels = _manifest_row(manifest, f"city-parcels-fy{fy}", suffix=".geojson")
    by_lot = _rows(store.path(prop), e)
    lots = geo.by_lot(feats, geo.shapes_map(feats))
    out = {}
    for lot, (props, g) in lots.items():
        area = float(shapely.area(g)) if g is not None else None
        out[lot] = lot_record(by_lot.get(lot, []), e, round(area, 1) if area else None,
                              condo=props.get("shade") == "condo")
    years = _distinct(r.get("fiscal_year") for rs in by_lot.values() for r in rs)
    source = _copy(prop, fiscal_year=int(years[0]) if len(years) == 1 and years[0].isdigit() else fy,
                   headers={k: e[k] for k in HEADERS if e[k] and k != "lot_id"})
    _write(d / "details.json", {"era": e["era"], "source": source, "parcels": _copy(parcels), "lots": out})
    return True


def _write(p: Path, obj) -> None:
    """Built files are written compact (docs/DATA.md "Rules for every file")."""
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    es = entries(data_dir)
    if not es:
        return
    manifest = [json.loads(l) for l in (data_dir / MANIFEST).read_text(encoding="utf-8").splitlines() if l.strip()]
    store = Store(root=Path(store_dir), data_dir=data_dir)
    for e in es:
        build_era(e, store, out_dir, manifest)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.build.details", description=__doc__.split("\n")[0])
    ap.add_argument("--data", type=Path, default=paths.DATA_DIR)
    ap.add_argument("--store", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=paths.BUILD_DIR)
    args = ap.parse_args(argv)
    build(args.data, args.store or paths.source_store(), args.out)
    for e in entries(args.data):
        p = geo.era_dir(args.out, e["era"]) / "details.json"
        dd = geo.load(p)
        if dd is None:
            print(f"{e['era']}: not built")
            continue
        lots = dd["lots"].values()
        print(f"{e['era']}: {len(dd['lots'])} lots from {dd['source']['store_path']}; "
              f"with land area {sum(1 for x in lots if x['land_area'])}, "
              f"with a sale {sum(1 for x in lots if x['sales'])}, "
              f"with a class {sum(1 for x in lots if x['classes'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
