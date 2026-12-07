"""Write the georeferencing fixture: a synthetic atlas sheet drawn through a known transform, a tiny
made-up street set, two editions, manifests and one placed sheet.

Run from the repo root to regenerate: .venv/bin/python tests/fixtures/georef/make_fixture.py
Every street name here is invented; none is in the city's data.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from landmap.georef import fit as F  # noqa: E402

# The known placement: X = a*px + b*py + c, Y = d*px + e*py + f (EPSG:26986 meters).
SCALE = 0.8  # meters per sheet pixel
THETA = math.radians(4.0)
E0, N0 = 232000.0, 902500.0
KNOWN = [SCALE * math.cos(THETA), SCALE * math.sin(THETA), E0,
         SCALE * math.sin(THETA), -SCALE * math.cos(THETA), N0]
WIDTH, HEIGHT = 800, 600
NEATLINE = [[20, 20], [780, 20], [780, 580], [20, 580], [20, 20]]


def px_to_m(px, py):
    a, b, c, d, e, f = KNOWN
    return a * px + b * py + c, d * px + e * py + f


def m_to_px(x, y):
    a, b, c, d, e, f = KNOWN
    det = a * e - b * d
    dx, dy = x - c, y - f
    return (e * dx - b * dy) / det, (-d * dx + a * dy) / det


def streets_m() -> dict[str, list[list[tuple[float, float]]]]:
    """Each street as polylines in meters, each split in two segments like the city's centerlines."""
    s: dict[str, list[list[tuple[float, float]]]] = {}
    # four streets running across the sheet, four running down it, all in sheet pixels first
    across = {"Alpha St": 120, "Beta St": 250, "Gamma St": 380, "Delta St": 500}
    down = {"Kappa Ave": 110, "Lambda Ave": 300, "Sigma Ave": 520, "Tau Ave": 700}
    for name, py in across.items():
        line = [px_to_m(x, py) for x in (0, 410, WIDTH)]
        s[name] = [line[:2], line[1:]]
    for name, px in down.items():
        line = [px_to_m(px, y) for y in (0, 310, HEIGHT)]
        s[name] = [line[:2], line[1:]]
    # a diagonal road, and a court that loops off Alpha St and meets it twice
    s["Omega Rd"] = [[px_to_m(40, 560), px_to_m(400, 320)], [px_to_m(400, 320), px_to_m(760, 80)]]
    s["Zeta Ct"] = [[px_to_m(560, 120), px_to_m(560, 60), px_to_m(640, 60)], [px_to_m(640, 60), px_to_m(640, 120)]]
    return s


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def row(url, path: Path, store: Path, dataset, sheet, title):
    return {"url": url, "fetched_at": "2026-12-07T12:00:00Z", "sha256": sha(path), "bytes": path.stat().st_size,
            "store_path": path.relative_to(store).as_posix(), "dataset": dataset, "sheet": sheet,
            "title": title, "via": "curl"}


def main() -> None:
    for sub in ("store", "manifest", "atlas", "sheets"):
        shutil.rmtree(HERE / sub, ignore_errors=True)
    store = HERE / "store"
    streets = streets_m()

    # street set, WGS84 with no crs member, as the city publishes it
    feats = []
    for name, parts in streets.items():
        for i, part in enumerate(parts):
            lon, lat = F.to_wgs84([p[0] for p in part], [p[1] for p in part])
            coords = [[round(float(a), 9), round(float(b), 9)] for a, b in zip(lon, lat)]
            feats.append({"type": "Feature", "properties": {"ID": f"{name}_{i}", "Street": name, "Alias": None},
                          "geometry": {"type": "LineString", "coordinates": coords}})
    sp = store / "city" / "city-streets" / "streets.geojson"
    sp.parent.mkdir(parents=True)
    sp.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, indent=1) + "\n", encoding="utf-8")

    # the sheet: streets drawn through the known transform, a neatline and the names
    im = Image.new("RGB", (WIDTH, HEIGHT), (244, 236, 214))
    dr = ImageDraw.Draw(im)
    dr.rectangle((20, 20, 780, 580), outline=(40, 30, 20), width=3)
    for name, parts in streets.items():
        for part in parts:
            dr.line([m_to_px(*p) for p in part], fill=(60, 45, 30), width=7)
        mx, my = m_to_px(*parts[0][-1])
        dr.text((mx + 6, my + 6), name.upper(), fill=(60, 45, 30))
    ip = store / "atlas-1901" / "atlas-1901-test" / "1901-p01.png"
    ip.parent.mkdir(parents=True)
    im.save(ip, optimize=True)
    tp = ip.with_name("1901-title.png")
    Image.new("RGB", (120, 90), (244, 236, 214)).save(tp)

    man = HERE / "manifest"
    man.mkdir()
    (man / "city.jsonl").write_text(json.dumps(row("https://example.org/streets.geojson", sp, store, "city-streets",
                                                   None, "Test street centerlines")) + "\n", encoding="utf-8")
    (man / "atlas-1901.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
        row("https://example.org/1901/p01.png", ip, store, "atlas-1901-test", "1901-p01", "Test plate 1"),
        row("https://example.org/1901/title.png", tp, store, "atlas-1901-test", "1901-title", "Test title page"),
    ]), encoding="utf-8")

    sheet = lambda sid, plate, kind: {"sheet": sid, "plate": plate, "kind": kind, "title": f"Test {sid}",  # noqa: E731
                                      "image_url": f"https://example.org/{sid}.png",
                                      "catalog_url": f"https://example.org/{sid}"}
    eds = {"editions": [
        {"era": "1901", "year": 1901, "dataset": "atlas-1901-test", "publisher": "Test Publisher",
         "title": "Test atlas 1901", "catalog_url": "https://example.org/1901",
         "sheets": [sheet("1901-title", None, "title"), sheet("1901-p01", "1", "map"),
                    sheet("1901-p02", "2", "map"), sheet("1901-p03", "3", "map")]},
        {"era": "1902", "year": 1902, "dataset": "atlas-1902-test", "publisher": "Test Publisher",
         "title": "Test atlas 1902", "catalog_url": "https://example.org/1902",
         "sheets": [sheet("1902-p01", "1", "map")]},
    ]}
    (HERE / "atlas").mkdir()
    (HERE / "atlas" / "editions.json").write_text(json.dumps(eds, indent=2) + "\n", encoding="utf-8")
    (HERE / "known.json").write_text(json.dumps(
        {"to_map": KNOWN, "width": WIDTH, "height": HEIGHT, "neatline_px": NEATLINE}, indent=2) + "\n",
        encoding="utf-8")

    # place 1901-p01 with the tool itself, so status has one placed sheet
    def georef(*args):
        subprocess.run([sys.executable, "-m", "landmap.georef", *args, "--data", str(HERE), "--store", str(store),
                        "--out", str(HERE / "out")], cwd=ROOT, check=True, env={"BEADS_ACTOR": "fixture", "PATH": ""})

    for a, b in [("Alpha St", "Kappa Ave"), ("Alpha St", "Tau Ave"), ("Delta St", "Kappa Ave"),
                 ("Delta St", "Tau Ave"), ("Beta St", "Lambda Ave")]:
        x, y = F.from_wgs84(*F.to_wgs84(*_meet(streets, a, b)))
        px, py = m_to_px(x, y)
        georef("add-point", "1901-p01", f"{px:.3f}", f"{py:.3f}", "--intersection", f"{a} & {b}")
    georef("neatline", "1901-p01", *[f"{x},{y}" for x, y in NEATLINE[:-1]])
    georef("fit", "1901-p01")
    shutil.rmtree(HERE / "out", ignore_errors=True)


def _meet(streets, a, b):
    from shapely.geometry import MultiLineString

    p = MultiLineString(streets[a]).intersection(MultiLineString(streets[b]))
    return p.x, p.y


if __name__ == "__main__":
    main()
