"""Place atlas sheets on the map by georeferencing them against the city's street centerlines.

Agents drive this without a GUI: they render the sheet and the streets to PNGs, read them, and pick
street intersections that show on both.

  python -m landmap.georef sheet-view <sheet> [--box x0 y0 x1 y1] [--streets]
      The sheet downscaled (or a zoomed crop) with a grid in full-resolution sheet pixels, the control
      points and neatline so far, and with --streets today's centerlines drawn through the placement.
  python -m landmap.georef street-view --near <street name | lon,lat> [...] [--radius M]
      Today's street centerlines with names and a grid in EPSG:26986 meters; prints where the named
      streets meet.
  python -m landmap.georef add-point <sheet> <px> <py> --intersection '<street> & <street>' [--pick N]
  python -m landmap.georef add-sheet-point <sheet> <px> <py> --from <placed sheet> <fpx> <fpy> --feature '<what>'
      A control point at a feature both sheets draw (a building, a shore's tip) when the sheet shows too few
      of today's intersections: its map coordinates come from the placed sheet's placement at <fpx> <fpy>,
      and that sheet's placement error is added to the point's error at the fit.
  python -m landmap.georef drop-point <sheet> <n>
  python -m landmap.georef neatline <sheet> <px,py> <px,py> <px,py> ...
  python -m landmap.georef panel <sheet> <panel id> --offset DX DY <px,py> <px,py> <px,py> ...
  python -m landmap.georef panel <sheet> <panel id> --drop
      Only for a sheet cut into panels and mounted on linen: the panel's paper on the scan and the
      shift that puts it back against the others (docs/DATA.md "Panels").
  python -m landmap.georef fit <sheet> [--kind affine|poly2] [--max-error M]
      Writes data/sheets/<era>/<sheet id>.json (docs/DATA.md "Sheet placement"). With --max-error, a
      placement error over M meters writes no placement, only the points' errors into the points file.
  python -m landmap.georef status [--edition YEAR] [--list]
      Per edition, counting map sheets only: listed, saved, placed, not saved, not placed.

Every command takes --data DIR (default data/) and --store DIR (default the source store). Pictures go
to --out DIR (default the agent's scratch folder). A sheet's saved copy is its master: the manifest row
with its sheet id whose url equals its image_url in data/atlas/editions.json.
Control points and the neatline are kept, until and after the fit, in data/sheets/<era>/points/<sheet id>.json.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import math
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from landmap import paths
from landmap.georef import fit as F
from landmap.store import Store, StoreError

STREETS_DATASET = "city-streets"
# The city's street centerline fields (README saved beside the GeoJSON in the source store).
STREET_NAME_FIELDS = ("Street", "Alias")
MIN_FIT_POINTS = 4  # 3 points fit an affine exactly and leave no measurable placement error
MERGE_M = 1.0  # intersection points closer than this are one point
NEAR_MISS_M = 2.0  # streets whose lines pass this close without crossing still count as meeting
VIEW_SIZE = 1600

# Street type words written either way on atlas sheets and in the city's data.
SUFFIXES = {
    "st": "street", "ave": "avenue", "av": "avenue", "rd": "road", "pl": "place", "sq": "square",
    "ct": "court", "ter": "terrace", "terr": "terrace", "pkwy": "parkway", "blvd": "boulevard",
    "dr": "drive", "ln": "lane", "hwy": "highway", "cir": "circle", "br": "bridge", "brg": "bridge",
    "pk": "park", "aly": "alley", "wy": "way", "n": "north", "s": "south", "e": "east", "w": "west",
}


# ---- where things are -------------------------------------------------------------
@dataclass
class Ctx:
    data: Path
    store: Path
    out: Path

    def manifest_rows(self) -> list[dict]:
        return Store(root=self.store, data_dir=self.data).rows()

    def editions(self) -> list[dict]:
        p = self.data / "atlas" / "editions.json"
        if not p.is_file():
            return []
        return json.loads(p.read_text(encoding="utf-8")).get("editions", [])

    def listed_sheet(self, sheet: str) -> tuple[dict, dict] | None:
        """The edition and the editions.json entry that list this sheet, or None."""
        for ed in self.editions():
            for s in ed.get("sheets", []):
                if s.get("sheet") == sheet:
                    return ed, s
        return None

    def era_of(self, sheet: str) -> str:
        listed = self.listed_sheet(sheet)
        if listed:
            return str(listed[0]["era"])
        # docs/DATA.md "Ids": <era>-p<plate>, <era>-<kind>, <era>-<kind>-<n>; a recorded plan's era is "plans"
        if sheet.startswith("plan-"):
            return "plans"
        m = re.match(r"(\d{4}b?)-", sheet)
        if not m:
            raise SystemExit(f"sheet {sheet} is not in {self.data / 'atlas' / 'editions.json'} and its id names no era")
        return m.group(1)

    def sheet_row(self, sheet: str) -> dict:
        """The manifest row of the sheet's master copy: the one whose url equals the sheet's image_url
        in editions.json (docs/DATA.md "Atlas editions"), never the first or last row with that sheet."""
        hits = [r for r in self.manifest_rows() if r.get("sheet") == sheet]
        if not hits:
            raise SystemExit(f"no saved copy of sheet {sheet}: no manifest row in {self.data / 'manifest'} has sheet {sheet!r}")
        listed = self.listed_sheet(sheet)
        if listed and listed[1].get("image_url"):
            url = listed[1]["image_url"]
            master = [r for r in hits if r.get("url") == url]
            if not master:
                raise SystemExit(f"no saved master copy of sheet {sheet}: none of its {len(hits)} manifest row(s) "
                                 f"has url {url}, its image_url in editions.json")
            return master[-1]
        if len(hits) > 1:
            raise SystemExit(f"sheet {sheet} has {len(hits)} manifest rows and no image_url in editions.json "
                             f"to say which is its master copy")
        return hits[0]

    def sheet_path(self, sheet: str) -> Path:
        return self.local(self.sheet_row(sheet))

    def local(self, row: dict) -> Path:
        """The row's saved copy on disk; a copy evicted from the local cache comes back from S3."""
        try:
            return Store(root=self.store, data_dir=self.data).path(row)
        except StoreError as e:
            raise SystemExit(f"saved copy missing from the source store: {e}")

    def placement_path(self, sheet: str) -> Path:
        return self.data / "sheets" / self.era_of(sheet) / f"{sheet}.json"

    def points_path(self, sheet: str) -> Path:
        return self.data / "sheets" / self.era_of(sheet) / "points" / f"{sheet}.json"


def default_out() -> Path:
    slug = paths.ROOT.name
    pj = paths.ROOT / "infinite-source" / "project.json"
    if pj.is_file():
        slug = json.loads(pj.read_text(encoding="utf-8")).get("slug") or slug
    actor = os.environ.get("BEADS_ACTOR", "").strip() or "anon"
    return Path.home() / ".infinite-source" / slug / "scratch" / actor / "georef"


def read_json(p: Path) -> dict | None:
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def write_json(p: Path, obj: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- sheets ---------------------------------------------------------------------------
def open_image(p: Path):
    from PIL import Image

    # Atlas sheets are large scans, not decompression bombs: raise the limit to a bound no scan reaches,
    # the same one landmap/build/sources.py sets, rather than switch it off process-wide.
    Image.MAX_IMAGE_PIXELS = 2_000_000_000
    return Image.open(p)


def image_info(ctx: Ctx, sheet: str) -> dict:
    row = ctx.sheet_row(sheet)
    with open_image(ctx.sheet_path(sheet)) as im:
        w, h = im.size
    return {"width": w, "height": h, "sha256": row["sha256"]}


def load_points(ctx: Ctx, sheet: str) -> dict:
    pts = read_json(ctx.points_path(sheet))
    if pts is None:
        pts = {"sheet": sheet, "era": ctx.era_of(sheet), "image": image_info(ctx, sheet),
               "control_points": [], "neatline_px": []}
    return pts


def save_points(ctx: Ctx, sheet: str, pts: dict) -> None:
    write_json(ctx.points_path(sheet), pts)


# ---- streets --------------------------------------------------------------------------
def norm_name(s: str) -> str:
    words = re.sub(r"[^\w\s]", " ", s.casefold()).split()
    return " ".join(SUFFIXES.get(w, w) for w in words)


class Streets:
    """Today's street centerlines in EPSG:26986 meters, grouped by name."""

    def __init__(self, path: Path):
        from pyproj import CRS, Transformer

        d = json.loads(path.read_bytes())
        crs_name = ((d.get("crs") or {}).get("properties") or {}).get("name")
        # A GeoJSON file with no crs member is WGS84 longitude, latitude (RFC 7946).
        src = CRS.from_user_input(crs_name) if crs_name else CRS.from_epsg(4326)
        tr = Transformer.from_crs(src, F.MAP_CRS, always_xy=True)
        self.lines: list[tuple[np.ndarray, str]] = []  # (n x 2 meters, display name)
        self.by_name: dict[str, list[int]] = {}
        self.display: dict[str, str] = {}
        for feat in d.get("features", []):
            g = feat.get("geometry") or {}
            parts = [g["coordinates"]] if g.get("type") == "LineString" else (
                g.get("coordinates", []) if g.get("type") == "MultiLineString" else [])
            props = feat.get("properties") or {}
            names = [props.get(k) for k in STREET_NAME_FIELDS if props.get(k)]
            label = names[0] if names else ""
            for part in parts:
                a = np.array([c[:2] for c in part], dtype=float)
                if len(a) < 2:
                    continue
                x, y = tr.transform(a[:, 0], a[:, 1])
                i = len(self.lines)
                self.lines.append((np.column_stack([x, y]), label))
                for n in names:
                    key = norm_name(n)
                    self.by_name.setdefault(key, []).append(i)
                    self.display.setdefault(key, n)

    @classmethod
    def from_store(cls, ctx: Ctx) -> "Streets":
        rows = [r for r in ctx.manifest_rows()
                if r.get("dataset") == STREETS_DATASET and r["store_path"].lower().endswith((".geojson", ".json"))]
        if not rows:
            raise SystemExit(f"no saved copy of {STREETS_DATASET} in {ctx.data / 'manifest'}")
        return cls(ctx.local(rows[-1]))

    def find(self, name: str) -> str:
        key = norm_name(name)
        if key in self.by_name:
            return key
        close = difflib.get_close_matches(key, list(self.by_name), n=5, cutoff=0.6)
        hint = "; close: " + ", ".join(self.display[k] for k in close) if close else ""
        raise SystemExit(f"no street named {name!r} in {STREETS_DATASET}{hint}")

    def geom(self, key: str):
        from shapely.geometry import MultiLineString

        return MultiLineString([self.lines[i][0] for i in self.by_name[key]])

    def meet(self, a: str, b: str) -> list[tuple[float, float]]:
        """Where streets a and b meet, in meters: where their lines cross, and where one ends within
        NEAR_MISS_M of the other (a T-junction whose end is not exactly on the other line). Points
        within MERGE_M of each other are one point."""
        from shapely.geometry import Point
        from shapely.ops import nearest_points

        ka, kb = self.find(a), self.find(b)
        ga, gb = self.geom(ka), self.geom(kb)
        inter = ga.intersection(gb)
        pts: list[tuple[float, float]] = []
        for g in getattr(inter, "geoms", [inter]):
            if g.is_empty:
                continue
            if g.geom_type == "Point":
                pts.append((g.x, g.y))
            else:  # the lines share a stretch: take its ends
                pts.extend(tuple(c) for c in (g.coords[0], g.coords[-1]))
        for key, other in ((ka, gb), (kb, ga)):
            for i in self.by_name[key]:
                for end in (self.lines[i][0][0], self.lines[i][0][-1]):
                    e = Point(end)
                    if other.distance(e) <= NEAR_MISS_M:
                        q = nearest_points(other, e)[0]
                        pts.append(((e.x + q.x) / 2, (e.y + q.y) / 2))
        merged: list[tuple[float, float]] = []
        for p in pts:
            if all(math.dist(p, m) > MERGE_M for m in merged):
                merged.append(p)
        return sorted(merged)


def parse_intersection(text: str) -> tuple[str, str]:
    parts = [p.strip() for p in text.split("&")]
    if len(parts) != 2 or not all(parts):
        raise SystemExit(f"--intersection takes '<street> & <street>', got {text!r}")
    return parts[0], parts[1]


# ---- drawing --------------------------------------------------------------------------
def nice_step(span: float, lines: int = 10) -> float:
    raw = span / lines
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if m * mag >= raw:
            return m * mag
    return 10 * mag


def font(size: int = 14):
    from PIL import ImageFont

    return ImageFont.load_default(size=size)


def label(draw, xy, text, fill=(0, 0, 0), size=14):
    f = font(size)
    x, y = xy
    l, t, r, b = draw.textbbox((x, y), text, font=f)
    draw.rectangle((l - 2, t - 1, r + 2, b + 1), fill=(255, 255, 255))
    draw.text((x, y), text, fill=fill, font=f)


def draw_grid(draw, size, to_view, x0, y0, x1, y1, step, unit, flip=False):
    """Grid lines every `step` units over [x0, x1] x [y0, y1], labelled along the top and left edges."""
    w, h = size
    gx = math.ceil(x0 / step) * step
    while gx <= x1:
        vx, _ = to_view(gx, y0)
        draw.line([(vx, 0), (vx, h)], fill=(255, 0, 0), width=1)
        label(draw, (vx + 2, 2), f"{gx:,.0f}{unit}", fill=(200, 0, 0), size=12)
        gx += step
    gy = math.ceil(y0 / step) * step
    while gy <= y1:
        _, vy = to_view(x0, gy)
        draw.line([(0, vy), (w, vy)], fill=(255, 0, 0), width=1)
        label(draw, (2, vy + 2), f"{gy:,.0f}{unit}", fill=(200, 0, 0), size=12)
        gy += step


def draw_streets(draw, streets: Streets, to_view, size, highlight: set[str] = frozenset()):
    """Each line drawn through to_view (meters to view pixels); one name label per street, on its
    longest visible piece."""
    w, h = size
    best: dict[str, tuple[float, tuple[float, float]]] = {}
    hi_idx = {i for k in highlight for i in streets.by_name.get(k, [])}
    for i, (xy, name) in enumerate(streets.lines):
        vx, vy = to_view(xy[:, 0], xy[:, 1])
        vx, vy = np.asarray(vx, float), np.asarray(vy, float)
        inside = (vx >= -50) & (vx <= w + 50) & (vy >= -50) & (vy <= h + 50)
        if not inside.any():
            continue
        pts = list(zip(vx.tolist(), vy.tolist()))
        draw.line(pts, fill=(0, 90, 220) if i in hi_idx else (60, 60, 60), width=3 if i in hi_idx else 2)
        seen = int(inside.sum())
        mid = pts[len(pts) // 2] if len(pts) > 2 else ((pts[0][0] + pts[-1][0]) / 2, (pts[0][1] + pts[-1][1]) / 2)
        length = float(np.hypot(np.diff(vx), np.diff(vy)).sum()) * seen / len(pts)
        if name and 0 <= mid[0] < w and 0 <= mid[1] < h and length > best.get(name, (0,))[0]:
            best[name] = (length, mid)
    for name, (_, mid) in best.items():
        label(draw, (mid[0] + 3, mid[1] + 3), name, fill=(0, 0, 0), size=13)


def mark(draw, xy, text, color):
    x, y = xy
    draw.line([(x - 9, y), (x + 9, y)], fill=color, width=2)
    draw.line([(x, y - 9), (x, y + 9)], fill=color, width=2)
    draw.ellipse((x - 5, y - 5, x + 5, y + 5), outline=color, width=2)
    label(draw, (x + 7, y - 20), text, fill=color, size=14)


# ---- commands -------------------------------------------------------------------------
def cmd_sheet_view(ctx: Ctx, a) -> int:
    from PIL import Image, ImageDraw

    path = ctx.sheet_path(a.sheet)
    im = open_image(path)
    W, H = im.size
    x0, y0, x1, y1 = a.box if a.box else (0, 0, W, H)
    x0, x1 = sorted((max(0, min(W, x0)), max(0, min(W, x1))))
    y0, y1 = sorted((max(0, min(H, y0)), max(0, min(H, y1))))
    if x1 - x0 < 2 or y1 - y0 < 2:
        raise SystemExit(f"box is outside the sheet ({W} x {H} pixels)")
    bw, bh = x1 - x0, y1 - y0
    scale = min(a.size / bw, a.size / bh, 8.0)
    out_w, out_h = max(1, round(bw * scale)), max(1, round(bh * scale))
    if scale < 1:
        im.draft("RGB", (max(1, round(W * scale)), max(1, round(H * scale))))  # fast JPEG downscale
    f = im.width / W
    view = im.convert("RGB").crop((x0 * f, y0 * f, x1 * f, y1 * f)).resize((out_w, out_h), Image.LANCZOS)
    im.close()
    draw = ImageDraw.Draw(view)

    def to_view(px, py):
        return (np.asarray(px) - x0) * scale, (np.asarray(py) - y0) * scale

    if a.streets:
        placed = read_json(ctx.placement_path(a.sheet))
        if not placed:
            raise SystemExit(f"--streets needs a placement; run fit {a.sheet} first")
        fitted = F.from_json(placed)
        streets = Streets.from_store(ctx)
        draw_streets(draw, streets, lambda x, y: to_view(*fitted.map_to_pixel(x, y)), view.size)
    draw_grid(draw, view.size, to_view, x0, y0, x1, y1, nice_step(max(bw, bh)), "")
    pts = read_json(ctx.points_path(a.sheet)) or read_json(ctx.placement_path(a.sheet)) or {}
    for p in pts.get("panels") or []:
        draw.line([tuple(map(float, to_view(x, y))) for x, y in p["ring_px"]], fill=(230, 120, 0), width=2)
        cx, cy = np.mean(p["ring_px"][:-1], axis=0)
        vx, vy = to_view(cx, cy)
        if 0 <= vx < out_w and 0 <= vy < out_h:
            label(draw, (float(vx), float(vy)), f"panel {p['id']} {p['offset_px']}", fill=(160, 80, 0))
    ring = pts.get("neatline_px") or []
    if len(ring) >= 2:
        draw.line([tuple(map(float, to_view(x, y))) for x, y in ring], fill=(0, 160, 0), width=3)
    for n, p in enumerate(pts.get("control_points", []), 1):
        vx, vy = to_view(p["px"], p["py"])
        if 0 <= vx < out_w and 0 <= vy < out_h:
            mark(draw, (float(vx), float(vy)), f"{n}", (0, 0, 230))
    tag = f"_{x0}_{y0}_{x1}_{y1}" if a.box else ""
    out = ctx.out / f"{a.sheet}{tag}{'_streets' if a.streets else ''}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    view.save(out)
    print(f"{out}")
    print(f"sheet {a.sheet}: {W} x {H} pixels; shown x {x0}-{x1}, y {y0}-{y1} at {scale:.4g} view pixels per sheet pixel; "
          f"grid labels are sheet pixels")
    return 0


def cmd_street_view(ctx: Ctx, a) -> int:
    from PIL import Image, ImageDraw

    streets = Streets.from_store(ctx)
    names, centers = [], []
    for item in a.near:
        m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", item)
        if m:
            centers.append(F.from_wgs84(float(m.group(1)), float(m.group(2))))
        else:
            names.append(streets.find(item))
    meets = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            for p in streets.meet(names[i], names[j]):
                meets.append((streets.display[names[i]], streets.display[names[j]], p))
    if centers or meets:
        pts = np.array(centers + [m[2] for m in meets])
        cx, cy = pts.mean(axis=0)
        half = max(a.radius, float(np.abs(pts - [cx, cy]).max()) + a.radius / 4)
    else:
        allxy = np.vstack([streets.lines[i][0] for k in names for i in streets.by_name[k]])
        (mx, my), (Mx, My) = allxy.min(axis=0), allxy.max(axis=0)
        cx, cy = (mx + Mx) / 2, (my + My) / 2
        half = max(a.radius, (Mx - mx) / 2 * 1.1, (My - my) / 2 * 1.1)
    size = a.size
    scale = size / (2 * half)

    def to_view(x, y):  # north up
        return (np.asarray(x) - (cx - half)) * scale, ((cy + half) - np.asarray(y)) * scale

    view = Image.new("RGB", (size, size), (250, 248, 240))
    draw = ImageDraw.Draw(view)
    step = nice_step(2 * half)
    # grid in meters: y labels increase upward, so draw by hand
    gx = math.ceil((cx - half) / step) * step
    while gx <= cx + half:
        vx, _ = to_view(gx, cy)
        draw.line([(float(vx), 0), (float(vx), size)], fill=(255, 150, 150), width=1)
        label(draw, (float(vx) + 2, 2), f"E {gx:,.0f}", fill=(200, 0, 0), size=12)
        gx += step
    gy = math.ceil((cy - half) / step) * step
    while gy <= cy + half:
        _, vy = to_view(cx, gy)
        draw.line([(0, float(vy)), (size, float(vy))], fill=(255, 150, 150), width=1)
        label(draw, (2, float(vy) + 2), f"N {gy:,.0f}", fill=(200, 0, 0), size=12)
        gy += step
    draw_streets(draw, streets, to_view, view.size, highlight=set(names))
    for n, (sa, sb, p) in enumerate(meets, 1):
        vx, vy = to_view(*p)
        mark(draw, (float(vx), float(vy)), f"{n}", (0, 0, 230))
    for c in centers:
        vx, vy = to_view(*c)
        mark(draw, (float(vx), float(vy)), "+", (200, 0, 160))
    slug = re.sub(r"[^\w]+", "-", "_".join(a.near)).strip("-")[:80] or "streets"
    out = ctx.out / f"streets_{slug}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    view.save(out)
    print(out)
    print(f"EPSG:26986 meters, north up; grid every {step:g} m; {scale:.4g} view pixels per meter")
    for n, (sa, sb, p) in enumerate(meets, 1):
        lon, lat = F.to_wgs84(*p)
        print(f"  {n}: {sa} & {sb}  E {p[0]:.2f}  N {p[1]:.2f}  ({lon:.6f}, {lat:.6f})")
    if len(names) >= 2 and not meets:
        print("  the named streets do not meet in today's data")
    return 0


def point_label(p: dict) -> str:
    """Where a control point's map coordinates came from: today's street intersection, or a feature on a
    placed sheet."""
    if p.get("from_sheet"):
        return f"{p.get('feature', '')} (on {p['from_sheet']} at px {p['from_px']:g} {p['from_py']:g})"
    return p.get("intersection", "")


def point_errors(cps: list[dict], misses: list[float]) -> list[float]:
    """Each control point's error: the fit's miss, plus, for a point taken from a placed sheet, that
    sheet's placement error (docs/DATA.md "Sheet placement")."""
    return [m + float(p.get("from_residual_m") or 0.0) for p, m in zip(cps, misses)]


def report_points(pts: dict) -> None:
    cps = pts["control_points"]
    res: list[float | None] = [None] * len(cps)
    if len(cps) >= F.MIN_POINTS["affine"]:
        try:
            fitted = F.fit(cps, panels=pts.get("panels") or None)
            res = point_errors(cps, fitted.residuals_m)
            print(f"fit so far: {fitted.kind}, {len(cps)} points, residual RMS {F._rms(res):.2f} m")
        except ValueError as e:
            print(f"no fit yet: {e}")
    for n, (p, r) in enumerate(zip(cps, res), 1):
        rtxt = f"{r:.2f} m" if r is not None else "-"
        print(f"  {n}: px {p['px']:g} {p['py']:g} -> E {p['x']:.2f} N {p['y']:.2f}  {point_label(p)}  residual {rtxt}")


def cmd_add_point(ctx: Ctx, a) -> int:
    streets = Streets.from_store(ctx)
    sa, sb = parse_intersection(a.intersection)
    found = streets.meet(sa, sb)
    if not found:
        raise SystemExit(f"{sa} and {sb} do not meet in today's street data")
    if len(found) > 1 and a.pick is None:
        print(f"{sa} and {sb} meet at {len(found)} places; choose one with --pick N:", file=sys.stderr)
        for n, p in enumerate(found, 1):
            lon, lat = F.to_wgs84(*p)
            print(f"  {n}: E {p[0]:.2f} N {p[1]:.2f} ({lon:.6f}, {lat:.6f})", file=sys.stderr)
        return 2
    k = (a.pick or 1) - 1
    if not 0 <= k < len(found):
        raise SystemExit(f"--pick takes 1 to {len(found)}")
    x, y = found[k]
    pts = load_points(ctx, a.sheet)
    img = pts["image"]
    if not (0 <= a.px <= img["width"] and 0 <= a.py <= img["height"]):
        raise SystemExit(f"pixel {a.px:g} {a.py:g} is outside the sheet ({img['width']} x {img['height']})")
    name = f"{streets.display[streets.find(sa)]} & {streets.display[streets.find(sb)]}"
    if len(found) > 1:
        name += f" #{k + 1}"
    pts["control_points"].append({"px": _num(a.px), "py": _num(a.py), "x": round(x, 3), "y": round(y, 3),
                                  "intersection": name, "residual_m": None})
    save_points(ctx, a.sheet, pts)
    print(f"added point {len(pts['control_points'])} to {ctx.points_path(a.sheet)}")
    report_points(pts)
    return 0


def from_sheet_point(ctx: Ctx, sheet: str, fpx: float, fpy: float) -> tuple[float, float, float]:
    """Map coordinates of pixel fpx, fpy on a placed sheet, and that sheet's placement error."""
    placed = read_json(ctx.placement_path(sheet))
    if not (placed and placed.get("transform") and placed.get("footprint")):
        raise SystemExit(f"{sheet} is not placed: no placement at {ctx.placement_path(sheet)}")
    img = placed.get("image") or {}
    if not (0 <= fpx <= img.get("width", math.inf) and 0 <= fpy <= img.get("height", math.inf)):
        raise SystemExit(f"pixel {fpx:g} {fpy:g} is outside {sheet} ({img.get('width')} x {img.get('height')})")
    x, y = F.from_json(placed).pixel_to_map(fpx, fpy)
    return float(x), float(y), float(placed["residual_m"])


def cmd_add_sheet_point(ctx: Ctx, a) -> int:
    src, fpx, fpy = a.source
    fpx, fpy = float(fpx), float(fpy)
    if src == a.sheet:
        raise SystemExit("a sheet cannot take a control point from itself")
    if not a.feature.strip():
        raise SystemExit("--feature names what both sheets draw at the point")
    x, y, err = from_sheet_point(ctx, src, fpx, fpy)
    pts = load_points(ctx, a.sheet)
    img = pts["image"]
    if not (0 <= a.px <= img["width"] and 0 <= a.py <= img["height"]):
        raise SystemExit(f"pixel {a.px:g} {a.py:g} is outside the sheet ({img['width']} x {img['height']})")
    pts["control_points"].append({"px": _num(a.px), "py": _num(a.py), "x": round(x, 3), "y": round(y, 3),
                                  "feature": a.feature.strip(), "from_sheet": src,
                                  "from_px": _num(fpx), "from_py": _num(fpy),
                                  "from_residual_m": err, "residual_m": None})
    save_points(ctx, a.sheet, pts)
    print(f"added point {len(pts['control_points'])} to {ctx.points_path(a.sheet)}")
    report_points(pts)
    return 0


def refresh_sheet_points(ctx: Ctx, cps: list[dict]) -> list[dict]:
    """Points taken from a placed sheet, recomputed from that sheet's current placement, so a sheet placed
    again since passes its new place and error on."""
    out = []
    for p in cps:
        if p.get("from_sheet"):
            x, y, err = from_sheet_point(ctx, p["from_sheet"], float(p["from_px"]), float(p["from_py"]))
            if math.hypot(x - p["x"], y - p["y"]) > 0.01 or err != p.get("from_residual_m"):
                print(f"  {point_label(p)}: {p['from_sheet']} has moved since the point was added; using its "
                      f"placement now (E {x:.2f} N {y:.2f}, error {err:.2f} m)")
            p = dict(p, x=round(x, 3), y=round(y, 3), from_residual_m=err)
        out.append(p)
    return out


def cmd_drop_point(ctx: Ctx, a) -> int:
    pts = load_points(ctx, a.sheet)
    if not 1 <= a.n <= len(pts["control_points"]):
        raise SystemExit(f"{a.sheet} has {len(pts['control_points'])} control points")
    gone = pts["control_points"].pop(a.n - 1)
    save_points(ctx, a.sheet, pts)
    print(f"dropped point {a.n}: {point_label(gone)}")
    report_points(pts)
    return 0


def cmd_neatline(ctx: Ctx, a) -> int:
    ring = []
    for c in a.corners:
        m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", c)
        if not m:
            raise SystemExit(f"corner {c!r} is not px,py")
        ring.append([float(m.group(1)), float(m.group(2))])
    ring = F.close_ring(ring)
    pts = load_points(ctx, a.sheet)
    img = pts["image"]
    for x, y in ring:
        if not (0 <= x <= img["width"] and 0 <= y <= img["height"]):
            raise SystemExit(f"corner {x:g},{y:g} is outside the sheet ({img['width']} x {img['height']})")
    pts["neatline_px"] = [[_num(x), _num(y)] for x, y in ring]
    save_points(ctx, a.sheet, pts)
    print(f"neatline of {a.sheet}: {len(ring) - 1} corners, saved to {ctx.points_path(a.sheet)}")
    return 0


def _num(v: float):
    return int(v) if float(v).is_integer() else v


def cmd_panel(ctx: Ctx, a) -> int:
    pts = load_points(ctx, a.sheet)
    panels = [p for p in pts.get("panels") or [] if p.get("id") != a.id]
    if a.drop:
        if len(panels) == len(pts.get("panels") or []):
            raise SystemExit(f"{a.sheet} has no panel {a.id}")
    else:
        if a.offset is None or len(a.corners) < 3:
            raise SystemExit("a panel needs --offset DX DY and at least 3 corners px,py (or --drop)")
        ring = []
        for c in a.corners:
            m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", c)
            if not m:
                raise SystemExit(f"corner {c!r} is not px,py")
            ring.append([float(m.group(1)), float(m.group(2))])
        img = pts["image"]
        for x, y in ring:
            if not (0 <= x <= img["width"] and 0 <= y <= img["height"]):
                raise SystemExit(f"corner {x:g},{y:g} is outside the sheet ({img['width']} x {img['height']})")
        panels.append({"id": a.id, "ring_px": ring, "offset_px": list(a.offset)})
    if panels:
        try:  # the panel at [0, 0] may be set after the others; fit checks that one is
            panels = F.check_panels(panels, need_origin=False)
        except ValueError as e:
            raise SystemExit(str(e))
        pts["panels"] = panels
    else:
        pts.pop("panels", None)
    save_points(ctx, a.sheet, pts)
    print(f"{a.sheet}: {len(panels)} panel(s), saved to {ctx.points_path(a.sheet)}")
    for p in panels:
        print(f"  {p['id']}: offset {p['offset_px']} px, ring of {len(p['ring_px']) - 1} corners")
    report_points(pts)
    return 0


def cmd_fit(ctx: Ctx, a) -> int:
    pts = read_json(ctx.points_path(a.sheet))
    if not pts:
        raise SystemExit(f"no control points for {a.sheet}; add them with add-point")
    cps = pts["control_points"]
    if len(cps) < MIN_FIT_POINTS:
        raise SystemExit(f"{len(cps)} control points; a placement needs at least {MIN_FIT_POINTS}, "
                         f"so its error can be measured")
    if len(pts.get("neatline_px") or []) < 4:
        raise SystemExit(f"no neatline for {a.sheet}; set it with neatline")
    row = ctx.sheet_row(a.sheet)
    if row["sha256"] != pts["image"]["sha256"]:
        raise SystemExit(f"the points were picked on the copy {pts['image']['sha256'][:12]}, but the manifest's "
                         f"copy of {a.sheet} is {row['sha256'][:12]}; pick them again")
    actual = sha256_file(ctx.sheet_path(a.sheet))
    if actual != row["sha256"]:
        raise SystemExit(f"the saved copy of {a.sheet} does not match its manifest sha256")
    cps = refresh_sheet_points(ctx, cps)
    try:
        fitted = F.fit(cps, a.kind, pts.get("panels") or None)
        foot = F.footprint(fitted, pts["neatline_px"])
    except ValueError as e:
        raise SystemExit(str(e))
    errors = point_errors(cps, fitted.residuals_m)
    residual = F._rms(errors)
    out_points = []
    for p, miss, err in zip(cps, fitted.residuals_m, errors):
        q = dict(p, residual_m=round(err, 3))
        if p.get("from_sheet"):
            q["miss_m"] = round(miss, 3)
        out_points.append(q)
    held = ", ".join(f"{k} {v:.2f} m" if v is not None else f"{k} n/a" for k, v in fitted.held_out_m.items())
    pts["control_points"] = out_points
    if a.max_error is not None and residual > a.max_error:
        save_points(ctx, a.sheet, pts)
        print(f"not placed {a.sheet}: {fitted.kind}, {len(cps)} points, placement error {residual:.2f} m is over "
              f"--max-error {a.max_error:g} m (leave-one-out RMS of the misses: {held})")
        for n, p in enumerate(out_points, 1):
            print(f"  {n}: {point_label(p)}  error {p['residual_m']:.2f} m")
        print(f"errors written to {ctx.points_path(a.sheet)}; no placement written")
        return 1
    placement = {
        "sheet": a.sheet,
        "era": pts["era"],
        "image": pts["image"],
        "control_points": out_points,
        "transform": fitted.transform_json(),
        "residual_m": round(residual, 3),
        "neatline_px": pts["neatline_px"],
    }
    if fitted.panels is not None:
        placement["panels"] = fitted.panels_json()
    placement.update({
        "footprint": foot,
        "placed_by": os.environ.get("BEADS_ACTOR", "").strip() or "unknown",
        "placed_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    })
    dest = ctx.placement_path(a.sheet)
    write_json(dest, placement)
    save_points(ctx, a.sheet, pts)
    print(f"placed {a.sheet}: {fitted.kind}, {len(cps)} points, residual RMS {residual:.2f} m "
          f"(leave-one-out RMS of the misses: {held})")
    if fitted.panels is not None:
        print("  panels: " + ", ".join(f"{p['id']} {p['offset_px']}" for p in fitted.panels.items))
    for n, p in enumerate(out_points, 1):
        print(f"  {n}: {point_label(p)}  residual {p['residual_m']:.2f} m")
    print(dest)
    return 0


def cmd_status(ctx: Ctx, a) -> int:
    eds = ctx.editions()
    if a.edition:
        eds = [e for e in eds if str(e.get("era")) == a.edition or str(e.get("year")) == a.edition]
    if not eds:
        print(f"no editions listed in {ctx.data / 'atlas' / 'editions.json'}"
              + (f" for {a.edition}" if a.edition else ""))
        return 1 if a.edition else 0
    # saved means the master copy is saved: a row whose url equals the sheet's image_url
    saved_keys = {(r.get("sheet"), r.get("url")) for r in ctx.manifest_rows() if r.get("sheet")}
    for ed in eds:
        era = str(ed["era"])
        listed = [s for s in ed.get("sheets", []) if s.get("kind") == "map"]
        sheets = [s["sheet"] for s in listed]
        saved = [s["sheet"] for s in listed if (s["sheet"], s.get("image_url")) in saved_keys]
        placed = []
        for s in sheets:
            p = read_json(ctx.data / "sheets" / era / f"{s}.json")
            if p and p.get("transform") and p.get("footprint"):
                placed.append(s)
        not_saved = [s for s in sheets if s not in saved]
        not_placed = [s for s in sheets if s not in placed]
        print(f"{era}: listed {len(sheets)}, saved {len(saved)}, placed {len(placed)}, "
              f"not saved {len(not_saved)}, not placed {len(not_placed)}")
        if a.list:
            if not_saved:
                print(f"  not saved: {' '.join(not_saved)}")
            if not_placed:
                print(f"  not placed: {' '.join(not_placed)}")
    return 0


# ---- CLI ------------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", type=Path, default=None, help="data folder (default data/)")
    common.add_argument("--store", type=Path, default=None, help="source store (default from config/paths.json)")
    common.add_argument("--out", type=Path, default=None, help="folder for pictures (default the agent's scratch folder)")
    ap = argparse.ArgumentParser(prog="python -m landmap.georef", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sheet-view", parents=[common], help="render a sheet, or a crop, with a pixel grid")
    s.add_argument("sheet")
    s.add_argument("--box", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))
    s.add_argument("--streets", action="store_true", help="draw today's streets through the placement")
    s.add_argument("--size", type=int, default=VIEW_SIZE, help="longest side of the picture, in pixels")
    s.set_defaults(func=cmd_sheet_view)

    s = sub.add_parser("street-view", parents=[common], help="render today's streets with names and a meter grid")
    s.add_argument("--near", nargs="+", required=True, metavar="STREET_OR_LON,LAT")
    s.add_argument("--radius", type=float, default=300.0, help="meters shown around the center")
    s.add_argument("--size", type=int, default=VIEW_SIZE)
    s.set_defaults(func=cmd_street_view)

    s = sub.add_parser("add-point", parents=[common], help="add a control point at a street intersection")
    s.add_argument("sheet")
    s.add_argument("px", type=float)
    s.add_argument("py", type=float)
    s.add_argument("--intersection", required=True, metavar="'STREET & STREET'")
    s.add_argument("--pick", type=int, help="which meeting point, when the streets meet more than once")
    s.set_defaults(func=cmd_add_point)

    s = sub.add_parser("add-sheet-point", parents=[common],
                       help="add a control point at a feature this sheet shares with a placed sheet")
    s.add_argument("sheet")
    s.add_argument("px", type=float)
    s.add_argument("py", type=float)
    s.add_argument("--from", dest="source", nargs=3, required=True, metavar=("SHEET", "FPX", "FPY"),
                   help="the placed sheet and the feature's pixel on it")
    s.add_argument("--feature", required=True, help="what both sheets draw at the point")
    s.set_defaults(func=cmd_add_sheet_point)

    s = sub.add_parser("drop-point", parents=[common], help="remove control point N (as numbered by add-point)")
    s.add_argument("sheet")
    s.add_argument("n", type=int)
    s.set_defaults(func=cmd_drop_point)

    s = sub.add_parser("neatline", parents=[common], help="set the map's border on the sheet")
    s.add_argument("sheet")
    s.add_argument("corners", nargs="+", metavar="PX,PY")
    s.set_defaults(func=cmd_neatline)

    s = sub.add_parser("panel", parents=[common],
                       help="set or drop one panel of a sheet mounted in panels (docs/DATA.md \"Panels\")")
    s.add_argument("sheet")
    s.add_argument("id", help="panel id, such as left or top-right")
    s.add_argument("corners", nargs="*", metavar="PX,PY", help="the panel's paper on the scan, corners in order")
    s.add_argument("--offset", type=float, nargs=2, metavar=("DX", "DY"),
                   help="pixels that move the panel onto the continuous sheet; one panel has 0 0")
    s.add_argument("--drop", action="store_true", help="remove the panel")
    s.set_defaults(func=cmd_panel)

    s = sub.add_parser("fit", parents=[common], help="fit the placement and write data/sheets/<era>/<sheet>.json")
    s.add_argument("sheet")
    s.add_argument("--kind", choices=("affine", "poly2"), help="force a kind (default: chosen by held-out error)")
    s.add_argument("--max-error", type=float, metavar="M",
                   help="write no placement when the placement error is over M meters")
    s.set_defaults(func=cmd_fit)

    s = sub.add_parser("status", parents=[common], help="per edition: listed, saved, placed, not saved, not placed")
    s.add_argument("--edition", help="an era id or year")
    s.add_argument("--list", action="store_true", help="also list the sheet ids not saved and not placed")
    s.set_defaults(func=cmd_status)
    return ap


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    ctx = Ctx(
        data=(a.data or paths.DATA_DIR).resolve(),
        store=(a.store or paths.source_store()).resolve(),
        out=(a.out or default_out()).expanduser().resolve(),
    )
    return a.func(ctx, a)


if __name__ == "__main__":
    sys.exit(main())
