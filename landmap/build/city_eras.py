"""Build the past city eras (2014 and 2020) from data/city/eras.json, the way landmap.build.today builds today:
every lot in that year's parcels with its owner from that year's property database, the condominium shade with
every unit owner, or fog with a note.

Reads (docs/DATA.md "Past city eras"): for each era in data/city/eras.json, the parcels and property database
copies it names (their manifest rows in data/manifest/city.jsonl), and, when `address_file` is set, the
addresses of that other copy joined by `address_join`, and, when `owner_text` is set, that copy and its `names`
copies; data/city/mailing-contacts.json, data/city/not-lots.json,
data/gaps/reasons.json and data/areas/areas.geojson. Rows join to parcels by the era's `lot_id` header only:
never by an account number or an address. A parcel polygon whose id is in not-lots.json (2014's street
polygon) is left out, as in the today era.

Keeps only the columns the era's `property` keys name, with `no_value` texts read as empty: no owner address,
value, tax, sale price, sale date or book and page (spec DECIDED on living owners). Each source record keeps its
row's address too, so a 2014 unit's address stays with its owner. A lot with no row whose id begins the
row id (`pid`) of rows that join no parcel (such as the 2014 rows with GIS ID 0) says so in its note, so the gap
log points the next researcher at them; those rows are still never joined.

An era with `owner_text` (2014) also reads, for a lot the property copy has no row for, the rows of another
copy whose owner field runs the owner's name and mailing address together (docs/DATA.md "Owners read from
owner text"): a row's owner is the longest owner name that a `names` copy spells for the row's own map-lot,
on a row whose last sale is before the era's `as_of`, and that the text begins with, ending at a space, a
comma or the text's end. The name is kept as that copy spells it and its row becomes the source's
`name_from`. That row's co-owner is the row's co-owner too when the text goes on with exactly it right after
the name and it is not a mailing contact (lead's rule, bead cambridge-land-ownership-history-phku); the rest
of the text, the mailing address, is never kept. A lot none of whose rows reads stays fog
with the reason `no_owner_read`; so does a unit row that does not read, in the unit list.

Writes (docs/DATA.md "Built files"): eras/<era>/lots.geojson, owners.json, sources.json and notes.json for
each era.

CLI:
  .venv/bin/python -m landmap.build.city_eras [--report] [--data DIR] [--store DIR] [--out DIR]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

from landmap import paths
from landmap.build import today as T
from landmap.store import Store

ERAS = "city/eras.json"
ROLES = ("lot_id", "pid", "building", "unit", "address", "property_class", "owner", "co_owner")
TEXT_ROLES = ("file", "lot_id", "map_lot", "pid", "unit", "address", "property_class", "fiscal_year", "owners",
              "condo_building_classes", "names")
NAME_ROLES = ("dataset", "file", "map_lot", "owner", "co_owner", "pid", "fiscal_year", "sale_date", "sale_date_format",
              "no_value")
NO_READ = "no_owner_read"  # code in REASONS
READ = "\x00read"  # the key a text row's read owner is kept under: never a header, never written out
CO_READ = "\x00co_read"  # the key of a text row's read co-owner
NAME_FROM = "\x00name_from"  # the key of the name row a text row was read by


def _unwrap(v: str | None) -> str | None:
    """A cell the copy writes as a spreadsheet text formula, ="7-18", read as 7-18; any other cell as written."""
    return v[2:-1] if v and len(v) >= 3 and v.startswith('="') and v.endswith('"') else v


def _collapse(v: str) -> str:
    return " ".join(v.split())


def read_owner(text: str | None, names: dict[str, dict]) -> dict | None:
    """The name record (from `names`, keyed by the name with runs of spaces collapsed) of the longest name that
    the owner text begins with, ending at a space, a comma or the text's end; None when none does."""
    if not text or not text.strip():
        return None
    t = _collapse(text)
    best = None
    for n in names:
        if (t == n or t.startswith(n + " ") or t.startswith(n + ",")) and (best is None or len(n) > len(best)):
            best = n
    return names[best] if best is not None else None


def read_co_owner(text: str | None, rec: dict | None, mailing: tuple[str, ...]) -> str | None:
    """The name row's co-owner (`rec["co_owner"]`, as that row spells it) when the owner text, which begins with
    the row's name, goes on with exactly that co-owner right after the name, ending at a space, a comma or the
    text's end (runs of spaces read as one); None when the row has none, it is a mailing contact (a C/O or ATTN
    line, data/city/mailing-contacts.json), or the text does not go on with it."""
    co = (rec or {}).get("co_owner")
    if not text or not co or not co.strip() or T.mailing_contact(co, mailing):
        return None
    t, c, n = _collapse(text), _collapse(co), _collapse(rec["name"])
    if not t.startswith(n):
        return None
    rest = t[len(n):]
    if rest == " " + c or rest.startswith(" " + c + " ") or rest.startswith(" " + c + ","):
        return co
    return None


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
                     unit_classes=frozenset(units["classes"]) if units else None, unit_from=unit_from,
                     book_page=p.get("book_page"))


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


def text_config(e: dict) -> dict | None:
    """The era's `owner_text` from data/city/eras.json, or None; the build stops when it lacks a key."""
    t = e.get("owner_text")
    if t is None:
        return None
    missing = [k for k in TEXT_ROLES if k not in t]
    missing += [f"names.{k}" for n in t.get("names") or [] for k in NAME_ROLES if k not in n]
    if missing or not t.get("names"):
        raise SystemExit(f"data/city/eras.json era {e['era']} owner_text lacks {', '.join(missing or ['names'])}")
    return t


def _text_rows(store: Store, manifest: list[dict], e: dict, lots: set[str]) -> tuple[dict, dict[str, list[dict]]]:
    """(the owner-text copy's manifest row, its rows whose lot id is in `lots`, grouped by lot id). Each row
    keeps only the headers `owner_text` names, every cell read through `_unwrap`, the address with runs of
    spaces collapsed as the 2020 era's address file is read."""
    t = e["owner_text"]
    trow = _row_for(manifest, e["property"]["dataset"], t["file"])
    keep = [h for h in dict.fromkeys(t[k] for k in TEXT_ROLES[1:-2]) if h]
    by_lot: dict[str, list[dict]] = {}
    with open(store.path(trow), encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        lacking = [h for h in keep if h not in (rd.fieldnames or [])]
        if lacking:
            raise SystemExit(f"{trow['store_path']} has no header {', '.join(lacking)}")
        for r in rd:
            lot = _unwrap(r[t["lot_id"]])
            if lot in lots:
                row = {h: _unwrap(r[h]) for h in keep}
                if t["address"] and row[t["address"]]:
                    row[t["address"]] = _collapse(row[t["address"]]) or None
                by_lot.setdefault(lot, []).append(row)
    return trow, by_lot


def _names(store: Store, manifest: list[dict], e: dict, map_lots: set[str]) -> dict[str, dict[str, dict]]:
    """For each map-lot in `map_lots`, the owner names the `names` copies spell for it (runs of spaces collapsed)
    with the record of the row that spells it. A row counts when its `map_lot` cell is that map-lot, its owner
    cell is not empty or a `no_value` text, and, in a copy with a `sale_date` header, its sale date is before the
    era's `as_of` (a row whose date does not read counts not). A name several rows spell keeps the first copy's
    row in `names` order, then the row of the lowest fiscal year."""
    as_of = dt.date.fromisoformat(e["as_of"])
    out: dict[str, dict[str, dict]] = {}
    rank: dict[tuple[str, str], tuple[int, int]] = {}
    for order, n in enumerate(e["owner_text"]["names"]):
        mrow = _row_for(manifest, n["dataset"], n["file"])
        no_value = set(n["no_value"])
        with open(store.path(mrow), encoding="utf-8-sig", newline="") as f:
            rd = csv.reader(f)
            head = next(rd)
            ix = {h: i for i, h in enumerate(head)}
            named = [n[k] for k in ("map_lot", "owner", "co_owner", "pid", "fiscal_year", "sale_date") if n[k]]
            lacking = [h for h in named if h not in ix]
            if lacking:
                raise SystemExit(f"{mrow['store_path']} has no header {', '.join(lacking)}")

            def cell(r: list[str], h: str | None) -> str | None:
                return r[ix[h]] if h and ix[h] < len(r) else None

            for r in rd:
                ml = cell(r, n["map_lot"])
                if ml not in map_lots:
                    continue
                name = cell(r, n["owner"])
                if not name or not name.strip() or name in no_value:
                    continue
                if n["sale_date"]:
                    try:
                        if dt.datetime.strptime(cell(r, n["sale_date"]) or "", n["sale_date_format"]).date() >= as_of:
                            continue
                    except ValueError:
                        continue
                fy = cell(r, n["fiscal_year"]) or ""
                fy = int(fy) if fy.isdigit() else int(e["fiscal_year"])
                key, r_rank = _collapse(name), (order, fy)
                if (ml, key) in rank and rank[(ml, key)] <= r_rank:
                    continue
                rank[(ml, key)] = r_rank
                pid = cell(r, n["pid"])
                co = cell(r, n["co_owner"])
                out.setdefault(ml, {})[key] = {
                    "dataset": mrow["dataset"], "title": mrow["title"], "url": mrow["url"],
                    "store_path": mrow["store_path"], "fetched_at": mrow["fetched_at"], "fiscal_year": fy,
                    "pid": pid if pid not in no_value else None, "map_lot": ml, "name": name,
                    "co_owner": co if co not in no_value else None}  # as the row spells it; read_co_owner decides
    return out


def _searched(prop: dict, result: str) -> dict:
    return {"dataset": prop["dataset"], "sheet": None, "query": None, "title": prop["title"], "url": prop["url"],
            "store_path": prop["store_path"], "result": result}


class _TextEra(T._Era):
    """The era's reading of its owner-text copy: it writes into the era's own owners, sources and notes."""

    def __init__(self, base: T._Era, prop: dict, cols: T.Columns, condo_classes: set[str], name_props: list[dict]):
        super().__init__(prop, base.year, base.reasons, base.mailing, era=base.era, cols=cols, row_address=True)
        self.owners, self.sources, self.notes, self._co = base.owners, base.sources, base.notes, base._co
        self.base_prop = base.prop
        self.condo_classes = condo_classes
        self.name_props = [p for p in name_props if p["store_path"] != base.prop["store_path"]]

    def _source(self, sid: str, row: dict | None, unit: str | None, name: str | None, co: str | None,
                address: str | None = None) -> dict:
        src = super()._source(sid, row, unit, name, co, address)
        src["name_from"] = row.get(NAME_FROM) if row is not None and name is not None else None
        return src

    def _unread(self, nid: str, text: str, also_no_row: bool) -> None:
        searched = [_searched(self.base_prop, self.reasons[T.NO_ROW])] if also_no_row else []
        searched += [_searched(p, self.reasons[NO_READ]) for p in [self.prop] + self.name_props]
        self.notes[nid] = {"id": nid, "era": self.era, "text": text, "reason": NO_READ, "searched": searched}

    def text_lot(self, lot: str, rows: list[dict]) -> dict:
        """A lot the era's property copy has no row for, from its owner-text rows: as any lot when one of its
        rows (other than a condominium building's) reads, else fog with the reason no_owner_read."""
        label = f"the city's {self.prop['title']}"
        cls = self.cols.property_class
        if not any(r.get(READ) for r in rows if r[cls] not in self.condo_classes):
            props = self.lot(lot, [], self.condo_classes)
            k = len(rows)
            self._unread(props["note"], f"No owner found: the city's {self.base_prop['title']} has no row for map-lot "
                         f"ID {lot}, and {label} has {k} row{'s' if k > 1 else ''} for it whose owner text, which "
                         f"runs the owner's name and mailing address together, begins with no owner name a city "
                         f"record spells for that map-lot.", also_no_row=True)
            return props
        props = self.lot(lot, rows, self.condo_classes)
        if props["shade"] == "condo":
            for u in self.sources[props["source"]]["units"]:
                if u["name"] is None:
                    self._unread(u["note"], f"No owner read: {label} has a row for unit {u['unit']} of map-lot ID "
                                 f"{lot}, and its owner text, which runs the owner's name and mailing address "
                                 f"together, begins with no owner name a city record spells for that unit.",
                                 also_no_row=False)
        return props


class _CityEra(T._Era):
    """A past city era: a lot its property copy has no row for is read from the owner-text copy, if any."""
    text: _TextEra | None = None
    text_rows: dict[str, list[dict]] = {}

    def lot(self, lot: str, rows: list[dict], condo_classes: set[str]) -> dict:
        if self.text is not None and not rows and self.text_rows.get(lot):
            return self.text.text_lot(lot, self.text_rows[lot])
        return super().lot(lot, rows, condo_classes)


def _attach_text(era: _CityEra, e: dict, store: Store, manifest: list[dict], lots: set[str]) -> None:
    """Read the era's owner-text rows for `lots` (the lots with no property row) and hand them to `era`."""
    t = text_config(e)
    if t is None:
        return
    if not (era.reasons.get(NO_READ) or "").strip():
        raise SystemExit(f"data/gaps/reasons.json gives no sentence for {NO_READ}")
    trow, rows = _text_rows(store, manifest, e, lots)
    names = _names(store, manifest, e, {r[t["map_lot"]] for rs in rows.values() for r in rs})
    condo = set(t["condo_building_classes"])
    for rs in rows.values():
        for r in rs:
            text = r.pop(t["owners"])  # the owner text is never kept: only the name read from it
            rec = None if r[t["property_class"]] in condo else read_owner(text, names.get(r[t["map_lot"]], {}))
            co = read_co_owner(text, rec, era.mailing)
            r[READ] = rec["name"] if rec else None
            r[CO_READ] = co
            # name_from keeps the row's co-owner only as shown: a C/O line or one the text does not confirm is
            # in no built file
            r[NAME_FROM] = {**rec, "co_owner": co} if rec else None
    cols = T.Columns(lot_id=t["lot_id"], pid=t["pid"], unit=t["unit"], address=t["address"],
                     property_class=t["property_class"], owner=READ, co_owner=CO_READ, map_lot=t["map_lot"],
                     fiscal_year=t["fiscal_year"], repeat=t["pid"])
    name_props = [_row_for(manifest, n["dataset"], n["file"]) for n in t["names"]]
    era.text = _TextEra(era, trow, cols, condo, name_props)
    era.text_rows = rows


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
    era = _CityEra(prop, int(e["fiscal_year"]), reasons, mailing, era=e["era"], cols=cols, row_address=True)
    lid = e["parcels"]["lot_id"]
    no_row = {str(f["properties"].get(lid) or "") for f in parcels.get("features", [])} - set(by_lot) - skip
    _attach_text(era, e, store, manifest, no_row)
    feats = T.lot_features(era, parcels, by_lot, set(e["condo_building_classes"]), areas,
                           lot_id=lid, skip=skip)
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
