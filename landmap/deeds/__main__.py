"""Walk a lot's chain of title, read each deed from its page images, and check both.

Spec 1 "Owners after 1930: the chain of title", steps 1 to 5 and 9. Deeds are kept in data/deeds/<deed id>.json
with their crops in data/deeds/crops/, chains in data/chains/<today's lot id>.json, verdicts in
data/checks/deeds/ and data/checks/chains/ (docs/DATA.md "Deeds", "Chains of title", "Deed and chain checks").
Page images and search pages are saved first with `python -m landmap.store add ... --deed/--query`.

Walking
  start <lot> [--unit-deed <deed id>]   data/chains/<lot>.json from the newest property database: the parcel's
                                        PIDs and BookPage as written; the walker is BEADS_ACTOR
  link <lot> <deed id> --found-by city_book_page|cited|name_search|grantor_index|certificate
       [--from <newer deed id>] [--searched <store path> ...] [--note '...']
                                        the next (older) link
  end <lot> --reason before_1930|no_online_link --note '...' [--searched <store path> ...]
  line <lot> --2014 <FY2015 lot id> --note '...' | --1930 <1930 lot id> --note '...' | --plan <deed id> <plan lot>
                                        the lot whose line a deed era may borrow; lines_by is BEADS_ACTOR
Reading
  view <deed id> [--page n] [--box x0 y0 x1 y1]   a page image with a pixel grid, in the agent's scratch folder
  read <deed id> --instrument deed|master_deed|unit_deed|certificate|other
       --grantor '<as spelled>' ... --grantee '<as spelled>' ... --recorded YYYY-MM-DD
       [--cites rec:<book>/<page> | reg:<book>/<page> | cert:<number> ...] --premises same|changed|unclear
       [--plan <plan sheet id> '<as written>' ...] [--document N] [--certificate N] [--note '...']
       --crop <field> <image page> x0 y0 x1 y1 ...   one or more boxes per field read; the reader is BEADS_ACTOR
Checking
  check-deed <deed id> --grantors pass|fail --grantees ... --recorded ... --book-page ... --cites ...
       --premises ... --plans ... --note '...'     refused to the deed's reader
  check-chain <lot> --links pass|fail [--line-2014 pass|fail] [--line-1930 ...] [--plan-lots ...] --note '...'
                                        refused to the chain's walker and to whoever set its lines
  status [--area <id>]                  per lot: links, end, deeds read, counted, failed and unchecked, verdicts
  validate                              exit 1 on any key in data/deeds/, data/chains/ or their checks that
                                        docs/DATA.md does not list: no price, mortgage or address is stored
  crops [--check]                       cut every deed crop again from the store; --check compares

Every command takes --data DIR (default data/) and --store DIR (default the source store); pictures go to
--out DIR (default the agent's scratch folder).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from landmap import paths
from landmap.build import deeds as D
from landmap.build import today as T
from landmap.georef.__main__ import default_out, open_image, read_json, write_json
from landmap.store import SEARCH_DATASET, Store, StoreError
from landmap.trace import page as P
from landmap.trace.__main__ import actor, cut, today

PASS_FAIL = ("pass", "fail")
INSTRUMENTS = ("deed", "master_deed", "unit_deed", "certificate", "other")
PREMISES = ("same", "changed", "unclear")
FIELDS = D.CHECKED_FIELDS  # grantors, grantees, recorded, book_page, cites, premises, plans
ALWAYS_CROPPED = ("grantors", "grantees", "recorded", "book_page", "premises")
LINES = ("line_2014", "line_1930", "plan_lots")
DEED_ID = re.compile(r"^(?:(rec|reg)-([^-/\s]+)-([^-/\s]+)|(cert)-([^-/\s]+))$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROPERTY_DATASET = "city-property-fy{}"

# Every key docs/DATA.md lists for the files under data/deeds/, data/chains/ and their checks. Anything else
# (a price, a mortgage, a party's address) is refused by `validate` (spec "Owners after 1930", step 9).
KEYS = {
    "deed": {"deed", "office", "instrument", "book", "page", "document", "certificate", "images", "reading",
             "grantors", "grantees", "recorded", "cites", "premises", "plans", "crops", "reader", "note"},
    "image": {"store_path", "sha256", "image_page"},
    "cite": {"office", "book", "page", "certificate"},
    "plan": {"sheet", "as_written"},
    "crops": set(FIELDS),
    "crop": {"path", "image_page", "box_px"},
    "eras": {"eras", "note"},
    "era": {"era", "year", "as_of"},
    "chain": {"lot", "start", "links", "end", "line_2014", "line_1930", "plan_lots", "walker", "lines_by", "date"},
    "start": {"dataset", "pids", "book_page", "unit_deed"},
    "link": {"deed", "found_by", "from", "searched", "note"},
    "end": {"reason", "note", "searched"},
    "line": {"lot", "note"},
    "deed_check": {"deed", "verdicts"},
    "deed_verdict": {"reading", *FIELDS, "checker", "date", "note"},
    "chain_check": {"lot", "verdicts"},
    "chain_verdict": {"links", *LINES, "checker", "date", "note"},
}


@dataclass
class Ctx:
    data: Path
    store: Path
    out: Path

    # ---- files ------------------------------------------------------------------------
    def deed_path(self, deed: str) -> Path:
        return self.data / "deeds" / f"{deed}.json"

    def chain_path(self, lot: str) -> Path:
        return self.data / "chains" / f"{lot}.json"

    def deed_checks_path(self, deed: str) -> Path:
        return self.data / "checks" / "deeds" / f"{deed}.json"

    def chain_checks_path(self, lot: str) -> Path:
        return self.data / "checks" / "chains" / f"{lot}.json"

    def crops_dir(self) -> Path:
        return self.data / "deeds" / "crops"

    def crop_rel(self, deed: str, field: str, n: int, reading: int) -> str:
        """Relative to the repo root (the data folder's parent), as docs/DATA.md "Paths" asks."""
        return f"{self.data.name}/deeds/crops/{deed}-{field}-{n}-r{reading}.png"

    def crop_abs(self, rel: str) -> Path:
        return self.data.parent / rel

    def chain(self, lot: str) -> dict:
        c = read_json(self.chain_path(lot))
        if c is None:
            raise SystemExit(f"no chain of title for {lot}: start it with: start {lot}")
        return c

    def save_chain(self, c: dict) -> None:
        write_json(self.chain_path(c["lot"]), {k: c.get(k) for k in KEYS_ORDER["chain"]})

    def deed(self, deed: str) -> dict | None:
        return read_json(self.deed_path(deed))

    def deed_verdicts(self, deed: str) -> list[dict]:
        return (read_json(self.deed_checks_path(deed)) or {}).get("verdicts", [])

    def chain_verdicts(self, lot: str) -> list[dict]:
        return (read_json(self.chain_checks_path(lot)) or {}).get("verdicts", [])

    # ---- the store ---------------------------------------------------------------------
    def st(self) -> Store:
        return Store(root=self.store, data_dir=self.data)

    def rows(self) -> list[dict]:
        return self.st().rows()

    def page_rows(self, deed: str) -> list[dict]:
        """The manifest rows of the deed's saved page images, one per image page (the newest), in page order."""
        by_page: dict[int, dict] = {}
        for r in self.rows():
            if r.get("deed") == deed and r.get("image_page"):
                by_page[int(r["image_page"])] = r
        return [by_page[k] for k in sorted(by_page)]

    def open_page(self, row: dict):
        try:
            p = self.st().path(row)
        except StoreError as e:
            raise SystemExit(f"saved copy missing from the source store: {e}")
        im = open_image(p)
        im.load()
        return im

    def search_paths(self) -> set[str]:
        return {r["store_path"] for r in self.rows() if r.get("dataset") == SEARCH_DATASET}


KEYS_ORDER = {
    "chain": ("lot", "start", "links", "end", "line_2014", "line_1930", "plan_lots", "walker", "lines_by", "date"),
    "deed": ("deed", "office", "instrument", "book", "page", "document", "certificate", "images", "reading",
             "grantors", "grantees", "recorded", "cites", "premises", "plans", "crops", "reader", "note"),
}


# ---- small helpers --------------------------------------------------------------------------
def parse_deed_id(deed: str) -> dict:
    """office, book, page and certificate as the registry writes them (an id's _ is the registry's /)."""
    m = DEED_ID.match(deed or "")
    if not m:
        raise SystemExit(f"{deed!r} is not a deed id: rec-<book>-<page>, reg-<book>-<page> or cert-<number>, "
                         f"with any / written _ (docs/DATA.md \"Ids\")")
    if m.group(4):
        return {"office": "registered", "book": None, "page": None, "certificate": m.group(5).replace("_", "/")}
    return {"office": "recorded" if m.group(1) == "rec" else "registered",
            "book": m.group(2).replace("_", "/"), "page": m.group(3).replace("_", "/"), "certificate": None}


def parse_cite(text: str) -> dict:
    """rec:<book>/<page>, reg:<book>/<page> or cert:<number>."""
    m = re.fullmatch(r"\s*(rec|reg):\s*([^/\s]+)\s*/\s*([^/\s]+)\s*|\s*cert:\s*(\S+)\s*", text)
    if not m:
        raise SystemExit(f"--cites {text!r}: write rec:<book>/<page>, reg:<book>/<page> or cert:<number>")
    if m.group(4):
        return {"office": "registered", "book": None, "page": None, "certificate": m.group(4)}
    return {"office": "recorded" if m.group(1) == "rec" else "registered", "book": m.group(2), "page": m.group(3),
            "certificate": None}


def deed_words(deed_id: str) -> str:
    d = parse_deed_id(deed_id)
    return f"certificate {d['certificate']}" if d["certificate"] else f"Book {d['book']} page {d['page']}"


def latest_verdict(verdicts: list[dict], reading: int) -> dict | None:
    mine = [v for v in verdicts if v.get("reading") == reading]
    return mine[-1] if mine else None


def deed_state(ctx: Ctx, deed_id: str) -> str:
    """unread, unchecked, counted or failed: by the last verdict on the deed's latest reading."""
    d = ctx.deed(deed_id)
    if not d or not d.get("reading"):
        return "unread"
    v = latest_verdict(ctx.deed_verdicts(deed_id), d["reading"])
    if v is None:
        return "unchecked"
    return "counted" if all(v.get(f) == "pass" for f in FIELDS) else "failed"


def refuse_other_walker(c: dict, who: str) -> None:
    """A chain has one walker (docs/DATA.md), so its checker can be any agent but that one."""
    if c.get("walker") and c["walker"] != who:
        raise SystemExit(f"refused: {c['lot']}'s walker is {c['walker']}. A chain has one walker, so that its "
                         f"checker is never one of the agents who walked it; ask the lead to reassign the chain")


def note_text(text: str | None, what: str = "--note") -> str:
    s = (text or "").strip()
    if not s:
        raise SystemExit(f"{what} says what was done or compared")
    return s


def check_searched(ctx: Ctx, searched: list[str]) -> list[str]:
    known = ctx.search_paths()
    bad = [p for p in searched if p not in known]
    if bad:
        raise SystemExit(f"--searched {', '.join(bad)}: no manifest row of dataset {SEARCH_DATASET} has that store "
                         f"path; save each search page first with python -m landmap.store add ... --query '<json>'")
    return list(searched)


# ---- commands: walking ----------------------------------------------------------------------
def newest_property(ctx: Ctx) -> tuple[str, dict[str, list[dict]]]:
    """The newest property database (the fiscal year with a property CSV and a parcels GeoJSON saved)."""
    city = [r for r in ctx.rows() if str(r.get("dataset", "")).startswith("city-")]
    fy = T._fiscal_year(city)
    row = T._newest(city, PROPERTY_DATASET.format(fy), ".csv")
    try:
        path = ctx.st().path(row)
    except StoreError as e:
        raise SystemExit(f"saved copy missing from the source store: {e}")
    return PROPERTY_DATASET.format(fy), T._read_property(path)


def cmd_start(ctx: Ctx, a) -> int:
    who = actor("walker")
    if ctx.chain_path(a.lot).is_file():
        raise SystemExit(f"{a.lot} already has a chain of title in {ctx.chain_path(a.lot)}")
    dataset, by_lot = newest_property(ctx)
    rows = by_lot.get(a.lot)
    if not rows:
        raise SystemExit(f"no row of {dataset} has GISID {a.lot}")
    not_units = [r for r in rows if not (r.get("Unit") or "").strip()]
    pids = []
    for r in not_units or rows:
        if (pid := (r.get("PID") or "").strip()) and pid not in pids:
            pids.append(pid)
    if a.unit_deed:
        parse_deed_id(a.unit_deed)
    c = {"lot": a.lot,
         "start": {"dataset": dataset, "pids": pids, "book_page": D.book_page(rows), "unit_deed": a.unit_deed},
         "links": [], "end": {"reason": None, "note": None, "searched": []},
         "line_2014": None, "line_1930": None, "plan_lots": {}, "walker": who, "lines_by": None, "date": today()}
    ctx.save_chain(c)
    bp = c["start"]["book_page"]
    print(f"started {ctx.chain_path(a.lot)}: {dataset} PIDs {', '.join(pids)}; BookPage "
          f"{', '.join(bp) if bp else 'none'}; walker {who}")
    usable = [v for v in bp if D.BOOK_PAGE.match(v)]
    for v in bp:
        if not D.BOOK_PAGE.match(v):
            print(f"  BookPage {v!r} is not <digits>/<digits>: it is never used as a link")
    if usable:
        b, p = usable[0].split("/")
        print(f"next: open Book {b} page {p}, save its pages, then: link {a.lot} rec-{b}-{p} --found-by city_book_page"
              f" (reg-{b}-{p} if it is registered land)")
    return 0


def cmd_link(ctx: Ctx, a) -> int:
    who = actor("walker")
    c = ctx.chain(a.lot)
    refuse_other_walker(c, who)
    if (c.get("end") or {}).get("reason"):
        raise SystemExit(f"{a.lot}'s walk has ended ({c['end']['reason']}); a link after the end is refused")
    target = parse_deed_id(a.deed)
    ids = [x["deed"] for x in c["links"]]
    if a.deed in ids:
        raise SystemExit(f"{a.deed} is already link {ids.index(a.deed) + 1} of {a.lot}")
    unit = (c.get("start") or {}).get("unit_deed")
    how, frm, searched = a.found_by, a.from_, list(a.searched or [])
    if how == "city_book_page":
        if frm is not None or searched:
            raise SystemExit("a city_book_page link has no --from and no --searched: the city's BookPage names it")
        bp = f"{target['book']}/{target['page']}"
        if target["certificate"] or bp not in (c["start"].get("book_page") or []):
            raise SystemExit(f"{a.deed} is not the book and page the city gives: start.book_page is "
                             f"{c['start'].get('book_page')}")
    else:
        if frm is None:
            raise SystemExit(f"a {how} link needs --from: the newer deed whose seller it follows")
        if frm not in ids and frm != unit:
            raise SystemExit(f"--from {frm} is not a link of {a.lot}" + (f" or its unit deed {unit}" if unit else ""))
        if how == "cited":
            if searched:
                raise SystemExit("a cited link has no --searched: the newer deed names it")
            src = ctx.deed(frm)
            if not src or not src.get("reading"):
                raise SystemExit(f"{frm} has not been read: read it first, so its cites are on record")
            if not D._cites(src, target):
                raise SystemExit(f"{frm} cites {src.get('cites')}, not {deed_words(a.deed)}")
        else:
            if not searched:
                raise SystemExit(f"a {how} link lists with --searched the store path of each saved search page "
                                 f"that found it")
            check_searched(ctx, searched)
    c["links"].append({"deed": a.deed, "found_by": how, "from": frm, "searched": searched,
                       "note": (a.note or "").strip() or None})
    c["date"] = today()
    ctx.save_chain(c)
    print(f"{a.lot} link {len(c['links'])}: {a.deed} ({deed_words(a.deed)}), found by {how}"
          + (f" from {frm}" if frm else "") + f"; walker {c['walker']}")
    return 0


def cmd_end(ctx: Ctx, a) -> int:
    who = actor("walker")
    c = ctx.chain(a.lot)
    refuse_other_walker(c, who)
    if (c.get("end") or {}).get("reason"):
        raise SystemExit(f"{a.lot}'s walk already ended: {c['end']['reason']}")
    if not c["links"]:
        raise SystemExit(f"{a.lot} has no links yet")
    note = note_text(a.note)
    searched = list(a.searched or [])
    if a.reason == "before_1930":
        oldest = c["links"][-1]["deed"]
        rec = (ctx.deed(oldest) or {}).get("recorded")
        if not rec:
            raise SystemExit(f"the oldest link {oldest} has not been read, so its recording date is not on record")
        if rec >= D.BEFORE:
            raise SystemExit(f"the oldest link {oldest} was recorded {rec}, not before {D.BEFORE}: walk on")
    else:
        if not searched:
            raise SystemExit("no_online_link lists with --searched every search page saved for the next link")
    check_searched(ctx, searched)
    c["end"] = {"reason": a.reason, "note": note, "searched": searched}
    c["date"] = today()
    ctx.save_chain(c)
    print(f"{a.lot} ends: {a.reason}, after {len(c['links'])} links")
    return 0


def _lots(ctx: Ctx, era: str) -> dict[str, dict]:
    fc = read_json(ctx.data / "transcription" / era / "lots.geojson") or {"features": []}
    return {f["properties"]["lot"]: f for f in fc["features"] if f["properties"].get("kind") == "lot"}


def cmd_line(ctx: Ctx, a) -> int:
    who = actor("setter of the lines")
    c = ctx.chain(a.lot)
    if c.get("lines_by") and c["lines_by"] != who:
        raise SystemExit(f"refused: {a.lot}'s lines were set by {c['lines_by']}. One agent sets a chain's lines, so "
                         f"that its checker is never one of the agents who set them; ask the lead")
    given = [x for x in (a.l2014, a.l1930, a.plan) if x is not None]
    if len(given) != 1:
        raise SystemExit("give one of --2014 <lot>, --1930 <lot> or --plan <deed id> <plan lot>")
    if a.plan is not None:
        deed_id, plan_lot = a.plan
        if deed_id not in [x["deed"] for x in c["links"]]:
            raise SystemExit(f"{deed_id} is not a link of {a.lot}")
        d = ctx.deed(deed_id)
        if not d or not d.get("reading"):
            raise SystemExit(f"{deed_id} has not been read, so the plans it cites are not on record")
        lot = _lots(ctx, D.PLANS).get(plan_lot)
        if lot is None:
            raise SystemExit(f"no traced plan lot {plan_lot} in {ctx.data / 'transcription' / D.PLANS / 'lots.geojson'}")
        sheet = lot["properties"]["sheet"]
        if sheet not in [p.get("sheet") for p in d.get("plans") or []]:
            raise SystemExit(f"{deed_id} cites the plans {[p.get('sheet') for p in d.get('plans') or []]}, not {sheet}")
        c["plan_lots"] = dict(c.get("plan_lots") or {}) | {deed_id: plan_lot}
        said = f"plan lot {plan_lot} for {deed_id}"
    elif a.l1930 is not None:
        if a.l1930 not in _lots(ctx, D.LINE_1930):
            raise SystemExit(f"no traced lot {a.l1930} in {ctx.data / 'transcription' / D.LINE_1930 / 'lots.geojson'}")
        c["line_1930"] = {"lot": a.l1930, "note": note_text(a.note)}
        said = f"line_1930 {a.l1930}"
    else:
        c["line_2014"] = {"lot": a.l2014, "note": note_text(a.note)}
        said = f"line_2014 {a.l2014}"
    c["lines_by"] = who
    c["date"] = today()
    ctx.save_chain(c)
    print(f"{a.lot}: {said}, set by {who}")
    return 0


# ---- commands: reading ------------------------------------------------------------------------
def cmd_view(ctx: Ctx, a) -> int:
    rows = ctx.page_rows(a.deed)
    if not rows:
        raise SystemExit(f"no saved page image of {a.deed}: save them with python -m landmap.store add ... "
                         f"--deed {a.deed} --image-page <n>")
    row = next((r for r in rows if int(r["image_page"]) == a.page), None)
    if row is None:
        raise SystemExit(f"{a.deed} has image pages {[int(r['image_page']) for r in rows]}, not {a.page}")
    im = ctx.open_page(row)
    box = tuple(a.box) if a.box else (0, 0, im.width, im.height)
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= im.width and 0 <= y0 < y1 <= im.height):
        raise SystemExit(f"--box {x0} {y0} {x1} {y1} must have x0 < x1, y0 < y1 inside the page ({im.width} x {im.height})")
    name = f"{a.deed}-p{a.page:02d}" + (f"_{x0}_{y0}_{x1}_{y1}" if a.box else "") + ".png"
    title = f"{a.deed} image page {a.page} of {len(rows)}, x {x0}-{x1} y {y0}-{y1}"
    print(P.render(im, box, [], None, ctx.out / "deeds" / name, a.size, title=title))
    return 0


def _names(values: list[str] | None, what: str) -> list[str]:
    out = [v.strip() for v in values or []]
    if not out or any(not v for v in out):
        raise SystemExit(f"--{what} is each party as the deed spells it, at least one, none empty")
    return out


def cmd_read(ctx: Ctx, a) -> int:
    who = actor("reader")
    ident = parse_deed_id(a.deed)
    rows = ctx.page_rows(a.deed)
    if not rows:
        raise SystemExit(f"no saved page image of {a.deed}: save them first with python -m landmap.store add ... "
                         f"--deed {a.deed} --image-page <n>")
    if not DATE.match(a.recorded or ""):
        raise SystemExit(f"--recorded {a.recorded!r} is the registry stamp's date as YYYY-MM-DD")
    try:
        datetime.strptime(a.recorded, "%Y-%m-%d")
    except ValueError:
        raise SystemExit(f"--recorded {a.recorded} is not a date")
    cites = [parse_cite(t) for t in a.cites or []]
    plans = [{"sheet": s, "as_written": w} for s, w in a.plan or []]
    for p in plans:
        if not p["sheet"].startswith("plan-") or not p["as_written"].strip():
            raise SystemExit(f"--plan {p['sheet']} {p['as_written']!r}: a plan sheet id (plan-<book>-<number>) and "
                             f"the plan's book or year and number as the deed writes them")
    filled = {"grantors": True, "grantees": True, "recorded": True, "book_page": True, "premises": True,
              "cites": bool(cites), "plans": bool(plans)}
    boxes: dict[str, list[tuple[int, list[int]]]] = {}
    pages = {int(r["image_page"]): r for r in rows}
    opened: dict[int, object] = {}
    for field, page, *box in a.crop or []:
        if field not in FIELDS:
            raise SystemExit(f"--crop {field}: the fields are {', '.join(FIELDS)}")
        try:
            page, box = int(page), [int(v) for v in box]
        except ValueError:
            raise SystemExit(f"--crop {field} {page} {' '.join(box)}: the image page and x0 y0 x1 y1 are whole numbers")
        if page not in pages:
            raise SystemExit(f"--crop {field}: {a.deed} has image pages {sorted(pages)}, not {page}")
        if page not in opened:
            opened[page] = ctx.open_page(pages[page])
        im = opened[page]
        x0, y0, x1, y1 = box
        if not (0 <= x0 < x1 <= im.width and 0 <= y0 < y1 <= im.height):
            raise SystemExit(f"--crop {field} {page} {x0} {y0} {x1} {y1}: x0 < x1, y0 < y1 inside the page "
                             f"({im.width} x {im.height})")
        boxes.setdefault(field, []).append((page, box))
    missing = [f for f in FIELDS if filled[f] and f not in boxes]
    if missing:
        raise SystemExit(f"each field read keeps the crop it was read from: give --crop for {', '.join(missing)}")
    empty = [f for f in boxes if not filled[f]]
    if empty:
        raise SystemExit(f"--crop {', '.join(empty)}: that field is empty (no --cites or --plan given)")

    old = ctx.deed(a.deed) or {}
    reading = int(old.get("reading") or 0) + 1
    crops = {}
    written = []
    for field in FIELDS:
        for n, (page, box) in enumerate(boxes.get(field, []), start=1):
            rel = ctx.crop_rel(a.deed, field, n, reading)
            dest = ctx.crop_abs(rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(cut(opened[page], box))
            written.append(dest)
            crops.setdefault(field, []).append({"path": rel, "image_page": page, "box_px": box})
    # an earlier reading's crops go: the deed file keeps only the latest reading's boxes, and crops --check
    # fails on a crop no deed file names
    for field_crops in (old.get("crops") or {}).values():
        for cr in field_crops:
            p = ctx.crop_abs(cr["path"])
            if p not in written:
                p.unlink(missing_ok=True)
    d = {"deed": a.deed, "office": ident["office"], "instrument": a.instrument,
         "book": ident["book"], "page": ident["page"], "document": (a.document or "").strip() or None,
         "certificate": ident["certificate"] or ((a.certificate or "").strip() or None),
         "images": [{"store_path": r["store_path"], "sha256": r["sha256"], "image_page": int(r["image_page"])}
                    for r in rows],
         "reading": reading, "grantors": _names(a.grantor, "grantor"), "grantees": _names(a.grantee, "grantee"),
         "recorded": a.recorded, "cites": cites, "premises": a.premises, "plans": plans, "crops": crops,
         "reader": who, "note": (a.note or "").strip() or None}
    write_json(ctx.deed_path(a.deed), d)
    print(f"{a.deed} reading {reading}: {d['grantors']} to {d['grantees']}, recorded {d['recorded']}, "
          f"{len(cites)} cited, premises {a.premises}; {sum(len(v) for v in crops.values())} crops; read by {who}")
    return 0


# ---- commands: checking -------------------------------------------------------------------------
def cmd_check_deed(ctx: Ctx, a) -> int:
    who = actor("checker")
    d = ctx.deed(a.deed)
    if not d or not d.get("reading"):
        raise SystemExit(f"{a.deed} has not been read")
    if who == d.get("reader"):
        raise SystemExit(f"refused: {who} is {a.deed}'s reader. A different agent checks it")
    v = {"reading": d["reading"]} | {f: getattr(a, f) for f in FIELDS} | {
        "checker": who, "date": today(), "note": note_text(a.note)}
    p = ctx.deed_checks_path(a.deed)
    checks = read_json(p) or {"deed": a.deed, "verdicts": []}
    checks["verdicts"].append(v)
    write_json(p, checks)
    fails = [f for f in FIELDS if v[f] == "fail"]
    print(f"{a.deed} reading {d['reading']}: " + (f"fail on {', '.join(fails)}" if fails else "every field passes")
          + f", checked by {who}")
    return 0


def cmd_check_chain(ctx: Ctx, a) -> int:
    who = actor("checker")
    c = ctx.chain(a.lot)
    if not c.get("links"):
        raise SystemExit(f"{a.lot} has no links to check")
    if who in {c.get("walker"), c.get("lines_by")}:
        role = "walker" if who == c.get("walker") else "setter of the lines"
        raise SystemExit(f"refused: {who} is {a.lot}'s {role}. A different agent checks it")
    given = {"line_2014": a.line_2014, "line_1930": a.line_1930, "plan_lots": a.plan_lots}
    for field, val in given.items():
        named = bool(c.get(field))
        flag = "--" + field.replace("_", "-")
        if named and val is None:
            raise SystemExit(f"{a.lot} names a {field}: give {flag} pass|fail")
        if not named and val is not None:
            raise SystemExit(f"{a.lot} names no {field}, so {flag} is not given")
    v = {"links": a.links} | given | {"checker": who, "date": today(), "note": note_text(a.note)}
    p = ctx.chain_checks_path(a.lot)
    checks = read_json(p) or {"lot": a.lot, "verdicts": []}
    checks["verdicts"].append(v)
    write_json(p, checks)
    print(f"{a.lot}: " + ", ".join(f"{k} {v[k]}" for k in ("links", *LINES) if v[k] is not None)
          + f", checked by {who}")
    return 0


def area_lots(ctx: Ctx, area_id: str) -> list[str]:
    """Today's lots whose parcel (newest parcels) has its representative point in the area."""
    from shapely.geometry import shape

    fc = read_json(ctx.data / "areas" / "areas.geojson") or {"features": []}
    area = next((f for f in fc["features"] if (f.get("properties") or {}).get("id") == area_id), None)
    if area is None:
        raise SystemExit(f"no area {area_id!r} in {ctx.data / 'areas' / 'areas.geojson'}")
    g = shape(area["geometry"])
    city = [r for r in ctx.rows() if str(r.get("dataset", "")).startswith("city-")]
    fy = T._fiscal_year(city)
    row = T._newest(city, f"city-parcels-fy{fy}", ".geojson")
    try:
        parcels = T._read_geojson_wgs84(ctx.st().path(row))
    except StoreError as e:
        raise SystemExit(f"saved copy missing from the source store: {e}")
    lots = {(f.get("properties") or {}).get("ML") for f in parcels.get("features", [])
            if f.get("geometry") and g.contains(shape(f["geometry"]).representative_point())}
    return sorted(x for x in lots if x)


def chain_status(ctx: Ctx, lot: str) -> str:
    c = read_json(ctx.chain_path(lot))
    if c is None:
        return f"{lot}: not started"
    states = [deed_state(ctx, x["deed"]) for x in c.get("links") or []]
    n = {s: states.count(s) for s in ("unread", "unchecked", "counted", "failed")}
    end = (c.get("end") or {}).get("reason") or "walk not finished"
    vs = ctx.chain_verdicts(lot)
    if vs:
        last = vs[-1]
        verdict = ", ".join(f"{k} {last[k]}" for k in ("links", *LINES) if last.get(k) is not None)
        verdict += f" ({last.get('checker')}, {last.get('date')})"
    else:
        verdict = "unchecked"
    lines = [k for k in LINES if c.get(k)]
    return (f"{lot}: {len(states)} links, end {end}; deeds read {len(states) - n['unread']}, counted {n['counted']}, "
            f"failed {n['failed']}, unchecked {n['unchecked']}; lines {', '.join(lines) or 'none'}; "
            f"chain verdict: {verdict}")


def cmd_status(ctx: Ctx, a) -> int:
    if a.area:
        lots = area_lots(ctx, a.area)
        print(f"{a.area}: {len(lots)} of today's lots")
    else:
        lots = sorted(p.stem for p in (ctx.data / "chains").glob("*.json"))
        print(f"{len(lots)} chains of title")
    for lot in lots:
        print("  " + chain_status(ctx, lot))
    return 0


# ---- commands: validate and crops -----------------------------------------------------------------
def extra_keys(ctx: Ctx) -> list[str]:
    """Each key in data/deeds/, data/chains/ and their checks that docs/DATA.md does not list."""
    bad = []

    def over(where: str, obj, kind: str) -> None:
        if not isinstance(obj, dict):
            bad.append(f"{where}: not an object")
            return
        bad.extend(f"{where}: key {k!r} is not in docs/DATA.md" for k in sorted(set(obj) - KEYS[kind]))

    def each(where: str, items, kind: str) -> None:
        for i, x in enumerate(items if isinstance(items, list) else []):
            over(f"{where}[{i}]", x, kind)

    rel = lambda p: p.relative_to(ctx.data.parent).as_posix()  # noqa: E731
    for p in sorted((ctx.data / "deeds").glob("*.json")):
        d = read_json(p)
        if p.name == "eras.json":
            over(rel(p), d, "eras")
            each(f"{rel(p)} eras", (d or {}).get("eras"), "era")
            continue
        over(rel(p), d, "deed")
        if not isinstance(d, dict):
            continue
        each(f"{rel(p)} images", d.get("images"), "image")
        each(f"{rel(p)} cites", d.get("cites"), "cite")
        each(f"{rel(p)} plans", d.get("plans"), "plan")
        over(f"{rel(p)} crops", d.get("crops") or {}, "crops")
        for field, crops in (d.get("crops") or {}).items() if isinstance(d.get("crops"), dict) else []:
            each(f"{rel(p)} crops.{field}", crops, "crop")
    for p in sorted((ctx.data / "chains").glob("*.json")):
        c = read_json(p)
        over(rel(p), c, "chain")
        if not isinstance(c, dict):
            continue
        over(f"{rel(p)} start", c.get("start") or {}, "start")
        each(f"{rel(p)} links", c.get("links"), "link")
        over(f"{rel(p)} end", c.get("end") or {}, "end")
        for k in ("line_2014", "line_1930"):
            if c.get(k) is not None:
                over(f"{rel(p)} {k}", c[k], "line")
    for sub, top, verdict in (("deeds", "deed_check", "deed_verdict"), ("chains", "chain_check", "chain_verdict")):
        for p in sorted((ctx.data / "checks" / sub).glob("*.json")):
            c = read_json(p)
            over(rel(p), c, top)
            each(f"{rel(p)} verdicts", (c or {}).get("verdicts"), verdict)
    return bad


def cmd_validate(ctx: Ctx, a) -> int:
    bad = extra_keys(ctx)
    for line in bad:
        print(line)
    n = len(list((ctx.data / "deeds").glob("*.json"))) + len(list((ctx.data / "chains").glob("*.json")))
    print(f"{n} files in {ctx.data / 'deeds'} and {ctx.data / 'chains'} (and their checks): "
          f"{len(bad)} keys docs/DATA.md does not list")
    return 1 if bad else 0


def cmd_crops(ctx: Ctx, a) -> int:
    if not ctx.store.is_dir():
        print(f"skipped: no source store at {ctx.store}, so no deed crop can be cut again here")
        return 0
    rows = {r["store_path"]: r for r in ctx.rows()}
    opened: dict[str, object] = {}
    checked, written, bad, known = 0, 0, [], set()
    for p in sorted((ctx.data / "deeds").glob("*.json")):
        d = read_json(p) or {}
        if p.name == "eras.json" or not d.get("deed"):
            continue
        images = {int(i["image_page"]): i for i in d.get("images") or []}
        for field, crops in (d.get("crops") or {}).items():
            for cr in crops:
                rel = cr["path"]
                known.add(Path(rel).name)
                img = images.get(int(cr.get("image_page") or 0))
                row = rows.get((img or {}).get("store_path"))
                if img is None or row is None or row.get("sha256") != img.get("sha256"):
                    bad.append(f"{rel}: image page {cr.get('image_page')} of {d['deed']} has no manifest row "
                               f"with its sha256")
                    continue
                if row["store_path"] not in opened:
                    try:
                        opened[row["store_path"]] = ctx.open_page(row)
                    except SystemExit as e:
                        bad.append(f"{rel}: {e}")
                        continue
                fresh = cut(opened[row["store_path"]], cr["box_px"])
                dest = ctx.crop_abs(rel)
                checked += 1
                if a.check:
                    if not dest.is_file():
                        bad.append(f"{rel}: missing")
                    elif dest.read_bytes() != fresh:
                        bad.append(f"{rel}: differs from a fresh cut")
                elif not dest.is_file() or dest.read_bytes() != fresh:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(fresh)
                    written += 1
    d = ctx.crops_dir()
    for c in sorted(d.glob("*.png")) if d.is_dir() else []:
        if c.name not in known:
            bad.append(f"{c.relative_to(ctx.data.parent)}: no deed file names it, so it cannot be cut again")
    for line in bad:
        print(line)
    if a.check:
        print(f"{checked} deed crops cut again from {ctx.store}, {len(bad)} differ")
        return 1 if bad else 0
    print(f"{checked} deed crops cut, {written} written, {len(bad)} problems")
    return 1 if bad else 0


# ---- CLI ---------------------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", type=Path, default=None, help="data folder (default data/)")
    common.add_argument("--store", type=Path, default=None, help="source store (default from config/paths.json)")
    common.add_argument("--out", type=Path, default=None, help="folder for pictures (default the agent's scratch folder)")
    ap = argparse.ArgumentParser(prog="python -m landmap.deeds", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def cmd(name, func, help):
        s = sub.add_parser(name, parents=[common], help=help)
        s.set_defaults(func=func)
        return s

    s = cmd("start", cmd_start, "start a lot's chain of title from the newest property database")
    s.add_argument("lot")
    s.add_argument("--unit-deed", dest="unit_deed", help="a condominium: the unit deed opened from a unit's BookPage")

    s = cmd("link", cmd_link, "the next (older) link of the chain")
    s.add_argument("lot")
    s.add_argument("deed")
    s.add_argument("--found-by", dest="found_by", required=True, choices=D.FOUND_BY)
    s.add_argument("--from", dest="from_", default=None, help="the newer deed whose seller this link follows")
    s.add_argument("--searched", nargs="+", default=[], metavar="STORE_PATH", help="saved search pages that found it")
    s.add_argument("--note")

    s = cmd("end", cmd_end, "the walk stops")
    s.add_argument("lot")
    s.add_argument("--reason", required=True, choices=D.END_REASONS)
    s.add_argument("--note", required=True)
    s.add_argument("--searched", nargs="+", default=[], metavar="STORE_PATH")

    s = cmd("line", cmd_line, "the lot whose line a deed era may borrow")
    s.add_argument("lot")
    s.add_argument("--2014", dest="l2014", metavar="LOT", help="the FY2015 parcel's lot id")
    s.add_argument("--1930", dest="l1930", metavar="LOT", help="the traced 1930 atlas lot")
    s.add_argument("--plan", nargs=2, metavar=("DEED", "PLAN_LOT"), help="the traced lot on the plan the deed cites")
    s.add_argument("--note", help="why it is this chain's premises (--2014 and --1930)")

    s = cmd("view", cmd_view, "a page image with a pixel grid")
    s.add_argument("deed")
    s.add_argument("--page", type=int, default=1)
    s.add_argument("--box", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))
    s.add_argument("--size", type=int, default=P.PAGE_SIZE)

    s = cmd("read", cmd_read, "each field as the deed gives it, with the crop it was read from")
    s.add_argument("deed")
    s.add_argument("--instrument", required=True, choices=INSTRUMENTS)
    s.add_argument("--grantor", action="append", help="repeat for each grantor, in the deed's order")
    s.add_argument("--grantee", action="append", help="repeat for each grantee, in the deed's order")
    s.add_argument("--recorded", required=True, help="YYYY-MM-DD, from the registry's stamp")
    s.add_argument("--cites", action="append", metavar="rec:B/P|reg:B/P|cert:N")
    s.add_argument("--premises", required=True, choices=PREMISES)
    s.add_argument("--plan", nargs=2, action="append", metavar=("SHEET", "AS_WRITTEN"))
    s.add_argument("--document")
    s.add_argument("--certificate")
    s.add_argument("--note")
    s.add_argument("--crop", nargs=6, action="append", metavar=("FIELD", "PAGE", "X0", "Y0", "X1", "Y1"))

    s = cmd("check-deed", cmd_check_deed, "a verdict on each field of the deed's latest reading")
    s.add_argument("deed")
    for f in FIELDS:
        s.add_argument("--" + f.replace("_", "-"), dest=f, required=True, choices=PASS_FAIL)
    s.add_argument("--note", required=True)

    s = cmd("check-chain", cmd_check_chain, "a verdict on the chain's links and lines")
    s.add_argument("lot")
    s.add_argument("--links", required=True, choices=PASS_FAIL)
    for f in LINES:
        s.add_argument("--" + f.replace("_", "-"), dest=f, choices=PASS_FAIL)
    s.add_argument("--note", required=True)

    s = cmd("status", cmd_status, "per lot: links, end, deeds read, counted, failed, unchecked, verdicts")
    s.add_argument("--area")
    cmd("validate", cmd_validate, "exit 1 on any key docs/DATA.md does not list")
    s = cmd("crops", cmd_crops, "cut every deed crop again from the store")
    s.add_argument("--check", action="store_true", help="compare instead of writing; exit 1 on any difference")
    return ap


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    out = a.out or default_out().parent
    ctx = Ctx(data=(a.data or paths.DATA_DIR).resolve(), store=(a.store or paths.source_store()).resolve(),
              out=Path(out).expanduser().resolve())
    return a.func(ctx, a)


if __name__ == "__main__":
    sys.exit(main())
