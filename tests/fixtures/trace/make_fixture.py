"""Write the tracing fixture: a small synthetic atlas sheet with drawn lot lines, buildings, lettering,
a broken line and scan noise, a known placement, one area, a manifest and an edition list.

Run from the repo root to regenerate: .venv/bin/python tests/fixtures/trace/make_fixture.py
Every name here is invented; none is in the city's data.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from landmap.georef import fit as F  # noqa: E402
from landmap.trace.extract import ring_px_to_wgs84  # noqa: E402

ERA, SHEET, DATASET = "1901", "1901-p01", "atlas-1901-test"
WIDTH, HEIGHT = 1400, 1000
SCALE = 0.1  # meters per sheet pixel
THETA = math.radians(3.0)
E0, N0 = 231500.0, 903200.0
KNOWN = [SCALE * math.cos(THETA), SCALE * math.sin(THETA), E0,
         SCALE * math.sin(THETA), -SCALE * math.cos(THETA), N0]
NEAT = [[20, 20], [1380, 20], [1380, 980], [20, 980], [20, 20]]
AREA_PX = [[20, 20], [1010, 20], [1010, 980], [20, 980], [20, 20]]
PAPER = (244, 236, 214)
INK = (50, 40, 30)


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def lots() -> list[list[list[int]]]:
    """Each lot's outline along the middle of its drawn lines. Streets run across at y 440 to 540 and
    down at x 660 to 760; the four blocks run to the neatline."""
    out = []
    # north-west block: five front lots on the cross street, three rear lots, one rear line slanted
    for x0, x1 in zip([20, 140, 260, 380, 500], [140, 260, 380, 500, 660]):
        out.append(rect(x0, 230, x1, 440))
    out.append([[20, 20], [200, 20], [240, 230], [20, 230], [20, 20]])
    out.append([[200, 20], [420, 20], [420, 230], [240, 230], [200, 20]])
    out.append(rect(420, 20, 660, 230))
    # north-east block: four deep lots, the last cut in two
    for x0, x1 in zip([760, 900, 1040], [900, 1040, 1180]):
        out.append(rect(x0, 20, x1, 440))
    out.append(rect(1180, 20, 1380, 230))
    out.append(rect(1180, 230, 1380, 440))
    # south-west block: four front lots, two rear lots
    for x0, x1 in zip([20, 180, 340, 500], [180, 340, 500, 660]):
        out.append(rect(x0, 540, x1, 760))
    out.append(rect(20, 760, 330, 980))
    out.append(rect(330, 760, 660, 980))
    # south-east block: three deep lots; the line at x 950 is broken (a scan gap)
    for x0, x1 in zip([760, 950, 1150], [950, 1150, 1380]):
        out.append(rect(x0, 540, x1, 980))
    return out


BUILDINGS = [  # (box, fill): pink brick and yellow frame, each inside its lot, not touching its lines
    ((40, 280, 120, 380), (232, 168, 168)),
    ((160, 300, 240, 400), (236, 214, 128)),
    ((540, 260, 630, 360), (232, 168, 168)),
    ((800, 120, 870, 260), (236, 214, 128)),
    ((220, 580, 300, 700), (232, 168, 168)),
    ((1000, 600, 1100, 720), (236, 214, 128)),
    ((60, 800, 200, 900), (232, 168, 168)),
]
NAMES = [  # invented owners, written in lots
    ((150, 245), "Testowner A"), ((280, 410), "Fixture B."), ((40, 90), "Q. Example"),
    ((780, 300), "Sample C"), ((360, 900), "Madeup Heirs"), ((780, 870), "R. Notreal"),
    ((1200, 120), "Placeholder"),
]
NUMBERS = [((70, 250), "4250"), ((520, 400), "3,180"), ((950, 380), "12"), ((560, 600), "6000")]


def px_to_m(px, py):
    a, b, c, d, e, f = KNOWN
    return a * px + b * py + c, d * px + e * py + f


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def draw_sheet() -> Image.Image:
    im = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    dr = ImageDraw.Draw(im)
    for box, fill in BUILDINGS:
        dr.rectangle(box, fill=fill, outline=INK, width=2)
    for ring in lots():
        dr.line([tuple(p) for p in ring], fill=INK, width=3, joint="curve")
    dr.rectangle((20, 20, 1380, 980), outline=INK, width=4)
    dr.rectangle((947, 700, 953, 702), fill=PAPER)  # a 3-pixel break in one lot line
    font = ImageFont.load_default(size=15)
    small = ImageFont.load_default(size=11)
    for xy, text in NAMES:
        dr.text(xy, text, fill=INK, font=font)
    for xy, text in NUMBERS:
        dr.text(xy, text, fill=INK, font=small)
    dr.text((80, 478), "FIRST STREET", fill=INK, font=font)
    dr.text((680, 150), "SECOND", fill=INK, font=font)
    im = im.filter(ImageFilter.GaussianBlur(0.6))  # a scan's soft edges
    rng = np.random.default_rng(1901)
    a = np.asarray(im).astype(np.int16)
    grain = rng.integers(-6, 7, size=(HEIGHT // 4, WIDTH // 4), dtype=np.int16)
    a += np.kron(grain, np.ones((4, 4), np.int16))[..., None]  # paper grain, in 4-pixel blocks to keep the file small
    ys, xs = rng.integers(25, HEIGHT - 25, 300), rng.integers(25, WIDTH - 25, 300)
    a[ys, xs] = 90  # dust specks
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def main() -> None:
    for sub in ("store", "manifest", "atlas", "sheets", "areas", "transcription", "checks"):
        shutil.rmtree(HERE / sub, ignore_errors=True)
    store = HERE / "store"
    ip = store / f"atlas-{ERA}" / DATASET / f"{SHEET}.png"
    ip.parent.mkdir(parents=True)
    draw_sheet().save(ip, optimize=True)

    (HERE / "manifest").mkdir()
    row = {"url": "https://example.org/p01.png",  # the sheet's image_url: its master copy "fetched_at": "2026-12-07T12:00:00Z", "sha256": sha(ip),
           "bytes": ip.stat().st_size, "store_path": ip.relative_to(store).as_posix(), "dataset": DATASET,
           "sheet": SHEET, "title": "Test plate 1", "via": "curl"}
    (HERE / "manifest" / f"atlas-{ERA}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

    eds = {"editions": [{"era": ERA, "year": int(ERA), "dataset": DATASET, "publisher": "Test Publisher",
                         "title": "Test atlas", "catalog_url": "https://example.org/atlas",
                         "sheets": [{"sheet": SHEET, "plate": "1", "kind": "map", "title": "Test plate 1",
                                     "image_url": "https://example.org/p01.png",
                                     "catalog_url": "https://example.org/p01"}]}]}
    (HERE / "atlas").mkdir()
    (HERE / "atlas" / "editions.json").write_text(json.dumps(eds, indent=2) + "\n", encoding="utf-8")

    # the placement, fitted on points of the known transform, as landmap.georef writes it
    corners = [(20, 20), (1380, 20), (1380, 980), (20, 980), (700, 500)]
    cps = []
    for n, (px, py) in enumerate(corners, 1):
        x, y = px_to_m(px, py)
        cps.append({"px": px, "py": py, "x": round(x, 3), "y": round(y, 3), "intersection": f"Test {n} & Test {n}"})
    fitted = F.fit(cps, "affine")
    placement = {"sheet": SHEET, "era": ERA, "image": {"width": WIDTH, "height": HEIGHT, "sha256": row["sha256"]},
                 "control_points": [dict(p, residual_m=round(r, 3)) for p, r in zip(cps, fitted.residuals_m)],
                 "transform": fitted.transform_json(), "residual_m": round(fitted.residual_m, 3),
                 "neatline_px": NEAT, "footprint": F.footprint(fitted, NEAT),
                 "placed_by": "fixture", "placed_at": "2026-12-07"}
    sp = HERE / "sheets" / ERA / f"{SHEET}.json"
    sp.parent.mkdir(parents=True)
    sp.write_text(json.dumps(placement, indent=2) + "\n", encoding="utf-8")

    area = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"id": "area-t1", "label": "Test area"},
         "geometry": ring_px_to_wgs84(fitted, AREA_PX)}]}
    (HERE / "areas").mkdir()
    (HERE / "areas" / "areas.geojson").write_text(json.dumps(area, indent=2) + "\n", encoding="utf-8")

    area_poly = Polygon(AREA_PX)
    known = [{"ring_px": r, "in_area": area_poly.contains(Polygon(r).representative_point())} for r in lots()]
    (HERE / "known.json").write_text(json.dumps(
        {"to_map": KNOWN, "width": WIDTH, "height": HEIGHT, "area": "area-t1", "lots": known,
         "buildings_px": [list(b) for b, _ in BUILDINGS]}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
