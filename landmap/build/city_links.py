"""Link the owner records of consecutive city eras by the deed the city cites (spec "Yearly city eras" item 4).

An owner record of one city era is linked to an owner record of the next city era (in build/eras.json order)
when one row of the two eras' saved property copies, the same row id (`PID`) in both, names the same owner
as spelled (runs of spaces read as one, letter case kept) and cites the same deed: its book and page cell is
the same once spaces are removed, and names a deed (it is not one of the `no_deed` texts of
data/city/eras.json, nor a no-value text of that copy). A renaming on one deed, the same name on a new deed
and a row whose book and page names no deed link nothing. An era whose copy has no book and page column
(the 2014 era's FY2015 copy) links to no other era. Identical spelling alone never links.

Each era's copy and headers are the ones its build reads: today's newest property database (the defaults of
`landmap.build.today.Columns`) and, for the past city eras, the `property` of data/city/eras.json, whose
`book_page` names the book and page header (null when the copy has none).

Reads: build/eras.json, data/city/eras.json, data/manifest/city.jsonl, the saved property copies, and each city
era's built owners.json and sources.json.
Writes: the city links into build/links.json (after the links the deeds module wrote there), and on each linked
row's source record in sources.json a `links` list, one `{"era", "source", "pid", "book_page"}` per linked row
of the era before or after, which the owner card shows. `book_page` is as the newer era's copy writes it.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from landmap.build import city_eras as C
from landmap.build import geo
from landmap.build import today as T
from landmap.store import Store

NO_DEED = "no_deed"  # key in data/city/eras.json: book and page texts that name no deed


def no_deed_texts(data_dir: Path) -> frozenset[str]:
    """The book and page texts that name no deed, from data/city/eras.json (compared once spaces are removed)."""
    p = Path(data_dir) / C.ERAS
    raw = json.loads(p.read_text(encoding="utf-8")).get(NO_DEED) if p.is_file() else None
    if raw is None:
        raise SystemExit(f"{p} gives no {NO_DEED} list")
    return frozenset("".join(v.split()) for v in raw)


def deed_of(v: str | None, no_deed: frozenset[str]) -> str | None:
    """The deed a book and page cell cites, with spaces removed, or None when it names none."""
    if v is None:
        return None
    k = "".join(C._unwrap(v).split())
    return None if k in no_deed else k


def same_owner(v: str | None) -> str | None:
    """An owner name compared as spelled: runs of spaces read as one, letter case kept."""
    return " ".join(v.split()) if v and v.strip() else None


def _copies(data_dir: Path, store: Store, out_dir: Path) -> dict[str, tuple[dict, T.Columns, str | None]]:
    """Each built city era's (property manifest row, columns, book and page header or None)."""
    manifest = T._read_jsonl(Path(data_dir) / T.MANIFEST)
    out: dict[str, tuple[dict, T.Columns, str | None]] = {}
    built = {e["era"] for e in geo.era_list(out_dir) if e.get("kind") == "city"}
    if T.ERA in built:
        year = T._fiscal_year(manifest)
        cols = T.Columns()
        out[T.ERA] = (T._newest(manifest, f"city-property-fy{year}", ".csv"), cols, cols.book_page)
    for e in C._eras(data_dir):
        if e["era"] in built:
            p, cols = e["property"], C.columns(e)
            out[e["era"]] = (C._row_for(manifest, p["dataset"], p["file"]), cols, cols.book_page)
    return out


def deed_rows(path: Path, cols: T.Columns, book_page: str, no_deed: frozenset[str],
              mailing: tuple[str, ...]) -> dict[tuple[str, str, str], tuple[str, str, str]]:
    """{(row id, owner as compared, deed): (lot id, owner as written, book and page as written)} for each row
    of the copy that names an owner (not a no-value text or a mailing contact) and cites a deed."""
    out: dict[tuple[str, str, str], tuple[str, str, str]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        lacking = [h for h in (cols.lot_id, cols.pid, cols.owner, book_page) if h not in (rd.fieldnames or [])]
        if lacking:
            raise SystemExit(f"{path} has no header {', '.join(lacking)}")
        for r in rd:
            name = r.get(cols.owner)
            if name in cols.no_value or T.mailing_contact(name, mailing):
                continue
            who = same_owner(name)
            bp = r.get(book_page)
            deed = None if bp in cols.no_value else deed_of(bp, no_deed)
            pid = r.get(cols.pid)
            if who and deed and pid and pid not in cols.no_value:
                out.setdefault((pid, who, deed), (r[cols.lot_id], name, C._unwrap(bp).strip()))
    return out


def _by_lot(sources: dict) -> dict[str, list[dict]]:
    """Source records grouped by the lot id their id names (`<era>:<lot id>` or `<era>:<lot id>:<more>`)."""
    out: dict[str, list[dict]] = {}
    for s in sources.values():
        out.setdefault(s["id"].split(":")[1], []).append(s)
    return out


def _source_of(by_lot: dict[str, list[dict]], lot: str, pid: str, name: str) -> str | None:
    """The source id of the row: the source of this lot naming this owner with this row id, else the lot's
    first source naming this owner (rows of one owner on one lot share one source record)."""
    hits = [s for s in by_lot.get(lot, []) if s.get("name") == name]
    exact = [s for s in hits if s.get("pid") == pid]
    return (exact or hits or [{"id": None}])[0]["id"]


def link(pair: tuple[str, str], rows: tuple[dict, dict], owners: tuple[dict, dict], sources: tuple[dict, dict]
         ) -> list[dict]:
    """The links between two consecutive eras' owner records: one per pair of records, each with every row
    that links them."""
    (a, b), (ra, rb), (oa, ob), (sa, sb) = pair, rows, owners, sources
    by_pair: dict[tuple[str, str], list[dict]] = {}
    la, lb = _by_lot(sa), _by_lot(sb)
    for key in sorted(set(ra) & set(rb)):
        (lot_a, name_a, _), (lot_b, name_b, bp_b) = ra[key], rb[key]
        ida, idb = f"{a}:{name_a}", f"{b}:{name_b}"
        if ida not in oa or idb not in ob:
            continue
        sida = _source_of(la, lot_a, key[0], name_a)
        sidb = _source_of(lb, lot_b, key[0], name_b)
        if sida is None or sidb is None:
            continue
        by_pair.setdefault((ida, idb), []).append({"pid": key[0], "book_page": bp_b, "sources": [sida, sidb]})
    out = []
    for (ida, idb), rws in sorted(by_pair.items()):
        out.append({"id": f"city:{a}:{b}:{len(out)}", "owners": [ida, idb],
                    "source": {"kind": "city", "eras": [a, b], "rows": rws},
                    "note": f"The city's lists for {a} and {b} name {oa[ida]['name']} on the same row (PID) by the "
                            f"same deed ({len(rws)} row{'s' if len(rws) > 1 else ''})."})
    return out


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    order = [e["era"] for e in geo.era_list(out_dir) if e.get("kind") == "city"]
    if not order:
        return
    store = Store(root=Path(store_dir), data_dir=data_dir)
    copies = _copies(data_dir, store, out_dir)
    no_deed = no_deed_texts(data_dir)
    mailing = T.mailing_prefixes(data_dir)
    rows: dict[str, dict] = {}
    for era in order:
        prop, cols, bp = copies.get(era, (None, None, None))
        rows[era] = deed_rows(store.path(prop), cols, bp, no_deed, mailing) if prop and bp else {}
    owners = {e: geo.load(geo.era_dir(out_dir, e) / "owners.json") or {} for e in order}
    sources = {e: geo.load(geo.era_dir(out_dir, e) / "sources.json") or {} for e in order}
    found = []
    for a, b in zip(order, order[1:]):
        found += link((a, b), (rows[a], rows[b]), (owners[a], owners[b]), (sources[a], sources[b]))
    touched: set[str] = set()
    for lk in found:
        a, b = lk["source"]["eras"]
        for r in lk["source"]["rows"]:
            sida, sidb = r["sources"]
            sources[a][sida].setdefault("links", []).append(
                {"era": b, "source": sidb, "pid": r["pid"], "book_page": r["book_page"]})
            sources[b][sidb].setdefault("links", []).append(
                {"era": a, "source": sida, "pid": r["pid"], "book_page": r["book_page"]})
            touched |= {a, b}
    for e in touched:
        T._write_json(geo.era_dir(out_dir, e) / "sources.json", sources[e])
    p = out_dir / "links.json"
    have = geo.load(p) or {"links": []}
    have["links"] = [x for x in have.get("links", []) if not str(x.get("id", "")).startswith("city:")] + found
    T._write_json(p, have)
