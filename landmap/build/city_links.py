"""Link the owner records of consecutive city eras by the deed the city cites (spec "Yearly city eras" item 4).

An owner record of one city era is linked to an owner record of the next city era (in build/eras.json order)
when one row of the two eras' saved property copies, the same row id (`PID`) in both, names the same owner
as spelled (runs of spaces read as one, letter case kept) and cites the same deed: its book and page cell is
the same once spaces are removed, and names a deed (it is not one of the `no_deed` texts of
data/city/eras.json, nor a no-value text of that copy). A renaming on one deed, the same name on a new deed
and a row whose book and page names no deed link nothing. Identical spelling alone never links.

An era whose own copy has no book and page column (the 2014 era's FY2015 portal copy) links only through the
`deeds` copy data/city/eras.json names for it (the City GIS repository's copy of the same FY2015 database,
bead arm.43): each of the era's owner rows, as its built source record names it, takes the row id (`PID`) and
book and page of that copy's row for the same map-lot (the source's `map_lot`, else its row id, which the
portal copy writes as the map-lot), and links as above by that `PID`, under the owner as the era shows it. A
map-lot whose rows in that copy give more than one row id or deed links nothing. The link's row then names
that copy's row too (`via`). An era with neither links to no other era.

Each era's copy and headers are the ones its build reads: today's newest property database (the defaults of
`landmap.build.today.Columns`) and, for the past city eras, the `property` of data/city/eras.json, whose
`book_page` names the book and page header (null when the copy has none).

Reads: build/eras.json, data/city/eras.json, data/manifest/city.jsonl, the saved property copies (and `deeds`
copies), and each city era's built owners.json and sources.json.
Writes: the city links into build/links.json (after the links the deeds module wrote there), and on each linked
row's source record in sources.json a `links` list, one `{"era", "source", "pid", "book_page"}` per linked row
of the era before or after, which the owner card shows, with `via` when one side's deed is read from a `deeds`
copy: `{"era", "store_path", "pid", "map_lot", "book_page"}`, that copy's row as it writes it; such a link in
links.json also names that copy once as its source's `deeds_copy` (`{"era", "dataset", "title", "url",
"store_path", "fetched_at"}`). `book_page` is as the newer era's copy writes it.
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
DEEDS = "deeds"  # key of a city era in data/city/eras.json: the copy its rows' book and page are read from
DEED_KEYS = ("file", "map_lot", "pid", "book_page", "no_value")
VIA = ("dataset", "title", "url", "store_path", "fetched_at")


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


def _copies(data_dir: Path, store: Store, out_dir: Path
            ) -> dict[str, tuple[dict, T.Columns, str | None, tuple[dict, dict] | None]]:
    """Each built city era's (property manifest row, columns, book and page header or None, and its `deeds`
    copy as (manifest row, entry) or None)."""
    manifest = T._read_jsonl(Path(data_dir) / T.MANIFEST)
    out: dict[str, tuple[dict, T.Columns, str | None, tuple[dict, dict] | None]] = {}
    built = {e["era"] for e in geo.era_list(out_dir) if e.get("kind") == "city"}
    if T.ERA in built:
        year = T._fiscal_year(manifest)
        cols = T.Columns()
        out[T.ERA] = (T._newest(manifest, f"city-property-fy{year}", ".csv"), cols, cols.book_page, None)
    for e in C._eras(data_dir):
        if e["era"] in built:
            p, cols = e["property"], C.columns(e)
            d = e.get(DEEDS)
            if d is not None:
                missing = [k for k in DEED_KEYS if not d.get(k) and k != "no_value"]
                if missing:
                    raise SystemExit(f"{C.ERAS} era {e['era']} {DEEDS} lacks {', '.join(missing)}")
                d = (C._row_for(manifest, d.get("dataset") or p["dataset"], d["file"]), d)
            out[e["era"]] = (C._row_for(manifest, p["dataset"], p["file"]), cols, cols.book_page, d)
    return out


def deed_rows(path: Path, cols: T.Columns, book_page: str, no_deed: frozenset[str],
              mailing: tuple[str, ...]) -> dict[tuple[str, str, str], dict]:
    """{(row id, owner as compared, deed): {"lot", "name", "book_page"}} (lot id, owner and book and page as
    written) for each row of the copy that names an owner (not a no-value text or a mailing contact) and cites
    a deed."""
    out: dict[tuple[str, str, str], dict] = {}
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
                out.setdefault((pid, who, deed),
                               {"lot": r[cols.lot_id], "name": name, "book_page": C._unwrap(bp).strip()})
    return out


def deeds_by_map_lot(path: Path, entry: dict, no_deed: frozenset[str]) -> dict[str, tuple[str, str, str]]:
    """{map-lot: (row id, deed, book and page as written)} from a `deeds` copy, for each map-lot whose rows give
    one row id and one deed; a map-lot whose rows give more than one, or name no deed, is left out."""
    no_deed = no_deed | {"".join(v.split()) for v in entry.get("no_value") or []}
    seen: dict[str, set[tuple[str | None, str | None, str]]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        heads = [entry[k] for k in ("map_lot", "pid", "book_page")]
        lacking = [h for h in heads if h not in (rd.fieldnames or [])]
        if lacking:
            raise SystemExit(f"{path} has no header {', '.join(lacking)}")
        for r in rd:
            ml = (C._unwrap(r.get(entry["map_lot"])) or "").strip()
            pid = (C._unwrap(r.get(entry["pid"])) or "").strip() or None
            bp = r.get(entry["book_page"])
            if ml:
                seen.setdefault(ml, set()).add((pid, deed_of(bp, no_deed), (C._unwrap(bp) or "").strip()))
    out = {}
    for ml, hits in seen.items():
        ids = {(pid, deed) for pid, deed, _ in hits}
        if len(ids) == 1:
            (pid, deed), = ids
            if pid and deed:
                out[ml] = (pid, deed, sorted(bp for _, _, bp in hits)[0])
    return out


def source_rows(era: str, sources: dict, by_ml: dict[str, tuple[str, str, str]], deed_copy: dict
                ) -> dict[tuple[str, str, str], dict]:
    """The rows of an era read through its `deeds` copy (`deed_copy`, its manifest row): {(that copy's row id,
    owner as compared, deed): {"lot", "name", "book_page", "source", "via"}}, one per source record naming an
    owner whose map-lot (its `map_lot`, else its row id) has one row id and deed in that copy. `via` names that
    copy's row: {"era", "store_path", "pid", "map_lot", "book_page"}."""
    out: dict[tuple[str, str, str], dict] = {}
    for sid in sorted(sources):
        s = sources[sid]
        who = same_owner(s.get("name"))
        ml = s.get("map_lot") or s.get("pid")
        hit = by_ml.get(ml) if who and ml and not s.get("units") else None
        if hit is None:
            continue
        pid, deed, bp = hit
        via = {"era": era, "store_path": deed_copy.get("store_path"), "pid": pid, "map_lot": ml, "book_page": bp}
        out.setdefault((pid, who, deed), {"lot": sid.split(":")[1], "name": s["name"], "book_page": bp,
                                          "source": sid, "via": via})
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


def link(pair: tuple[str, str], rows: tuple[dict, dict], owners: tuple[dict, dict], sources: tuple[dict, dict],
         deed_copies: dict[str, dict] | None = None) -> list[dict]:
    """The links between two consecutive eras' owner records: one per pair of records, each with every row
    that links them. `deed_copies` gives each era read through a `deeds` copy that copy's manifest row, named
    once per link as its `deeds_copy`."""
    (a, b), (ra, rb), (oa, ob), (sa, sb) = pair, rows, owners, sources
    by_pair: dict[tuple[str, str], list[dict]] = {}
    la, lb = _by_lot(sa), _by_lot(sb)
    for key in sorted(set(ra) & set(rb)):
        va, vb = ra[key], rb[key]
        ida, idb = f"{a}:{va['name']}", f"{b}:{vb['name']}"
        if ida not in oa or idb not in ob:
            continue
        sida = va.get("source") or _source_of(la, va["lot"], key[0], va["name"])
        sidb = vb.get("source") or _source_of(lb, vb["lot"], key[0], vb["name"])
        if sida is None or sidb is None:
            continue
        row = {"pid": key[0], "book_page": vb["book_page"], "sources": [sida, sidb]}
        via = va.get("via") or vb.get("via")
        if via:
            row["via"] = via
        by_pair.setdefault((ida, idb), []).append(row)
    out = []
    for (ida, idb), rws in sorted(by_pair.items()):
        via = next((r["via"] for r in rws if r.get("via")), None)
        source = {"kind": "city", "eras": [a, b], "rows": rws}
        also = ""
        if via:
            copy = (deed_copies or {}).get(via["era"]) or {}
            source["deeds_copy"] = {"era": via["era"], **{k: copy.get(k) for k in VIA}}
            also = (f" The {via['era']} list's deed is the one {copy.get('title') or via['store_path']} gives for "
                    f"the same map-lot.")
        out.append({"id": f"city:{a}:{b}:{len(out)}", "owners": [ida, idb], "source": source,
                    "note": f"The city's lists for {a} and {b} name {oa[ida]['name']} on the same row (PID) by the "
                            f"same deed ({len(rws)} row{'s' if len(rws) > 1 else ''}).{also}"})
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
    owners = {e: geo.load(geo.era_dir(out_dir, e) / "owners.json") or {} for e in order}
    sources = {e: geo.load(geo.era_dir(out_dir, e) / "sources.json") or {} for e in order}
    rows: dict[str, dict] = {}
    deed_copies: dict[str, dict] = {}
    for era in order:
        prop, cols, bp, deeds = copies.get(era, (None, None, None, None))
        if prop and bp:
            rows[era] = deed_rows(store.path(prop), cols, bp, no_deed, mailing)
        elif deeds:
            by_ml = deeds_by_map_lot(store.path(deeds[0]), deeds[1], no_deed)
            rows[era] = source_rows(era, sources[era], by_ml, deeds[0])
            deed_copies[era] = deeds[0]
        else:
            rows[era] = {}
    found = []
    for a, b in zip(order, order[1:]):
        found += link((a, b), (rows[a], rows[b]), (owners[a], owners[b]), (sources[a], sources[b]), deed_copies)
    touched: set[str] = set()
    for lk in found:
        a, b = lk["source"]["eras"]
        for r in lk["source"]["rows"]:
            sida, sidb = r["sources"]
            via = {"via": r["via"]} if r.get("via") else {}
            sources[a][sida].setdefault("links", []).append(
                {"era": b, "source": sidb, "pid": r["pid"], "book_page": r["book_page"], **via})
            sources[b][sidb].setdefault("links", []).append(
                {"era": a, "source": sida, "pid": r["pid"], "book_page": r["book_page"], **via})
            touched |= {a, b}
    for e in touched:
        T._write_json(geo.era_dir(out_dir, e) / "sources.json", sources[e])
    p = out_dir / "links.json"
    have = geo.load(p) or {"links": []}
    have["links"] = [x for x in have.get("links", []) if not str(x.get("id", "")).startswith("city:")] + found
    T._write_json(p, have)
