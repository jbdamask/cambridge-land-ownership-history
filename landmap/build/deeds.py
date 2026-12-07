"""Build the deed eras (1940 to 2000 in slice 1) lot by lot from each of today's lots' chain of title, with
chains.json, links.json and the web copies of the deed pages.

Reads (docs/DATA.md): data/deeds/eras.json, data/deeds/<deed id>.json, data/chains/<today's lot id>.json,
data/checks/deeds/ and data/checks/chains/, data/links/, data/manifest/*.jsonl (every registry copy), the
newest property database's `BookPage` (data/manifest/city.jsonl), data/city/eras.json (the 2014 era's date),
the traced 1930 atlas lots and recorded plan lots (data/transcription/1930/, data/transcription/plans/) with
their checks, and from build/: eras/today/lots.geojson (today's lots, their polygons and areas),
eras/2014/lots.geojson (the 2014 era's parcels, for a line borrowed from 2014) and areas.geojson.

A deed era, lot by lot (docs/DATA.md "A deed era, lot by lot"; spec "Owners after 1930" steps 6 to 9):
1. No chain file, or today's lot lies outside every transcribed area: ground, "not yet transcribed", naming
   the registry and the lot's last deed book and page from the city data, never fog.
2. The deed in force is the newest link recorded on or before the era's as_of. None: fog with a note listing
   every deed opened and every search page when the chain ends with no online link (reason chain_stops),
   else "not yet transcribed" naming the oldest link. A link not yet read has no recording date, so the
   ground waits on it.
3. The deed in force does not count (its reading has not passed every field), or it is reached through a link
   found by name search, grantor index or certificate trail (it or any newer link) and the chain's last
   verdict does not pass `links`: "not yet transcribed" naming it.
4. Otherwise its first grantee is the owner, drawn on the first line that applies once the chain's checks
   pass it: the 2014 parcel (`line_2014`), the traced 1930 lot (`line_1930`), or the traced plan lot the deed
   cites (`plan_lots`). A deed in force that is a master deed shows the condominium shade instead (step 8).
5. No line applies: "not yet transcribed" naming the deed in force.

One counted deed in force for an owner shown in several deed eras links that owner's records in those eras:
links.json holds those links (`deed:<deed id>`) and every committed link in data/links/. Owner records
belong to one era (`<era>:<first grantee as spelled>`); the spelling alone never links them.

Writes: eras/<deed era>/lots.geojson, owners.json, sources.json and notes.json; chains.json; links.json;
deeds/<deed id>/p<nn>.jpg for each page of a counted deed; sheets/<plan sheet id>.jpg for each plan a line
is drawn from; and the deed eras in areas.geojson `done_in`.

CLI:
  .venv/bin/python -m landmap.build.deeds [--report] [--data DIR] [--store DIR] [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import shapely
from shapely.geometry import mapping, shape

from landmap import paths
from landmap.build import sources as S
from landmap.build import today as T
from landmap.store import Store

DEED_ERAS = "deeds/eras.json"
CITY_ERAS = "city/eras.json"
LINE_2014 = "2014"  # the city era whose parcel a chain's `line_2014` names (docs/DATA.md "Chains of title")
LINE_1930 = "1930"  # the atlas era whose traced lot a chain's `line_1930` names
PLANS = "plans"  # the era id of recorded plans' placements, lots and checks
BEFORE = "1930-01-01"  # a walk stops at the first deed recorded before this date (spec step 3)
CHECKED_FIELDS = ("grantors", "grantees", "recorded", "book_page", "cites", "premises", "plans")
SHOWN_CROPS = ("grantors", "grantees", "recorded", "book_page", "cites")  # the crops of what is shown
FOUND_BY = ("city_book_page", "cited", "name_search", "grantor_index", "certificate")
# links whose deed is the book and page (or certificate) a record names: no search could land on a namesake.
# A link found any other way waits on the chain's `links` verdict before an owner it reaches is shown.
NAMED_LINKS = ("city_book_page", "cited")
END_REASONS = ("before_1930", "no_online_link")
DATASET = {"rec": "registry-recorded", "reg": "registry-registered", "cert": "registry-registered"}
BOOK_PAGE = re.compile(r"^\d+/\d+$")
NO_BOOK_PAGE = {"", "NULL", "/"}

STOPS_TEXT = ("No owner found: the chain of title of today's lot {lot} reaches back only to the deed recorded "
              "{recorded} ({where}), and no online record names the deed before it.")


# ---- reading ---------------------------------------------------------------
def _json(p: Path, default=None):
    return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).is_file() else default


def deed_eras(data_dir: Path) -> list[dict]:
    return (_json(Path(data_dir) / DEED_ERAS) or {}).get("eras", [])


def load_deeds(data_dir: Path) -> dict[str, dict]:
    """Every deed file, by deed id (data/deeds/<deed id>.json; eras.json is not a deed)."""
    out = {}
    for p in sorted((Path(data_dir) / "deeds").glob("*.json")):
        d = _json(p)
        if isinstance(d, dict) and d.get("deed"):
            out[d["deed"]] = d
    return out


def load_chains(data_dir: Path) -> dict[str, dict]:
    return {c["lot"]: c for p in sorted((Path(data_dir) / "chains").glob("*.json")) if (c := _json(p))}


def _verdicts(data_dir: Path, kind: str) -> dict[str, list[dict]]:
    """Verdicts per deed id or today's lot id, from data/checks/<kind>/<id>.json."""
    out = {}
    for p in sorted((Path(data_dir) / "checks" / kind).glob("*.json")):
        c = _json(p) or {}
        out[c.get("deed") or c.get("lot") or p.stem] = c.get("verdicts", [])
    return out


def deed_counts(deed: dict | None, verdicts: list[dict]) -> bool:
    """A deed counts when the last verdict on its latest reading passes every field (docs/DATA.md)."""
    if not deed or not deed.get("reading"):
        return False
    mine = [v for v in verdicts if v.get("reading") == deed["reading"]]
    return bool(mine) and all(mine[-1].get(f) == "pass" for f in CHECKED_FIELDS)


def chain_passes(verdicts: list[dict], field: str) -> bool:
    """A chain's lines (and links) count only after its last verdict passes them."""
    return bool(verdicts) and verdicts[-1].get(field) == "pass"


def links_reach(links: list[dict], k: int, verdicts: list[dict]) -> bool:
    """Whether the deed in force (links[k]) is shown as this lot's: every link from the newest down to it was
    found by a book and page a record names (`city_book_page`, `cited`), or the chain's last verdict passes
    `links`. A deed found by a search proves who it names, not that it is this lot's deed (docs/DATA.md
    "A deed era, lot by lot" step 3)."""
    return all(x.get("found_by") in NAMED_LINKS for x in links[:k + 1]) or chain_passes(verdicts, "links")


def _lot_passes(verdicts: list[dict], lot: str, reading: int) -> bool:
    """A traced lot's line passes by the last verdict on its latest reading (docs/DATA.md "Checks")."""
    mine = [v for v in verdicts if v.get("lot") == lot and v.get("reading") == reading]
    return bool(mine) and mine[-1].get("line") == "pass"


def book_page(rows: list[dict]) -> list[str]:
    """Every `BookPage` of a parcel's rows that are not units, as the city wrote it, in file order."""
    out = []
    for r in rows:
        if (r.get("Unit") or "").strip():
            continue
        v = (r.get("BookPage") or "").strip()
        if v not in NO_BOOK_PAGE and v not in out:
            out.append(v)
    return out


def where(deed: dict) -> str:
    """The deed's place in the registry, in words: book and page, or certificate."""
    if deed.get("book") and deed.get("page"):
        return f"Book {deed['book']} page {deed['page']}"
    if deed.get("certificate"):
        return f"certificate {deed['certificate']}"
    return deed["deed"]


def registry_dataset(deed_id: str | None) -> str:
    return DATASET.get((deed_id or "rec").split("-", 1)[0], DATASET["rec"])


# ---- the rules -------------------------------------------------------------
class _Registry:
    """The committed registry data: deeds, their checks and saved copies, chains and their checks."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.deeds = load_deeds(data_dir)
        self.deed_verdicts = _verdicts(data_dir, "deeds")
        self.chains = load_chains(data_dir)
        self.chain_verdicts = _verdicts(data_dir, "chains")
        rows = S.manifest_rows(data_dir)
        self.by_path = {r["store_path"]: r for r in rows}
        self.rows = rows

    def counts(self, deed_id: str) -> bool:
        return deed_counts(self.deeds.get(deed_id), self.deed_verdicts.get(deed_id, []))

    def recorded(self, deed_id: str) -> str | None:
        return (self.deeds.get(deed_id) or {}).get("recorded")

    def first_row(self, deed: dict) -> dict:
        """The manifest row of the deed's saved copy: its first page image, matched by store path and sha256,
        or the document that page is derived from (docs/DATA.md "Source store"), which is what the site served."""
        imgs = sorted(deed.get("images") or [], key=lambda i: i.get("image_page") or 0)
        if not imgs:
            raise SystemExit(f"{deed['deed']}: the deed file lists no saved page image")
        row = self.image_row(deed["deed"], imgs[0])
        if row.get("derived_from"):
            doc = self.by_path.get(row["derived_from"])
            if doc is None:
                raise SystemExit(f"{deed['deed']}: {row['store_path']} is derived from {row['derived_from']}, "
                                 f"which no manifest row lists")
            return doc
        return row

    def image_row(self, deed_id: str, img: dict) -> dict:
        row = self.by_path.get(img.get("store_path"))
        if row is None or row.get("sha256") != img.get("sha256"):
            raise SystemExit(f"{deed_id}: page image {img.get('store_path')} has no manifest row with its sha256")
        return row

    def search_row(self, store_path: str) -> dict:
        row = self.by_path.get(store_path)
        if row is None:
            raise SystemExit(f"search page {store_path} has no manifest row")
        return row


def in_force(chain: dict, reg: _Registry, as_of: str) -> tuple[str, int | None]:
    """The link in force on as_of: ("deed", index) for the newest link recorded on or before it;
    ("unread", index) when a link newer than that has no recording date yet (it may be the one in force);
    ("none", None) when every link was recorded after as_of."""
    for i, link in enumerate(chain.get("links") or []):
        rec = reg.recorded(link["deed"])
        if rec is None:
            return "unread", i
        if rec <= as_of:
            return "deed", i
    return "none", None


def _same_and_counted(links: list[dict], reg: _Registry) -> bool:
    return all(reg.counts(x["deed"]) and (reg.deeds.get(x["deed"]) or {}).get("premises") == "same"
               for x in links)


class _Lines:
    """Lot lines a deed era may borrow: the 2014 parcels (built), the traced 1930 lots and the plan lots."""

    def __init__(self, data_dir: Path, out_dir: Path):
        self.data_dir, self.out_dir = data_dir, out_dir
        city = {e["era"]: e for e in (_json(data_dir / CITY_ERAS) or {}).get("eras", [])}
        self.as_of_2014 = (city.get(LINE_2014) or {}).get("as_of")
        self.parcels_2014: dict[str, list] = {}
        for f in (_json(out_dir / "eras" / LINE_2014 / "lots.geojson") or {}).get("features", []):
            p = f["properties"]
            if p.get("kind") == "lot" and p.get("lot") is not None and f.get("geometry"):
                self.parcels_2014.setdefault(p["lot"], []).append(shape(f["geometry"]))
        self.traced = {era: self._traced(era) for era in (LINE_1930, PLANS)}
        self.placements = {p.stem: _json(p) for p in sorted((data_dir / "sheets" / PLANS).glob("*.json"))}

    def _traced(self, era: str) -> dict[str, dict]:
        """Traced lots of the era whose line passed its check: lot id -> feature."""
        fc = _json(self.data_dir / "transcription" / era / "lots.geojson") or {}
        verdicts = (_json(self.data_dir / "checks" / f"{era}.json") or {}).get("verdicts", [])
        out = {}
        for f in fc.get("features", []):
            p = f["properties"]
            if p.get("kind") == "lot" and p.get("status") == "traced" and f.get("geometry") \
                    and _lot_passes(verdicts, p["lot"], p.get("reading", 0)):
                out[p["lot"]] = f
        return out

    def city(self, lot: str):
        geoms = self.parcels_2014.get(lot)
        if not geoms:
            return None
        return geoms[0] if len(geoms) == 1 else shapely.union_all(geoms)

    def line(self, chain: dict, k: int, reg: _Registry, cverdicts: list[dict]):
        """The first line that applies to the deed in force (links[k]): (line object, WGS84 geometry), or
        (None, None). docs/DATA.md "A deed era, lot by lot" step 4."""
        links = chain.get("links") or []
        deed_id = links[k]["deed"]

        l14 = chain.get("line_2014")
        if l14 and l14.get("lot") and chain_passes(cverdicts, "line_2014") and self.as_of_2014:
            g = self.city(l14["lot"])
            status, j = in_force(chain, reg, self.as_of_2014)
            if g is not None and status == "deed" and j <= k and _same_and_counted(links[j:k], reg):
                return self._obj("city", LINE_2014, None, l14["lot"], links[j:k + 1]), g

        l30 = chain.get("line_1930")
        if l30 and l30.get("lot") and chain_passes(cverdicts, "line_1930") and links:
            oldest = reg.recorded(links[-1]["deed"])
            f = self.traced[LINE_1930].get(l30["lot"])
            if f is not None and oldest is not None and oldest < BEFORE \
                    and _same_and_counted(links[k:-1], reg):
                return self._obj("atlas", LINE_1930, f["properties"]["sheet"], l30["lot"], links[k:]), \
                    shape(f["geometry"])

        plan_lot = (chain.get("plan_lots") or {}).get(deed_id)
        if plan_lot and chain_passes(cverdicts, "plan_lots"):
            f = self.traced[PLANS].get(plan_lot)
            cited = {p.get("sheet") for p in (reg.deeds.get(deed_id) or {}).get("plans") or []}
            if f is not None and f["properties"]["sheet"] in cited:
                return self._obj("plan", PLANS, f["properties"]["sheet"], plan_lot, links[k:k + 1]), \
                    shape(f["geometry"])
        return None, None

    @staticmethod
    def _obj(kind: str, era: str, sheet: str | None, lot: str, links: list[dict]) -> dict:
        return {"kind": kind, "era": era, "sheet": sheet, "lot": lot, "deeds": [x["deed"] for x in links]}

    def plan_row(self, sheet: str, reg: _Registry) -> dict:
        """The manifest row of a plan's saved image: its placement's sha256, or else its first page."""
        sha = ((self.placements.get(sheet) or {}).get("image") or {}).get("sha256")
        hits = [r for r in reg.rows if r.get("deed") == sheet and r.get("dataset") == "registry-plans"]
        best = [r for r in hits if sha and r.get("sha256") == sha] or [r for r in hits if r.get("image_page") == 1]
        if not best:
            raise SystemExit(f"plan {sheet}: no manifest row for its saved image")
        return best[-1]


# ---- one deed era ----------------------------------------------------------
class _DeedEra:
    def __init__(self, era: dict, ctx: "_Build"):
        self.era, self.as_of, self.ctx = era["era"], era["as_of"], ctx
        self.features: list[dict] = []
        self.owners: dict[str, dict] = {}
        self.sources: dict[str, dict] = {}
        self.notes: dict[str, dict] = {}
        self.shown: dict[str, str] = {}  # deed id -> owner record id of the owner shown through it

    def _props(self, chain: str, area: str | None, **kw) -> dict:
        base = {"kind": "ground", "lot": None, "shade": None, "owner": None, "owners": [], "color_index": None,
                "source": None, "note": None, "sheets": [], "area": area, "address": None, "chain": chain,
                "line": None, "registry": None}
        base.update(kw)
        return base

    def _registry(self, lot: str, deed_id: str | None) -> dict:
        bp = self.ctx.book_pages.get(lot) or []
        return {"dataset": registry_dataset(deed_id), "book_page": bp[0] if bp else None, "deed": deed_id}

    def _ground(self, lot: str, polys: list, props: dict) -> None:
        for g in polys:
            self.features.append({"type": "Feature", "geometry": g, "properties": dict(props)})

    def _waiting(self, lot: str, polys: list, area: str | None, deed_id: str | None) -> None:
        self._ground(lot, polys, self._props(lot, area, shade="not_yet_transcribed",
                                             registry=self._registry(lot, deed_id)))

    def lot(self, lot: str, polys: list, area: str | None) -> None:
        ctx, reg = self.ctx, self.ctx.reg
        chain = reg.chains.get(lot)
        if chain is None or area is None:
            return self._waiting(lot, polys, area, None)
        links = chain.get("links") or []
        status, k = in_force(chain, reg, self.as_of)
        if status == "unread":
            return self._waiting(lot, polys, area, links[k]["deed"])
        if status == "none":
            if (chain.get("end") or {}).get("reason") == "no_online_link":
                nid = self._fog_note(lot, chain)
                return self._ground(lot, polys, self._props(lot, area, shade="fog", note=nid))
            return self._waiting(lot, polys, area, links[-1]["deed"] if links else None)
        deed_id = links[k]["deed"]
        deed = reg.deeds[deed_id]
        cverdicts = reg.chain_verdicts.get(lot, [])
        if not reg.counts(deed_id) or not deed.get("grantees") or not links_reach(links, k, cverdicts):
            return self._waiting(lot, polys, area, deed_id)
        line, geom = ctx.lines.line(chain, k, reg, cverdicts)
        if line is None:
            return self._waiting(lot, polys, area, deed_id)
        if line["kind"] == "plan":
            ctx.plan_copy(line["sheet"])
        sid = self._source(lot, deed)
        props = self._props(lot, area, kind="lot", lot=lot, source=sid, line=line)
        if deed.get("instrument") == "master_deed":
            props["shade"] = "condo"
        else:
            oid = self._owner(deed, lot, sid)
            props.update(shade="owner", owner=oid, owners=[oid])
            self.shown[deed_id] = oid
        self.features.append({"type": "Feature", "geometry": mapping(geom), "properties": props})

    def _source(self, lot: str, deed: dict) -> str:
        ctx = self.ctx
        src = S.deed_source(self.era, lot, deed, ctx.reg.first_row(deed), ctx.page_copies(deed), SHOWN_CROPS)
        self.sources[src["id"]] = src
        ctx.deed_source.setdefault(deed["deed"], src["id"])
        return src["id"]

    def _owner(self, deed: dict, lot: str, sid: str) -> str:
        name, others = deed["grantees"][0], deed["grantees"][1:]
        oid = f"{self.era}:{name}"
        co = "; ".join(others) if others else None
        rec = self.owners.setdefault(oid, {"id": oid, "era": self.era, "name": name, "co_owner": co,
                                           "lots": [], "units": [], "sources": [], "color_index": None})
        if rec["co_owner"] != co:
            rec["co_owner"] = None  # the records of this name give different co-grantees
        if lot not in rec["lots"]:
            rec["lots"].append(lot)
        rec["sources"].append(sid)
        return oid

    def _fog_note(self, lot: str, chain: dict) -> str:
        """The note of a lot whose chain ends, with no online link, after the era's date: every deed opened
        and every search page saved, with what each showed."""
        reg = self.ctx.reg
        links = chain.get("links") or []
        searched, pages = [], []
        for link in links:
            deed = reg.deeds.get(link["deed"]) or {"deed": link["deed"]}
            row = reg.first_row(deed) if deed.get("images") else None
            searched.append(S.deed_searched(deed, row, self._deed_result(deed)))
            pages += [(p, f"This search found the deed {link['deed']}.") for p in link.get("searched") or []]
        end = chain.get("end") or {}
        pages += [(p, "This search found no deed naming the next link in the chain.") for p in end.get("searched") or []]
        seen = set()
        for p, result in pages:
            if p not in seen:
                seen.add(p)
                searched.append(S.search_searched(reg.search_row(p), result))
        oldest = reg.deeds.get(links[-1]["deed"]) or {"deed": links[-1]["deed"]} if links else {"deed": lot}
        nid = f"{self.era}:{lot}"
        self.notes[nid] = {"id": nid, "era": self.era, "reason": "chain_stops", "searched": searched,
                           "text": STOPS_TEXT.format(lot=lot, recorded=oldest.get("recorded") or "on an unread date",
                                                     where=where(oldest))}
        return nid

    def _deed_result(self, deed: dict) -> str:
        if not self.ctx.reg.counts(deed["deed"]):
            return "The deed is opened and saved; its reading is not yet checked."
        cites = deed.get("cites") or []
        if not cites:
            return f"The deed was recorded on {deed['recorded']} and cites no earlier deed for the premises."
        named = ", ".join(where({**S.cite(c), "deed": "?"}) for c in cites)
        return f"The deed was recorded on {deed['recorded']} and cites {named} as the seller's title."

    def write(self, out_dir: Path) -> None:
        d = out_dir / "eras" / self.era
        T._write_json(d / "lots.geojson", {"type": "FeatureCollection", "features": self.features})
        T._write_json(d / "owners.json", self.owners)
        T._write_json(d / "sources.json", self.sources)
        T._write_json(d / "notes.json", self.notes)


# ---- the whole build -------------------------------------------------------
class _Build:
    def __init__(self, data_dir: Path, store_dir: Path, out_dir: Path):
        self.data_dir, self.out_dir = data_dir, out_dir
        self.store = Store(root=store_dir, data_dir=data_dir)  # an evicted copy comes back from the bucket
        self.reg = _Registry(data_dir)
        self.lines = _Lines(data_dir, out_dir)
        self.book_pages = self._book_pages()
        self.deed_source: dict[str, str] = {}  # deed id -> the first source id it is shown through
        self._pages: dict[str, list[str]] = {}
        self._plans: set[str] = set()

    def _book_pages(self) -> dict[str, list[str]]:
        city = T._read_jsonl(self.data_dir / T.MANIFEST)
        prop = T._newest(city, f"city-property-fy{T._fiscal_year(city)}", ".csv")
        return {lot: bp for lot, rows in T._read_property(self.store.path(prop)).items()
                if (bp := book_page(rows))}

    def page_copies(self, deed: dict) -> list[str]:
        """The web copies of a counted deed's pages, written once: deeds/<deed id>/p<nn>.jpg."""
        did = deed["deed"]
        if did not in self._pages:
            out = []
            for img in sorted(deed.get("images") or [], key=lambda i: i.get("image_page") or 0):
                row = self.reg.image_row(did, img)
                rel = f"deeds/{did}/p{int(img['image_page']):02d}.jpg"
                out.append(S.page_web_copy(self.store, row, self.out_dir, rel))
            self._pages[did] = out
        return self._pages[did]

    def plan_copy(self, sheet: str) -> None:
        if sheet not in self._plans:
            row = self.lines.plan_row(sheet, self.reg)
            S.web_copy(self.store.path(row), self.out_dir / "sheets" / f"{sheet}.jpg")
            self._plans.add(sheet)

    def today_lots(self) -> list[tuple[str, list, str | None]]:
        """Today's lots in file order: (lot id, its polygons as GeoJSON geometries, its area)."""
        feats = (_json(self.out_dir / "eras" / T.ERA / "lots.geojson") or {}).get("features", [])
        if not feats:
            raise SystemExit("deeds: build/eras/today/lots.geojson is missing; the today module runs first")
        out: dict[str, tuple[list, str | None]] = {}
        for f in feats:
            p = f["properties"]
            if p.get("kind") != "lot" or p.get("lot") is None or not f.get("geometry"):
                continue
            polys, area = out.setdefault(p["lot"], ([], p.get("area")))
            polys.append(f["geometry"])
        return [(lot, polys, area) for lot, (polys, area) in out.items()]

    def chains_json(self) -> dict:
        reg = self.reg
        out = {}
        for lot, chain in sorted(reg.chains.items()):
            links = chain.get("links") or []
            # the first link a search found (name search, grantor index, certificate trail) that the chain's
            # last verdict has not passed: from it down, a deed may be a namesake's, so it and every older deed
            # wait under `pending`, never in the chain (docs/DATA.md "chains.json")
            checked = chain_passes(reg.chain_verdicts.get(lot, []), "links")
            cut = next((i for i, x in enumerate(links) if not checked and x.get("found_by") not in NAMED_LINKS),
                       len(links))
            listed: dict[str, list[dict]] = {"deeds": [], "pending": []}
            for i, link in enumerate(links):
                did = link["deed"]
                if not reg.counts(did):
                    continue
                d = reg.deeds[did]
                # every listed deed opens its own saved pages and original URL, shown in a deed era or not
                images = self.page_copies(d)
                listed["deeds" if i < cut else "pending"].append({
                    "deed": did, "recorded": d.get("recorded"), "grantors": list(d.get("grantors") or []),
                    "grantees": list(d.get("grantees") or []), "office": d.get("office"),
                    "book": d.get("book"), "page": d.get("page"), "certificate": d.get("certificate"),
                    "cites": [S.cite(c) for c in d.get("cites") or []], "found_by": link.get("found_by"),
                    "from": link.get("from"), "url": reg.first_row(d)["url"], "images": images,
                    "source": self.deed_source.get(did)})
            end = chain.get("end") or {}
            # a chain with a link not yet counted, or one waiting on the links verdict, is not finished: the
            # deeds shown do not reach its end
            whole = cut == len(links) and all(reg.counts(x["deed"]) for x in links)
            out[lot] = {"lot": lot, "start_book_page": list((chain.get("start") or {}).get("book_page") or []),
                        "deeds": listed["deeds"], "pending": listed["pending"],
                        "end": {"reason": end.get("reason") if whole else None, "note": end.get("note")}}
        return out

    def links_json(self, eras: list[_DeedEra]) -> dict:
        out = []
        for p in sorted((self.data_dir / "links").glob("*.json")):
            link = _json(p)
            src = link.get("source") or {}
            out.append({"id": link["id"], "owners": list(link["owners"]),
                        "source": {k: src.get(k) for k in ("kind", "dataset", "deed", "book", "page", "url")},
                        "note": link.get("note")})
        by_deed: dict[str, list[tuple[str, str]]] = {}
        for e in eras:
            for did, oid in e.shown.items():
                by_deed.setdefault(did, []).append((e.era, oid))
        for did, shown in sorted(by_deed.items()):
            if len(shown) < 2:
                continue
            d = self.reg.deeds[did]
            row = self.reg.first_row(d)
            names = ", ".join(era for era, _ in shown)
            out.append({"id": f"deed:{did}", "owners": [oid for _, oid in shown],
                        "source": {"kind": "deed", "dataset": row["dataset"], "deed": did, "book": d.get("book"),
                                   "page": d.get("page"), "url": row["url"]},
                        "note": f"The deed recorded on {d['recorded']} ({where(d)}) is the latest checked deed in "
                                f"its chain of title on 1 January of each of the eras {names}, so its grantees "
                                f"own the ground in each."})
        return {"links": out}

    def done_in(self, lots: list[tuple[str, list, str | None]], eras: list[str]) -> None:
        """Add the deed eras to build/areas.geojson `done_in` for each area whose every today's lot has a
        finished, counted and checked chain (docs/DATA.md "areas.geojson")."""
        p = self.out_dir / "areas.geojson"
        fc = _json(p)
        if not fc or not eras:
            return
        reg = self.reg
        inside: dict[str, list[str]] = {}
        for lot, _, area in lots:
            if area:
                inside.setdefault(area, []).append(lot)

        def done(lot: str) -> bool:
            c = reg.chains.get(lot)
            if not c or not (c.get("end") or {}).get("reason"):
                return False
            if not all(reg.counts(x["deed"]) for x in c.get("links") or []):
                return False
            v = reg.chain_verdicts.get(lot, [])
            named = ["links"] + [f for f in ("line_2014", "line_1930", "plan_lots") if c.get(f)]
            return all(chain_passes(v, f) for f in named)

        order = [e["era"] for e in (_json(self.out_dir / "eras.json") or {}).get("eras", [])]
        for f in fc["features"]:
            aid = f["properties"]["id"]
            if inside.get(aid) and all(done(lot) for lot in inside[aid]):
                have = list(f["properties"].get("done_in") or [])
                have += [e for e in eras if e not in have]
                f["properties"]["done_in"] = sorted(have, key=lambda e: order.index(e) if e in order else len(order))
        T._write_json(p, fc)


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    data_dir, store_dir, out_dir = Path(data_dir), Path(store_dir), Path(out_dir)
    ctx = _Build(data_dir, store_dir, out_dir)
    lots = ctx.today_lots()
    built = []
    for e in deed_eras(data_dir):
        era = _DeedEra(e, ctx)
        for lot, polys, area in lots:
            era.lot(lot, polys, area)
        era.write(out_dir)
        built.append(era)
    T._write_json(out_dir / "chains.json", ctx.chains_json())
    T._write_json(out_dir / "links.json", ctx.links_json(built))
    ctx.done_in(lots, [e.era for e in built])


# ---- checks the tests share ------------------------------------------------
def _cites(deed: dict | None, target: dict | None) -> bool:
    """Whether `deed` cites `target` by book and page or by certificate."""
    if not deed or not target:
        return False
    for c in deed.get("cites") or []:
        if c.get("book") and c.get("page") and (c.get("book"), c.get("page")) == (target.get("book"), target.get("page")):
            return True
        if c.get("certificate") and c.get("certificate") == target.get("certificate"):
            return True
    return False


def link_problems(chain: dict, deeds: dict[str, dict], rows: list[dict]) -> list[str]:
    """Each way a chain's links fail acceptance 24: a link that neither is the book and page the later deed
    (or the city) gives nor records how it was found in saved search pages; an end not as the spec says."""
    lot = chain.get("lot")
    paths_ = {r["store_path"]: r for r in rows}
    start = chain.get("start") or {}
    out = []
    links = chain.get("links") or []
    ids = [x.get("deed") for x in links]
    for i, link in enumerate(links):
        did, how, frm = link.get("deed"), link.get("found_by"), link.get("from")
        deed = deeds.get(did)
        tag = f"{lot}: link {i + 1} ({did})"
        if how not in FOUND_BY:
            out.append(f"{tag}: found_by {how!r} is not one of {', '.join(FOUND_BY)}")
            continue
        if deed is None:
            out.append(f"{tag}: no deed file data/deeds/{did}.json")
            continue
        if how == "city_book_page":
            bp = f"{deed.get('book')}/{deed.get('page')}"
            if bp not in (start.get("book_page") or []) or frm is not None:
                out.append(f"{tag}: city_book_page but {bp} is not among start.book_page {start.get('book_page')}")
        elif how == "cited":
            if frm not in ids[:i] and frm != start.get("unit_deed"):
                out.append(f"{tag}: cited from {frm!r}, which is not a newer link or the unit deed")
            elif not _cites(deeds.get(frm), deed):
                out.append(f"{tag}: {frm} does not cite it")
        else:
            searched = link.get("searched") or []
            if not searched:
                out.append(f"{tag}: found by {how} but lists no saved search page")
            out += [f"{tag}: search page {p} has no manifest row" for p in searched if p not in paths_]
            if frm not in ids[:i] and frm != start.get("unit_deed"):
                out.append(f"{tag}: found by {how} from {frm!r}, which is not a newer link")
    end = chain.get("end") or {}
    reason = end.get("reason")
    if reason not in END_REASONS + (None,):
        out.append(f"{lot}: end.reason {reason!r}")
    if reason == "before_1930":
        oldest = deeds.get(ids[-1]) if ids else None
        if not oldest or not oldest.get("recorded") or oldest["recorded"] >= BEFORE:
            out.append(f"{lot}: end before_1930 but the oldest link is not recorded before {BEFORE}")
    if reason == "no_online_link":
        if not end.get("searched"):
            out.append(f"{lot}: end no_online_link but lists no saved search page")
        out += [f"{lot}: end search page {p} has no manifest row" for p in end.get("searched") or [] if p not in paths_]
    return out


# ---- report ----------------------------------------------------------------
def report(out_dir: Path) -> list[dict]:
    out = []
    for e in (_json(Path(out_dir) / "eras.json") or {}).get("eras", []):
        if e["kind"] != "deed":
            continue
        d = Path(out_dir) / "eras" / e["era"]
        feats = (_json(d / "lots.geojson") or {}).get("features", [])
        lots = {}
        for f in feats:  # one row per today's lot, however many polygons it has
            lots.setdefault(f["properties"]["chain"], f["properties"])
        shades = [p["shade"] for p in lots.values()]
        out.append({"era": e["era"], "lots": len(lots), "owners": shades.count("owner"),
                    "condominiums": shades.count("condo"), "fog": shades.count("fog"),
                    "not_yet_transcribed": shades.count("not_yet_transcribed"),
                    "owner_records": len(_json(d / "owners.json") or {})})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.build.deeds", description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true", help="print the counts after building")
    ap.add_argument("--data", type=Path, default=paths.DATA_DIR)
    ap.add_argument("--store", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=paths.BUILD_DIR)
    args = ap.parse_args(argv)
    build(args.data, args.store or paths.source_store(), args.out)
    if args.report:
        chains = _json(args.out / "chains.json") or {}
        links = (_json(args.out / "links.json") or {}).get("links", [])
        print(f"chains of title: {len(chains)}; links between eras: {len(links)}")
        for r in report(args.out):
            print(f"{r['era']}: {r['lots']} of today's lots: {r['owners']} with owners ({r['owner_records']} owner "
                  f"records), {r['condominiums']} condominiums, {r['fog']} fog, "
                  f"{r['not_yet_transcribed']} not yet transcribed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
