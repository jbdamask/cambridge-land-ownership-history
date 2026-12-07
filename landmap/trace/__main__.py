"""Trace lot lines on placed atlas sheets, read the owners' names on them, and check both.

Spec 1 "How a name gets onto the map", steps 2 to 4. Lots are kept in sheet pixels and in WGS84 in
data/transcription/<era>/lots.geojson, every reading (earlier ones too) in
data/transcription/<era>/readings.jsonl, verdicts in data/checks/<era>.json, name crops in
data/transcription/<era>/crops/ (docs/DATA.md). Today's parcel lines are never read here.

A recorded plan (sheet id plan-<book>-<number>, era plans) is placed and traced like an atlas sheet, but
its lots are never read: a plan is not an owner source, so name stays null, and its check judges the
line only (docs/DATA.md "Recorded plans").

Tracing
  extract <era> --area <id> [--again]   candidate lots from the scan inside the area, by OpenCV
  page <lot> [<lot> ...]                picture of each lot over the scan, with a sheet-pixel grid
  page --era <era> [--area <id>]        pictures of every lot and name point, and an HTML index
  view <sheet> --box x0 y0 x1 y1        a box of a sheet with every lot drawn, for add and name-point
  keep <lot>                            a candidate is right as drawn: it becomes traced
  move-vertex <lot> <i> <px> <py>       move vertex i (as numbered on the page) to a sheet pixel
  insert-vertex <lot> <i> <px> <py>     add a vertex after vertex i
  drop-vertex <lot> <i>                 remove vertex i
  delete <lot>                          not a lot: remove it
  add <sheet> <px,py> <px,py> ...       a lot traced by hand
Reading
  name <lot> '<as spelled>' --box x0 y0 x1 y1   the name, and the box of the sheet it is read from
  name <lot> '<as spelled>' --box x0 y0 x1 y1 --key <key sheet> --key-box x0 y0 x1 y1
                                        an atlas that prints owners in a key list (1900): the name as the
                                        key page's row spells it; --box is the lot's printed house number
                                        and area on the plate, --key-box the matching row on the key page
  no-name <lot> [--possible-tie <lot>]  the sheet writes no name on this lot (with --possible-tie: a mark
                                        that may tie it to that lot is drawn, but its check failed)
  tie <lot> --with <named lot> --box x0 y0 x1 y1   a tie mark (a Z or a two-way arrow across the line)
                                        holds this lot with a named lot: it takes that lot's name
  name-point <sheet> <px,py> '<as spelled>' --box x0 y0 x1 y1   a name with no drawn boundary
Checking
  check <lot> --name pass|fail [--line pass|fail] --note '...'   a verdict on the lot's latest reading
  check <plan lot> --line pass|fail --note '...'   a recorded plan's lot: the line only, no reading
  area-done <era> <area>                every lot in the area passed: record the area as done
  status [--edition <era>]              counts per edition, and for recorded plans (era plans)
  crops [--check]                       cut every crop again from the store, earlier readings' crops
                                        included (boxes from readings.jsonl); --check compares
  re-place <era> [--sheet S] [--check]  after a sheet is placed again (georef fit, panels): every lot's
                                        and name point's map geometry from its sheet pixels again

The tracer and reader are BEADS_ACTOR on keep, the vertex commands, add, name, no-name, tie
and name-point; the checker is BEADS_ACTOR on check, and is refused when it is the lot's tracer or reader.
Every command takes --data DIR (default data/) and --store DIR (default the source store); pictures go
to --out DIR (default the agent's scratch folder).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon, shape

from landmap import paths
from landmap.georef import fit as F
from landmap.georef.__main__ import Ctx as GeorefCtx
from landmap.georef.__main__ import default_out, open_image, read_json, write_json
from landmap.trace import extract as X
from landmap.trace import page as P

PASS_FAIL = ("pass", "fail")
PLANS = "plans"  # the era of every recorded plan (docs/DATA.md "Recorded plans")
LOT_PROPS = ("kind", "lot", "sheet", "status", "polygon_px", "reading", "name", "crop", "crop_box_px", "held_with",
             "tracer", "reader")
POINT_PROPS = ("kind", "id", "sheet", "point_px", "reading", "name", "crop", "crop_box_px", "reader")
RE_PLACE_TOL_M = 0.05  # re-place: a vertex this far from where the placement puts it has moved (WGS84 rounding is ~1 cm)
SAME_LOT_IOU = 0.5  # extract --again skips a candidate overlapping a lot already there this much


class Ctx(GeorefCtx):
    # ---- files ------------------------------------------------------------------------
    def era_dir(self, era: str) -> Path:
        return self.data / "transcription" / era

    def lots_path(self, era: str) -> Path:
        return self.era_dir(era) / "lots.geojson"

    def checks_path(self, era: str) -> Path:
        return self.data / "checks" / f"{era}.json"

    def readings_path(self, era: str) -> Path:
        return self.era_dir(era) / "readings.jsonl"

    def load_readings(self, era: str) -> list[dict]:
        p = self.readings_path(era)
        if not p.is_file():
            return []
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

    def append_reading(self, era: str, p: dict, item: str) -> None:
        """Every reading, earlier ones included, kept with its name and crop box (docs/DATA.md
        "Readings"): lots.geojson holds only the latest."""
        row = {"lot": item, "sheet": p["sheet"], "reading": p["reading"], "name": p["name"], "crop": p["crop"],
               "crop_box_px": p["crop_box_px"], "reader": p["reader"], "date": today()}
        if p.get("kind") == "lot":  # a name point is never tied: it has no line for a mark to cross
            row["held_with"] = p.get("held_with")
        if p.get("key"):  # a name read from the key list: its row's crop on the key page
            row["key"] = p["key"]
        path = self.readings_path(era)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def crop_rel(self, era: str, item: str, reading: int, suffix: str = "") -> str:
        """The crop's path as stored in lots.geojson: relative to the repo root (the data folder's
        parent), as docs/DATA.md "Paths" asks. A key-page row's crop has the suffix -key."""
        return f"{self.data.name}/transcription/{era}/crops/{item}-r{reading}{suffix}.png"

    def crop_abs(self, rel: str) -> Path:
        return self.data.parent / rel

    def load_lots(self, era: str) -> dict:
        return read_json(self.lots_path(era)) or {"type": "FeatureCollection", "features": []}

    def save_lots(self, era: str, fc: dict) -> None:
        fc["features"].sort(key=P.item_id)
        write_json(self.lots_path(era), fc)

    def load_checks(self, era: str) -> dict:
        return read_json(self.checks_path(era)) or {"era": era, "verdicts": [], "areas_done": []}

    def save_checks(self, era: str, checks: dict) -> None:
        write_json(self.checks_path(era), checks)

    def eras_with_transcription(self) -> list[str]:
        d = self.data / "transcription"
        return sorted(p.name for p in d.iterdir() if (p / "lots.geojson").is_file()) if d.is_dir() else []

    # ---- sheets and areas ---------------------------------------------------------------
    def placement(self, sheet: str) -> dict:
        placed = read_json(self.placement_path(sheet))
        if not placed or not placed.get("transform"):
            raise SystemExit(f"{sheet} is not placed: no {self.placement_path(sheet)}; place it with landmap.georef")
        row = self.sheet_row(sheet)
        if row["sha256"] != placed["image"]["sha256"]:
            raise SystemExit(f"{sheet} was placed on the copy {placed['image']['sha256'][:12]}, but the manifest's "
                             f"copy is {row['sha256'][:12]}; place it again first")
        return placed

    def fit(self, sheet: str) -> F.Fit:
        return F.from_json(self.placement(sheet))

    def placed_sheets(self, era: str) -> list[str]:
        d = self.data / "sheets" / era
        if not d.is_dir():
            return []
        out = []
        for p in sorted(d.glob("*.json")):
            placed = read_json(p) or {}
            if placed.get("transform") and placed.get("footprint"):
                out.append(placed["sheet"])
        return out

    def area(self, area_id: str) -> dict:
        fc = read_json(self.data / "areas" / "areas.geojson") or {"features": []}
        for f in fc.get("features", []):
            if (f.get("properties") or {}).get("id") == area_id:
                return f
        known = ", ".join((f.get("properties") or {}).get("id", "?") for f in fc.get("features", []))
        raise SystemExit(f"no area {area_id!r} in {self.data / 'areas' / 'areas.geojson'}"
                         + (f"; areas: {known}" if known else ""))


# ---- small helpers --------------------------------------------------------------------------
def actor(role: str) -> str:
    who = os.environ.get("BEADS_ACTOR", "").strip()
    if not who:
        raise SystemExit(f"set BEADS_ACTOR to your agent name: it is recorded as the {role}")
    return who


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def sheet_of(item: str) -> str:
    """Lot ids are <sheet>-<serial>, name point ids <sheet>-n<serial>."""
    if not re.fullmatch(r".+-n?\d{4}", item):
        raise SystemExit(f"{item!r} is not a lot id (<sheet>-0001) or a name point id (<sheet>-n0001)")
    return item.rsplit("-", 1)[0]


def find(ctx: Ctx, item: str) -> tuple[str, dict, dict]:
    era = ctx.era_of(sheet_of(item))
    fc = ctx.load_lots(era)
    for f in fc["features"]:
        if P.item_id(f) == item:
            return era, fc, f
    raise SystemExit(f"no lot or name point {item} in {ctx.lots_path(era)}")


def _num(v: float):
    v = float(v)
    return int(v) if v.is_integer() else round(v, 2)


def parse_xy(text: str) -> list:
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", text)
    if not m:
        raise SystemExit(f"{text!r} is not px,py")
    return [_num(m.group(1)), _num(m.group(2))]


def image_size(ctx: Ctx, sheet: str) -> tuple[int, int]:
    img = ctx.placement(sheet)["image"]
    return int(img["width"]), int(img["height"])


def check_ring(ctx: Ctx, sheet: str, ring: list) -> list:
    """A closed, valid ring inside the sheet, or SystemExit."""
    pts = [[_num(x), _num(y)] for x, y in ring]
    if pts[0] != pts[-1]:
        pts.append(list(pts[0]))
    if len({tuple(p) for p in pts}) < 3:
        raise SystemExit("a lot needs at least 3 distinct corners")
    w, h = image_size(ctx, sheet)
    for x, y in pts:
        if not (0 <= x <= w and 0 <= y <= h):
            raise SystemExit(f"{x},{y} is outside the sheet ({w} x {h} pixels)")
    poly = Polygon(pts)
    if not poly.is_valid or poly.area <= 0:
        raise SystemExit("that outline crosses itself; give the corners in order around the lot")
    return pts


def check_box(ctx: Ctx, sheet: str, box: list[int]) -> list[int]:
    x0, y0, x1, y1 = box
    w, h = image_size(ctx, sheet)
    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
        raise SystemExit(f"--box {x0} {y0} {x1} {y1} must have x0 < x1, y0 < y1 inside the sheet ({w} x {h})")
    return [int(x0), int(y0), int(x1), int(y1)]


def lot_feature(ctx: Ctx, sheet: str, lot: str, ring: list, status: str, tracer: str | None) -> dict:
    props = {"kind": "lot", "lot": lot, "sheet": sheet, "status": status, "polygon_px": ring, "reading": 0,
             "name": None, "crop": None, "crop_box_px": None, "held_with": None, "tracer": tracer,
             "reader": None}
    return {"type": "Feature", "properties": props, "geometry": X.ring_px_to_wgs84(ctx.fit(sheet), ring)}


def set_ring(ctx: Ctx, f: dict, ring: list, who: str) -> None:
    p = f["properties"]
    p["polygon_px"] = check_ring(ctx, p["sheet"], ring)
    p["status"] = "traced"
    p["tracer"] = who
    f["geometry"] = X.ring_px_to_wgs84(ctx.fit(p["sheet"]), p["polygon_px"])
    f["properties"] = {k: p.get(k) for k in LOT_PROPS} | ({"key": p["key"]} if p.get("key") else {})


def next_serial(ctx: Ctx, era: str, sheet: str, point: bool = False) -> int:
    """One more than any serial this sheet has used: in lots.geojson, in verdicts and in crop names,
    so the id of a lot that was read or checked is never given to a second lot, even after the first
    was deleted. A deleted lot never read leaves no trace, and its id can come back."""
    pat = re.compile(re.escape(sheet) + (r"-n(\d{4})" if point else r"-(\d{4})") + r"(?:-r\d+(?:-key)?\.png)?$")
    used = [P.item_id(f) for f in ctx.load_lots(era)["features"]]
    used += [v.get("lot", "") for v in ctx.load_checks(era)["verdicts"]]
    used += [r.get("lot", "") for r in ctx.load_readings(era)]
    crops = ctx.era_dir(era) / "crops"
    if crops.is_dir():
        used += [p.name for p in crops.glob("*.png")]
    nums = [int(m.group(1)) for u in used if (m := pat.match(u))]
    return max(nums, default=0) + 1


def latest_verdict(checks: dict, item: str, reading: int) -> dict | None:
    hits = [v for v in checks["verdicts"] if v.get("lot") == item and v.get("reading") == reading]
    return hits[-1] if hits else None


def passed(f: dict, v: dict | None, era: str) -> bool:
    if not v:
        return False
    if era == PLANS:  # a plan lot's verdict judges the line only; its name is null
        return v.get("line") == "pass"
    if v.get("name") != "pass":
        return False
    return f["properties"]["kind"] != "lot" or v.get("line") == "pass"


def refuse_plan_reading(era: str, what: str) -> None:
    if era == PLANS:
        raise SystemExit(f"refused: {what} is on a recorded plan, which is not an owner source, so its lots are "
                         f"never read and their name stays null (docs/DATA.md \"Recorded plans\"). Check a plan "
                         f"lot's line with: check <lot> --line pass|fail --note '...'")


def refuse_if_passed(ctx: Ctx, era: str, f: dict) -> None:
    p = f["properties"]
    v = latest_verdict(ctx.load_checks(era), P.item_id(f), p.get("reading", 0))
    if v and v.get("line") == "pass":
        raise SystemExit(f"{P.item_id(f)}'s line passed its check on reading {p['reading']} "
                         f"({v['checker']}, {v['date']}). A checker who finds it wrong records a fail first: "
                         f"check {P.item_id(f)} --name ... --line fail --note '...'")


# ---- crops ------------------------------------------------------------------------------------
class Sheets:
    """Opened scans, one per sheet, so many pictures and crops decode each scan once."""

    def __init__(self, ctx: Ctx):
        self.ctx = ctx
        self.open: dict[str, object] = {}

    def get(self, sheet: str):
        if sheet not in self.open:
            im = open_image(self.ctx.sheet_path(sheet))
            im.load()
            self.open[sheet] = im
        return self.open[sheet]


def cut(im, box: list[int]) -> bytes:
    """The crop's PNG bytes: full resolution, no scaling, RGB, no metadata, fixed compression, so the
    same box of the same scan always gives the same bytes."""
    buf = io.BytesIO()
    im.crop(tuple(box)).convert("RGB").save(buf, format="PNG", compress_level=6)
    return buf.getvalue()


def write_crop(ctx: Ctx, sheets: Sheets, era: str, sheet: str, item: str, reading: int, box: list[int],
               suffix: str = "") -> str:
    rel = ctx.crop_rel(era, item, reading, suffix)
    dest = ctx.crop_abs(rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(cut(sheets.get(sheet), box))
    return rel


# ---- commands: tracing --------------------------------------------------------------------------
def cmd_extract(ctx: Ctx, a) -> int:
    area = ctx.area(a.area)
    area_geom = shape(area["geometry"])
    p = X.Params(**{k: v for k, v in vars(a).items() if k in X.Params.__dataclass_fields__ and v is not None})
    sheets = [s for s in ctx.placed_sheets(a.era) if shape(ctx.placement(s)["footprint"]).intersects(area_geom)]
    if not sheets:
        raise SystemExit(f"no placed sheet of era {a.era} covers area {a.area}; place them with landmap.georef")
    fc = ctx.load_lots(a.era)
    who_ran = []
    total = 0
    for sheet in sheets:
        placed = ctx.placement(sheet)
        fitted = F.from_json(placed)
        neat = Polygon(placed["neatline_px"]) if len(placed.get("neatline_px") or []) >= 4 else None
        apx = X.wgs84_to_px(fitted, area["geometry"])
        if neat is not None:
            apx = apx.intersection(neat)
        if apx.is_empty:
            continue
        here = [f for f in fc["features"] if f["properties"]["sheet"] == sheet and f["properties"]["kind"] == "lot"
                and apx.contains(Polygon(f["properties"]["polygon_px"]).representative_point())]
        if here and not a.again:
            raise SystemExit(f"{sheet} already has {len(here)} lots in {a.area}. To look for more, run extract "
                             f"again with --again: it adds only candidates that overlap none of them (a candidate "
                             f"you deleted can come back)")
        c = apx.centroid
        mpp = X.meters_per_pixel(fitted, c.x, c.y)
        w, h = int(placed["image"]["width"]), int(placed["image"]["height"])
        box = X.window(apx, neat, w, h, mpp, p)
        if box is None:
            continue
        im = open_image(ctx.sheet_path(sheet))
        rgb = np.asarray(im.crop(box).convert("RGB"))
        im.close()
        rings = X.candidates(rgb, (box[0], box[1]), apx, neat, mpp, p)
        old = [Polygon(f["properties"]["polygon_px"]) for f in here]
        serial = next_serial(ctx, a.era, sheet)
        added = 0
        for ring in rings:
            q = Polygon(ring)
            if any(q.intersection(o).area / q.union(o).area > SAME_LOT_IOU for o in old):
                continue
            lot = f"{sheet}-{serial:04d}"
            serial += 1
            fc["features"].append(lot_feature(ctx, sheet, lot, [[int(x), int(y)] for x, y in ring], "candidate", None))
            added += 1
        total += added
        who_ran.append(f"{sheet}: {added} candidates ({mpp:.3f} m per pixel, window {box})")
    ctx.save_lots(a.era, fc)
    for line in who_ran:
        print(line)
    print(f"{total} candidates added to {ctx.lots_path(a.era)}; look at each with: page --era {a.era} --area {a.area}")
    return 0


def items_for(ctx: Ctx, era: str, area_id: str | None) -> list[dict]:
    feats = ctx.load_lots(era)["features"]
    if area_id:
        g = shape(ctx.area(area_id)["geometry"])
        feats = [f for f in feats if g.contains(shape(f["geometry"]).representative_point())]
    return feats


def cmd_page(ctx: Ctx, a) -> int:
    if bool(a.lots) == bool(a.era):
        raise SystemExit("give lot ids, or --era (and optionally --area), not both")
    sheets = Sheets(ctx)
    if a.lots:
        for item in a.lots:
            era, fc, f = find(ctx, item)
            out = render_item(ctx, sheets, era, fc, f, a.size)
            print(out)
        return 0
    feats = items_for(ctx, a.era, a.area)
    if a.status:
        feats = [f for f in feats if f["properties"].get("status", "name_point") == a.status]
    fc = ctx.load_lots(a.era)
    checks = ctx.load_checks(a.era)
    rows = []
    for f in feats:
        png = render_item(ctx, sheets, a.era, fc, f, a.size)
        p = f["properties"]
        v = latest_verdict(checks, P.item_id(f), p.get("reading", 0))
        rows.append({"id": P.item_id(f), "text": P.describe(f, v), "png": png, "crop": p.get("crop"),
                     "key_crop": (p.get("key") or {}).get("crop")})
    title = f"Tracing page: era {a.era}" + (f", area {a.area}" if a.area else "")
    index = P.write_index(ctx.out / "trace" / a.era, title, rows, ctx.data.parent)
    print(f"{len(rows)} pictures; index: {index}")
    return 0


def render_item(ctx: Ctx, sheets: Sheets, era: str, fc: dict, f: dict, size: int) -> Path:
    p = f["properties"]
    im = sheets.get(p["sheet"])
    box = P.lot_box(f, im.width, im.height)
    same = [g for g in fc["features"] if g["properties"]["sheet"] == p["sheet"]]
    out = ctx.out / "trace" / era / f"{P.item_id(f)}.png"
    return P.render(im, box, same, P.item_id(f), out, size, title=P.describe(f, None))


def cmd_view(ctx: Ctx, a) -> int:
    era = ctx.era_of(a.sheet)
    sheets = Sheets(ctx)
    im = sheets.get(a.sheet)
    x0, y0, x1, y1 = check_box(ctx, a.sheet, a.box)
    same = [g for g in ctx.load_lots(era)["features"] if g["properties"]["sheet"] == a.sheet]
    out = ctx.out / "trace" / era / f"{a.sheet}_{x0}_{y0}_{x1}_{y1}.png"
    print(P.render(im, (x0, y0, x1, y1), same, None, out, a.size, title=f"{a.sheet} x {x0}-{x1} y {y0}-{y1}"))
    return 0


def cmd_keep(ctx: Ctx, a) -> int:
    who = actor("tracer")
    era, fc, f = find(ctx, a.lot)
    p = f["properties"]
    if p["kind"] != "lot":
        raise SystemExit(f"{a.lot} is a name point, not a lot")
    if p["status"] == "traced":
        print(f"{a.lot} is already traced (by {p['tracer']})")
        return 0
    p["status"], p["tracer"] = "traced", who
    ctx.save_lots(era, fc)
    print(f"kept {a.lot}: traced by {who}")
    return 0


def _vertex_cmd(ctx: Ctx, a, op: str) -> int:
    who = actor("tracer")
    era, fc, f = find(ctx, a.lot)
    p = f["properties"]
    if p["kind"] != "lot":
        raise SystemExit(f"{a.lot} is a name point; it has no vertices")
    refuse_if_passed(ctx, era, f)
    ring = [list(v) for v in p["polygon_px"][:-1]]
    n = len(ring)
    if not 0 <= a.i < n:
        raise SystemExit(f"{a.lot} has vertices 0 to {n - 1}")
    if op == "move":
        ring[a.i] = [a.px, a.py]
    elif op == "insert":
        ring.insert(a.i + 1, [a.px, a.py])
    else:
        if n <= 3:
            raise SystemExit("a lot needs at least 3 corners; delete it instead")
        ring.pop(a.i)
    set_ring(ctx, f, ring + [ring[0]], who)
    ctx.save_lots(era, fc)
    print(f"{a.lot}: {len(ring)} vertices, traced by {who}")
    for i, (x, y) in enumerate(ring):
        print(f"  {i}: {x:g},{y:g}")
    return 0


def cmd_move_vertex(ctx: Ctx, a) -> int:
    return _vertex_cmd(ctx, a, "move")


def cmd_insert_vertex(ctx: Ctx, a) -> int:
    return _vertex_cmd(ctx, a, "insert")


def cmd_drop_vertex(ctx: Ctx, a) -> int:
    return _vertex_cmd(ctx, a, "drop")


def cmd_delete(ctx: Ctx, a) -> int:
    era, fc, f = find(ctx, a.lot)
    fc["features"] = [g for g in fc["features"] if P.item_id(g) != a.lot]
    ctx.save_lots(era, fc)
    print(f"deleted {a.lot}" + ("" if f["properties"].get("reading") else
                                "; it was never read, so its id may be given to the next lot added"))
    return 0


def cmd_add(ctx: Ctx, a) -> int:
    who = actor("tracer")
    era = ctx.era_of(a.sheet)
    ring = check_ring(ctx, a.sheet, [parse_xy(t) for t in a.corners])
    fc = ctx.load_lots(era)
    lot = f"{a.sheet}-{next_serial(ctx, era, a.sheet):04d}"
    fc["features"].append(lot_feature(ctx, a.sheet, lot, ring, "traced", who))
    ctx.save_lots(era, fc)
    print(f"added {lot}, traced by {who}")
    return 0


# ---- commands: reading ------------------------------------------------------------------------
UNREAD = "[?]"  # one letter that cannot be read (docs/DATA.md "Names as printed")
UNCOUNTED = "[...]"  # a run of letters hidden by drawn lines whose number the image cannot settle


def _spelled(text: str) -> str:
    s = text.strip()
    if not s:
        raise SystemExit("the name is empty; for a lot with no name on the sheet use no-name")
    bracketed = r"\[[^\[\]]*\]"
    rest = re.sub(bracketed, "", s)
    if any(m not in (UNREAD, UNCOUNTED) for m in re.findall(bracketed, s)) or "[" in rest or "]" in rest:
        raise SystemExit(f"{s!r}: the only marks in square brackets are {UNREAD} for one letter that cannot be "
                         f"read and {UNCOUNTED} for a run of hidden letters that cannot be counted")
    if re.search(r"\[(\?|\.\.\.)\]\[\.\.\.\]|\[\.\.\.\]\[(\?|\.\.\.)\]", s):
        raise SystemExit(f"{s!r}: {UNCOUNTED} already stands for the whole hidden run; write no {UNREAD} or "
                         f"second {UNCOUNTED} beside it")
    return s


def key_sheet(ctx: Ctx, era: str, sheet: str) -> str:
    """A key page of the lot's own edition: editions.json lists it with kind key (docs/DATA.md
    "Transcription", a name read from a key list)."""
    listed = ctx.listed_sheet(sheet)
    if not listed or listed[1].get("kind") != "key":
        raise SystemExit(f"--key {sheet} is not a key page: editions.json lists no sheet {sheet!r} with kind key")
    if str(listed[0]["era"]) != era:
        raise SystemExit(f"--key {sheet} is a key page of the {listed[0]['era']} edition; the lot is in era {era}")
    return sheet


def check_key_box(sheets: Sheets, sheet: str, box: list[int]) -> list[int]:
    """A key page is never placed, so its box is checked against the saved scan's own size."""
    im = sheets.get(sheet)
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= im.width and 0 <= y0 < y1 <= im.height):
        raise SystemExit(f"--key-box {x0} {y0} {x1} {y1} must have x0 < x1, y0 < y1 inside {sheet} "
                         f"({im.width} x {im.height})")
    return [int(x0), int(y0), int(x1), int(y1)]


def cmd_name(ctx: Ctx, a) -> int:
    who = actor("reader")
    era, fc, f = find(ctx, a.lot)
    refuse_plan_reading(era, a.lot)
    p = f["properties"]
    if p["kind"] == "lot" and p["status"] != "traced":
        raise SystemExit(f"{a.lot} is still a candidate; keep or correct it before reading its name")
    if (a.key is None) != (a.key_box is None):
        raise SystemExit("--key and --key-box go together: the key page and the box of the row the name is read from")
    sheets = Sheets(ctx)
    box = check_box(ctx, p["sheet"], a.box)
    key = None
    if a.key is not None:
        if p["kind"] != "lot":
            raise SystemExit(f"{a.lot} is a name point: its name is written on the plate, so it is not read "
                             f"from a key page")
        key = {"sheet": key_sheet(ctx, era, a.key), "crop": None,
               "crop_box_px": check_key_box(sheets, a.key, a.key_box)}
    p["reading"] = int(p.get("reading") or 0) + 1
    p["name"] = _spelled(a.spelled)
    p["crop_box_px"] = box
    if p["kind"] == "lot":
        p["held_with"] = None
    p["crop"] = write_crop(ctx, sheets, era, p["sheet"], a.lot, p["reading"], box)
    p["reader"] = who
    p.pop("key", None)
    if key:
        key["crop"] = write_crop(ctx, sheets, era, key["sheet"], a.lot, p["reading"], key["crop_box_px"], "-key")
        p["key"] = key
    ctx.append_reading(era, p, a.lot)
    ctx.save_lots(era, fc)
    print(f"{a.lot} reading {p['reading']}: {p['name']!r}, read by {who}; crop {p['crop']}"
          + (f"; key row {key['crop']} on {key['sheet']}" if key else ""))
    return 0


def cmd_no_name(ctx: Ctx, a) -> int:
    who = actor("reader")
    era, fc, f = find(ctx, a.lot)
    refuse_plan_reading(era, a.lot)
    p = f["properties"]
    if p["kind"] != "lot":
        raise SystemExit(f"{a.lot} is a name point: it exists because a name is written there")
    if p["status"] != "traced":
        raise SystemExit(f"{a.lot} is still a candidate; keep or correct it first")
    tie = a.possible_tie
    if tie:
        other = neighbor(ctx, p, a.lot, tie, "--possible-tie")
        if other.get("held_with"):
            raise SystemExit(f"--possible-tie {tie} takes its name from a tie mark to {other['held_with']}; name "
                             f"the lot whose name is written")
    p["reading"] = int(p.get("reading") or 0) + 1
    p["name"], p["crop"], p["crop_box_px"], p["held_with"], p["reader"] = None, None, None, tie, who
    p.pop("key", None)
    ctx.append_reading(era, p, a.lot)
    ctx.save_lots(era, fc)
    print(f"{a.lot} reading {p['reading']}: no name on the sheet, read by {who}"
          + (f"; a mark that may tie it to {tie} is noted, not confirmed" if tie else ""))
    return 0


def neighbor(ctx: Ctx, p: dict, lot: str, other: str, flag: str) -> dict:
    """The properties of the lot a tie mark joins `lot` to: another lot of the same sheet."""
    if other == lot:
        raise SystemExit(f"{flag} names the other lot, the one whose name is written")
    _, _, g = find(ctx, other)
    q = g["properties"]
    if q["kind"] != "lot" or q["sheet"] != p["sheet"]:
        raise SystemExit(f"{flag} {other}: not a lot on {p['sheet']}; a tie mark joins two lots of one sheet")
    return q


def cmd_tie(ctx: Ctx, a) -> int:
    """A tie mark (a Z across a lot line, or a two-way arrow across it) prints that two lots are held
    together: the lot takes its named neighbor's name as spelled, with a crop that shows the mark and the
    name (docs/DATA.md "Tie marks")."""
    who = actor("reader")
    era, fc, f = find(ctx, a.lot)
    refuse_plan_reading(era, a.lot)
    p = f["properties"]
    if p["kind"] != "lot":
        raise SystemExit(f"{a.lot} is a name point: it has no line for a tie mark to cross")
    if p["status"] != "traced":
        raise SystemExit(f"{a.lot} is still a candidate; keep or correct it first")
    q = neighbor(ctx, p, a.lot, a.held_with, "--with")
    if q.get("name") is None:
        raise SystemExit(f"--with {a.held_with} has no name read: read its name first")
    if q.get("held_with"):
        raise SystemExit(f"--with {a.held_with} takes its name from a tie mark to {q['held_with']}; tie {a.lot} "
                         f"to the lot whose name is written")
    box = check_box(ctx, p["sheet"], a.box)
    x0, y0, x1, y1 = box
    frame = Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    for lot, ring in ((a.lot, p["polygon_px"]), (a.held_with, q["polygon_px"])):
        if not frame.intersects(Polygon(ring)):
            raise SystemExit(f"--box misses {lot}: the crop must show the mark and the named lot's name")
    p["reading"] = int(p.get("reading") or 0) + 1
    p["name"], p["held_with"], p["crop_box_px"] = q["name"], a.held_with, box
    p["crop"] = write_crop(ctx, Sheets(ctx), era, p["sheet"], a.lot, p["reading"], box)
    p["reader"] = who
    p.pop("key", None)  # the name comes through the mark, from the crop that shows it, not from a key row
    ctx.append_reading(era, p, a.lot)
    ctx.save_lots(era, fc)
    print(f"{a.lot} reading {p['reading']}: held with {a.held_with}, {p['name']!r} (tie mark on the sheet), "
          f"read by {who}; crop {p['crop']}")
    return 0


def cmd_name_point(ctx: Ctx, a) -> int:
    who = actor("reader")
    era = ctx.era_of(a.sheet)
    refuse_plan_reading(era, a.sheet)
    px, py = parse_xy(a.point)
    w, h = image_size(ctx, a.sheet)
    if not (0 <= px <= w and 0 <= py <= h):
        raise SystemExit(f"{px},{py} is outside the sheet ({w} x {h} pixels)")
    box = check_box(ctx, a.sheet, a.box)
    fc = ctx.load_lots(era)
    item = f"{a.sheet}-n{next_serial(ctx, era, a.sheet, point=True):04d}"
    props = {"kind": "name_point", "id": item, "sheet": a.sheet, "point_px": [px, py], "reading": 1,
             "name": _spelled(a.spelled), "crop": write_crop(ctx, Sheets(ctx), era, a.sheet, item, 1, box),
             "crop_box_px": box, "reader": who}
    fc["features"].append({"type": "Feature", "properties": props,
                           "geometry": X.point_px_to_wgs84(ctx.fit(a.sheet), px, py)})
    ctx.append_reading(era, props, item)
    ctx.save_lots(era, fc)
    print(f"added name point {item}: {props['name']!r}, read by {who}; crop {props['crop']}")
    return 0


# ---- commands: checking -------------------------------------------------------------------------
def cmd_check(ctx: Ctx, a) -> int:
    who = actor("checker")
    era, fc, f = find(ctx, a.lot)
    p = f["properties"]
    is_lot = p["kind"] == "lot"
    if is_lot and p["status"] != "traced":
        raise SystemExit(f"{a.lot} is a candidate; only traced lots are checked")
    if era == PLANS:
        # a recorded plan's lot is never read: the verdict judges its line, on reading 0, with name null
        if a.name is not None:
            raise SystemExit(f"{a.lot} is on a recorded plan: it has no name to check. Give --line only")
        if a.line is None:
            raise SystemExit("a plan lot's check needs --line pass|fail")
    else:
        if a.name is None:
            raise SystemExit("--name pass|fail is needed: it judges the name as read")
        if not p.get("reading"):
            raise SystemExit(f"{a.lot} has not been read yet (name or no-name first)")
        if is_lot and a.line is None:
            raise SystemExit("a lot's check needs --line pass|fail as well as --name")
        if not is_lot and a.line is not None:
            raise SystemExit("a name point has no line; give --name only")
    if who in {p.get("tracer"), p.get("reader")}:
        role = "tracer" if who == p.get("tracer") else "reader"
        raise SystemExit(f"refused: {who} is {a.lot}'s {role}. A different agent checks it")
    if not a.note.strip():
        raise SystemExit("--note says what was compared")
    checks = ctx.load_checks(era)
    reading = int(p.get("reading") or 0)
    v = {"lot": a.lot, "reading": reading, "name": a.name, "line": a.line if is_lot else None,
         "checker": who, "date": today(), "note": a.note.strip()}
    checks["verdicts"].append(v)
    ctx.save_checks(era, checks)
    said = [f"name {a.name}"] if a.name is not None else []
    said += [f"line {a.line}"] if is_lot else []
    print(f"{a.lot} reading {reading}: {', '.join(said)}, checked by {who}")
    return 0


def cmd_area_done(ctx: Ctx, a) -> int:
    era = a.era
    if era == PLANS:
        raise SystemExit("refused: recorded plans have no areas done; data/checks/plans.json keeps areas_done "
                         "empty (docs/DATA.md \"Checks\")")
    feats = items_for(ctx, era, a.area)
    if not feats:
        raise SystemExit(f"no lots traced in {a.area} in era {era}; run extract first")
    checks = ctx.load_checks(era)
    problems = []
    for f in feats:
        p = f["properties"]
        item = P.item_id(f)
        if p.get("status") == "candidate":
            problems.append(f"{item}: candidate not yet kept, corrected or deleted")
        elif not p.get("reading"):
            problems.append(f"{item}: not read")
        else:
            v = latest_verdict(checks, item, p["reading"])
            if v is None:
                problems.append(f"{item}: reading {p['reading']} not checked")
            elif not passed(f, v, era):
                problems.append(f"{item}: reading {p['reading']} failed its check (name {v['name']}, line {v['line']})")
    if problems:
        print(f"refused: {len(problems)} of {len(feats)} in {a.area} are not done:", file=sys.stderr)
        for line in problems:
            print(f"  {line}", file=sys.stderr)
        return 1
    if a.area not in checks["areas_done"]:
        checks["areas_done"].append(a.area)
    ctx.save_checks(era, checks)
    print(f"{a.area} done in era {era}: {len(feats)} lots and name points passed")
    return 0


def counts(ctx: Ctx, era: str) -> dict:
    feats = ctx.load_lots(era)["features"]
    checks = ctx.load_checks(era)
    plan = era == PLANS  # a plan lot is never read: it is checked on reading 0, and has no name to count
    read = () if plan else ("named", "no-name", "name points")
    c = dict.fromkeys(("untraced candidates", "traced", *read, "checked", "failed", "unchecked"), 0)
    for f in feats:
        p = f["properties"]
        if p["kind"] == "lot":
            if p["status"] == "candidate":
                c["untraced candidates"] += 1
                continue
            c["traced"] += 1
            if p.get("reading") and not plan:
                c["named" if p.get("name") is not None else "no-name"] += 1
        else:
            c["name points"] += 1
        if plan or p.get("reading"):
            v = latest_verdict(checks, P.item_id(f), int(p.get("reading") or 0))
            c["unchecked" if v is None else "checked" if passed(f, v, era) else "failed"] += 1
    c["areas done"] = checks.get("areas_done", [])
    return c


def cmd_status(ctx: Ctx, a) -> int:
    eras = [str(e["era"]) for e in ctx.editions()]
    eras += [e for e in ctx.eras_with_transcription() if e not in eras]
    if PLANS not in eras and ctx.placed_sheets(PLANS):
        eras.append(PLANS)
    if a.edition:
        eras = [e for e in eras if e == a.edition]
        if not eras:
            print(f"no edition {a.edition} in {ctx.data / 'atlas' / 'editions.json'} and no transcription for it")
            return 1
    for era in eras:
        c = counts(ctx, era)
        done = c.pop("areas done")
        print(f"{era}: " + ", ".join(f"{k} {v}" for k, v in c.items())
              + f", areas done {len(done)}" + (f" ({', '.join(done)})" if done else ""))
    return 0


def cmd_re_place(ctx: Ctx, a) -> int:
    """After a sheet is placed again (fit, panels): each lot's and name point's WGS84 geometry from its
    sheet pixels through the sheet's current placement. --check writes nothing and exits 1 when any
    feature has moved by more than RE_PLACE_TOL_M."""
    fc = ctx.load_lots(a.era)
    fits: dict[str, F.Fit] = {}
    moved, worst, n = [], 0.0, 0
    for f in fc["features"]:
        p = f["properties"]
        if a.sheet and p.get("sheet") != a.sheet:
            continue
        sheet = p["sheet"]
        if sheet not in fits:
            fits[sheet] = ctx.fit(sheet)
        if p.get("kind") == "name_point":
            geom = X.point_px_to_wgs84(fits[sheet], *p["point_px"])
        else:
            geom = X.ring_px_to_wgs84(fits[sheet], p["polygon_px"])
        old = [F.from_wgs84(*c) for c in (shape(f["geometry"]).exterior.coords if geom["type"] == "Polygon"
                                         else [f["geometry"]["coordinates"]])]
        new = [F.from_wgs84(*c) for c in (shape(geom).exterior.coords if geom["type"] == "Polygon"
                                         else [geom["coordinates"]])]
        d = max((float(np.hypot(o[0] - w[0], o[1] - w[1])) for o, w in zip(old, new)), default=0.0)
        if len(old) != len(new):
            d = float("inf")
        n += 1
        worst = max(worst, d)
        if d > RE_PLACE_TOL_M:
            moved.append((P.item_id(f), d))
        f["geometry"] = geom
    what = f"{n} feature(s) of era {a.era}" + (f" on {a.sheet}" if a.sheet else "")
    if a.check:
        for item, d in moved:
            print(f"  {item}: {d:.2f} m from where its sheet's placement puts it")
        print(f"{what}: {len(moved)} not where the current placement puts them")
        return 1 if moved else 0
    if moved:
        ctx.save_lots(a.era, fc)
    print(f"{what}: {len(moved)} moved, by at most {worst:.2f} m")
    return 0


def cmd_crops(ctx: Ctx, a) -> int:
    if not ctx.store.is_dir():
        print(f"skipped: no source store at {ctx.store}, so no crop can be cut again here")
        return 0
    sheets = Sheets(ctx)
    checked, bad, written = 0, [], 0
    for era in ctx.eras_with_transcription():
        readings = ctx.load_readings(era)
        # every reading, earlier ones included, from readings.jsonl: one box per crop path
        # (a key-list reading has two crops: the plate's printed number, and the row on the key page)
        boxes: dict[str, tuple[str, list]] = {}
        for r in readings:
            cuts = [(r.get("crop"), r["sheet"], r.get("crop_box_px"))]
            if r.get("key"):
                cuts.append((r["key"].get("crop"), r["key"].get("sheet"), r["key"].get("crop_box_px")))
            for rel, sheet, box in cuts:
                if not rel:
                    continue
                seen = boxes.setdefault(rel, (sheet, box))
                if seen != (sheet, box):
                    bad.append(f"{rel}: two readings in {ctx.readings_path(era)} give it different boxes")
        # lots.geojson's latest reading must be the one readings.jsonl keeps
        kept = {(r["lot"], r["reading"]): r for r in readings}
        for f in ctx.load_lots(era)["features"]:
            p = f["properties"]
            if not p.get("reading"):
                continue
            r = kept.get((P.item_id(f), p["reading"]))
            if r is None:
                bad.append(f"{P.item_id(f)} reading {p['reading']}: not in {ctx.readings_path(era)}")
            elif any(r.get(k) != p.get(k) for k in ("name", "crop", "crop_box_px", "held_with", "reader", "key")):
                bad.append(f"{P.item_id(f)} reading {p['reading']}: lots.geojson and readings.jsonl disagree")
        for rel, (sheet, box) in sorted(boxes.items()):
            try:
                fresh = cut(sheets.get(sheet), box)
            except SystemExit as e:
                bad.append(f"{rel}: {e}")
                continue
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
        # a crop no reading names has no box, so it cannot be cut again: that is a difference too
        crops = ctx.era_dir(era) / "crops"
        known = {Path(rel).name for rel in boxes}
        for c in sorted(crops.glob("*.png")) if crops.is_dir() else []:
            if c.name not in known:
                bad.append(f"{c.relative_to(ctx.data.parent)}: no reading in {ctx.readings_path(era)} keeps its box")
    for line in bad:
        print(line)
    if a.check:
        print(f"{checked} crops cut again from {ctx.store}, {len(bad)} differ")
        return 1 if bad else 0
    print(f"{checked} crops cut, {written} written, {len(bad)} problems")
    return 1 if bad else 0


# ---- CLI ---------------------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", type=Path, default=None, help="data folder (default data/)")
    common.add_argument("--store", type=Path, default=None, help="source store (default from config/paths.json)")
    common.add_argument("--out", type=Path, default=None, help="folder for pictures (default the agent's scratch folder)")
    ap = argparse.ArgumentParser(prog="python -m landmap.trace", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def cmd(name, func, help):
        s = sub.add_parser(name, parents=[common], help=help)
        s.set_defaults(func=func)
        return s

    s = cmd("extract", cmd_extract, "candidate lots from the scan inside an area")
    s.add_argument("era")
    s.add_argument("--area", required=True)
    s.add_argument("--again", action="store_true", help="add candidates that overlap no lot already there")
    for f in ("contrast", "close_m", "min_lot_m2", "max_lot_m2", "max_aspect", "margin_m"):
        s.add_argument("--" + f.replace("_", "-"), dest=f, type=float, default=None,
                       help=f"default {getattr(X.Params(), f)}")

    s = cmd("page", cmd_page, "pictures of lots over the scan, with a sheet-pixel grid")
    s.add_argument("lots", nargs="*")
    s.add_argument("--era")
    s.add_argument("--area")
    s.add_argument("--status", choices=("candidate", "traced", "name_point"))
    s.add_argument("--size", type=int, default=P.PAGE_SIZE)

    s = cmd("view", cmd_view, "a box of a sheet with every lot drawn")
    s.add_argument("sheet")
    s.add_argument("--box", type=int, nargs=4, required=True, metavar=("X0", "Y0", "X1", "Y1"))
    s.add_argument("--size", type=int, default=P.PAGE_SIZE)

    s = cmd("keep", cmd_keep, "a candidate is right as drawn")
    s.add_argument("lot")
    for name, func, h in (("move-vertex", cmd_move_vertex, "move vertex i to px py"),
                          ("insert-vertex", cmd_insert_vertex, "add a vertex at px py after vertex i")):
        s = cmd(name, func, h)
        s.add_argument("lot")
        s.add_argument("i", type=int)
        s.add_argument("px", type=float)
        s.add_argument("py", type=float)
    s = cmd("drop-vertex", cmd_drop_vertex, "remove vertex i")
    s.add_argument("lot")
    s.add_argument("i", type=int)
    s = cmd("delete", cmd_delete, "remove a lot that is not one")
    s.add_argument("lot")
    s = cmd("add", cmd_add, "a lot traced by hand")
    s.add_argument("sheet")
    s.add_argument("corners", nargs="+", metavar="PX,PY")

    s = cmd("name", cmd_name, "the name as spelled, and the box it is read from")
    s.add_argument("lot")
    s.add_argument("spelled")
    s.add_argument("--box", type=int, nargs=4, required=True, metavar=("X0", "Y0", "X1", "Y1"))
    s.add_argument("--key", default=None, metavar="KEY_SHEET",
                   help="the key page of the lot's edition whose row names the owner (kind key in editions.json)")
    s.add_argument("--key-box", dest="key_box", type=int, nargs=4, default=None, metavar=("X0", "Y0", "X1", "Y1"),
                   help="the box of that row on the key page; --box is then the lot's printed number on the plate")
    s = cmd("no-name", cmd_no_name, "the sheet writes no name on this lot")
    s.add_argument("lot")
    s.add_argument("--possible-tie", metavar="LOT", help="a mark that may tie this lot to LOT is drawn, but its "
                   "check could not confirm it: the lot stays fog and its note says so")
    s = cmd("tie", cmd_tie, "a tie mark holds this lot with a named lot: it takes that lot's name")
    s.add_argument("lot")
    s.add_argument("--with", dest="held_with", required=True, metavar="LOT", help="the named lot")
    s.add_argument("--box", type=int, nargs=4, required=True, metavar=("X0", "Y0", "X1", "Y1"),
                   help="a box of the sheet showing the mark and the named lot's name")
    s = cmd("name-point", cmd_name_point, "a name with no drawn boundary")
    s.add_argument("sheet")
    s.add_argument("point", metavar="PX,PY")
    s.add_argument("spelled")
    s.add_argument("--box", type=int, nargs=4, required=True, metavar=("X0", "Y0", "X1", "Y1"))

    s = cmd("check", cmd_check, "a verdict on the latest reading")
    s.add_argument("lot")
    s.add_argument("--name", choices=PASS_FAIL, help="needed, except on a recorded plan's lot, which has no name")
    s.add_argument("--line", choices=PASS_FAIL)
    s.add_argument("--note", required=True)
    s = cmd("area-done", cmd_area_done, "record an area as done in an era")
    s.add_argument("era")
    s.add_argument("area")
    s = cmd("status", cmd_status, "counts per edition")
    s.add_argument("--edition")
    s = cmd("re-place", cmd_re_place, "after a sheet is placed again: lots' map geometry from their sheet pixels")
    s.add_argument("era")
    s.add_argument("--sheet", help="only the lots on this sheet")
    s.add_argument("--check", action="store_true", help="write nothing; exit 1 when a lot is not where it belongs")
    s = cmd("crops", cmd_crops, "cut every crop again from the store")
    s.add_argument("--check", action="store_true", help="compare instead of writing; exit 1 on any difference")
    return ap


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    out = a.out or default_out().parent
    ctx = Ctx(
        data=(a.data or paths.DATA_DIR).resolve(),
        store=(a.store or paths.source_store()).resolve(),
        out=Path(out).expanduser().resolve(),
    )
    return a.func(ctx, a)


if __name__ == "__main__":
    sys.exit(main())
