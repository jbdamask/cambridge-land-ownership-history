"""Write the past eras fixture over the today fixture's ground: two editions (1854 and 1873), one small
synthetic sheet image each with its manifest, a placement per sheet, traced lots, name crops and checks.

Run from the repo root to regenerate: .venv/bin/python tests/fixtures/make_eras_fixture.py

What it holds (bead cambridge-land-ownership-history-xhi):
- 1873 is done for the fixture area (data/checks/1873.json areas_done). Its five lots: one with no name
  (fog); one over most of a today's parcel and one sliver neighbor whose overlap with that parcel covers
  at least 10% of it but vanishes when shrunk by the sheet's placement error (the rule 8 case); and one
  whose spelling also appears in 1854.
  1873 also holds one name point (a name written with no lot line around it), read and checked, on ground
  in the area that no lot covers (bead cambridge-land-ownership-history-g3e).
- 1854 has one lot, traced and checked, inside the fixture area but with no area done in 1854, so its
  ground shows "not yet transcribed".
Every owner name here is invented; none is in the city's data. The lot shapes are drawn from today's
fixture parcels only to place them over that ground; a real atlas lot is traced from its sheet.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from shapely.geometry import Polygon, mapping, shape  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from landmap.georef import fit as F  # noqa: E402

DATA = HERE / "data"
STORE = HERE / "store"
FETCHED = "2026-12-07T12:00:00Z"
CHECKED = "2026-12-07"

# Each sheet: era, the known placement (meters per pixel, rotation), image size, and the placement error
# its control points are given (RMS of the fitted residuals, meters).
SHEETS = {
    "1854": {"scale": 0.15, "theta": -2.0, "size": (1600, 1280), "residual": 1.5},
    "1873": {"scale": 0.12, "theta": 3.0, "size": (2000, 1600), "residual": 2.0},
}
SLIVER_M = 1.2  # the sliver neighbor's overlap is this wide: under the 1873 placement error of 2.0 m
NAMES = {  # invented spellings; the 1873 and 1854 lots over the same parcel share one
    "shared": "Eben. Testwell",
    "main": "Jas. Exampleby",
    "sliver": "Hon. Z. Sampleton",
    "other": "Mrs. Q. Fixture",
    "point": "Wid. R. Pointwell",  # the 1873 name point's
}
POINT_CLEAR_M = 8.0  # the name point lies at least this far from every 1873 lot


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def to_map(g):
    import shapely

    return shapely.transform(g, lambda c: np.column_stack(F.from_wgs84(c[:, 0], c[:, 1])))


def to_wgs84(g):
    import shapely

    return shapely.transform(g, lambda c: np.column_stack(F.to_wgs84(c[:, 0], c[:, 1])))


def rounded(g, nd=7):
    ring = [[round(float(x), nd), round(float(y), nd)] for x, y in g.exterior.coords]
    return Polygon(ring)


def largest(g):
    if g.geom_type == "Polygon":
        return g
    return max(g.geoms, key=lambda p: p.area)


def parcels_m() -> dict:
    rows = [json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l]
    row = next(r for r in rows if r["dataset"].startswith("city-parcels-fy"))
    fc = json.loads((STORE / row["store_path"]).read_text(encoding="utf-8"))
    return {f["properties"]["ML"]: to_map(shape(f["geometry"])) for f in fc["features"]}


def area_m():
    fc = json.loads((DATA / "areas" / "areas.geojson").read_text(encoding="utf-8"))
    f = fc["features"][0]
    return f["properties"]["id"], to_map(shape(f["geometry"]))


def known(era: str, center) -> list[float]:
    """The sheet's known affine placement, pixels to meters, centered on `center`."""
    s = SHEETS[era]
    t = math.radians(s["theta"])
    w, h = s["size"]
    a, b = s["scale"] * math.cos(t), s["scale"] * math.sin(t)
    d, e = s["scale"] * math.sin(t), -s["scale"] * math.cos(t)
    c = center.x - (a * w / 2 + b * h / 2)
    f = center.y - (d * w / 2 + e * h / 2)
    return [a, b, c, d, e, f]


def control_points(era: str, k: list[float]) -> tuple[list[dict], F.Fit]:
    """Five control points whose map positions are pushed off the known placement, scaled so the fitted
    placement error is the sheet's chosen residual."""
    w, h = SHEETS[era]["size"]
    pix = [(80, 80), (w - 80, 90), (90, h - 80), (w - 90, h - 90), (w // 2, h // 2)]
    push = np.array([[1.0, -0.6], [-0.8, 0.9], [-0.5, -1.1], [0.9, 0.7], [-0.4, 0.2]])

    def pts(scale):
        out = []
        for i, (px, py) in enumerate(pix):
            x, y = F.apply("affine", k, px, py)
            out.append({"px": px, "py": py, "x": round(float(x + scale * push[i, 0]), 3),
                        "y": round(float(y + scale * push[i, 1]), 3),
                        "intersection": f"Fixture point {i + 1}", "residual_m": None})
        return out

    first = F.fit(pts(1.0), "affine")
    final = pts(SHEETS[era]["residual"] / first.residual_m)
    fitted = F.fit(final, "affine")
    return [dict(p, residual_m=round(r, 3)) for p, r in zip(final, fitted.residuals_m)], fitted


def lots_m(parcels: dict) -> dict[str, list[tuple[str, object, str | None]]]:
    """Per era, (role, polygon in meters, name) in serial order."""
    sliver = parcels["168-51"].buffer(SLIVER_M, join_style="mitre")
    main = largest(parcels["168-50"].difference(sliver))
    nameless = largest(parcels["168-53"].buffer(-0.3).difference(sliver))
    shared = parcels["168-38"].buffer(-0.3)
    other = largest(parcels["168-47"].buffer(-0.3).difference(unary_union([shared, sliver, main])))
    return {
        "1873": [("main", main, NAMES["main"]), ("sliver", sliver, NAMES["sliver"]), ("nameless", nameless, None),
                 ("shared", shared, NAMES["shared"]), ("other", other, NAMES["other"])],
        "1854": [("shared", parcels["168-38"].buffer(-0.5), NAMES["shared"])],
    }


def font():
    try:
        return ImageFont.load_default(size=16)
    except TypeError:  # Pillow built without FreeType
        return ImageFont.load_default()


def main() -> None:
    for era in SHEETS:
        for p in (DATA / "sheets" / era, DATA / "transcription" / era, STORE / f"atlas-{era}"):
            shutil.rmtree(p, ignore_errors=True)
        for p in (DATA / "checks" / f"{era}.json", DATA / "manifest" / f"atlas-{era}.jsonl"):
            p.unlink(missing_ok=True)

    parcels = parcels_m()
    area_id, area = area_m()
    center = area.centroid
    by_era = lots_m(parcels)

    # the rule 8 case holds in meters before anything is written
    today_lot = parcels["168-50"]
    sliver = by_era["1873"][1][1]
    overlap = sliver.intersection(today_lot)
    assert overlap.area >= 0.10 * today_lot.area, "the sliver must cover at least 10% of the parcel"
    assert overlap.buffer(-SHEETS["1873"]["residual"]).is_empty, "the sliver must vanish under the error"
    assert by_era["1873"][0][1].intersection(today_lot).buffer(-SHEETS["1873"]["residual"]).area > 0
    for era, lots in by_era.items():
        for role, g, _ in lots:
            assert g.geom_type == "Polygon" and g.is_valid and area.contains(g.representative_point()), (era, role)

    editions = []
    for era in sorted(SHEETS):
        k = known(era, center)
        cps, fitted = control_points(era, k)
        w, h = SHEETS[era]["size"]
        sheet = f"{era}-p01"
        dataset = f"atlas-{era}-fixture"

        # the image: neatline, each lot's outline and the name written on it
        im = Image.new("RGB", (w, h), (243, 234, 210))
        dr = ImageDraw.Draw(im)
        neat = [[20, 20], [w - 20, 20], [w - 20, h - 20], [20, h - 20], [20, 20]]
        dr.rectangle((20, 20, w - 20, h - 20), outline=(50, 38, 25), width=3)
        fnt = font()
        feats, crops = [], []
        for n, (role, g, name) in enumerate(by_era[era], 1):
            lot = f"{sheet}-{n:04d}"
            g = rounded(to_wgs84(g))
            xs, ys = fitted.map_to_pixel(*F.from_wgs84(*np.array(g.exterior.coords).T))
            ring = [[round(float(x), 1), round(float(y), 1)] for x, y in zip(xs, ys)]
            dr.line([tuple(p) for p in ring], fill=(50, 38, 25), width=2)
            box = None
            if name:
                cx, cy = fitted.map_to_pixel(*F.from_wgs84(*np.array(g.representative_point().coords[0])))
                dr.text((float(cx), float(cy)), name, fill=(40, 30, 20), font=fnt, anchor="mm")
                x0, y0, x1, y1 = dr.textbbox((float(cx), float(cy)), name, font=fnt, anchor="mm")
                box = [int(x0) - 4, int(y0) - 4, int(x1) + 4, int(y1) + 4]
                crops.append((lot, box))
            feats.append({"type": "Feature", "geometry": mapping(g), "properties": {
                "kind": "lot", "lot": lot, "sheet": sheet, "status": "traced", "polygon_px": ring, "reading": 1,
                "name": name, "crop": f"data/transcription/{era}/crops/{lot}-r1.png" if name else None,
                "crop_box_px": box, "tracer": "fixture-tracer", "reader": "fixture-reader"}})

        if era == "1873":  # a name written on bare ground in the area, with no lot line around it
            lots_union = unary_union([g for _, g, _ in by_era[era]])
            spot = area.difference(lots_union.buffer(POINT_CLEAR_M)).representative_point()
            px, py = (round(float(v)) for v in fitted.map_to_pixel(spot.x, spot.y))
            item = f"{sheet}-n0001"
            name = NAMES["point"]
            dr.text((px, py), name, fill=(40, 30, 20), font=fnt, anchor="mm")
            x0, y0, x1, y1 = dr.textbbox((px, py), name, font=fnt, anchor="mm")
            box = [int(x0) - 4, int(y0) - 4, int(x1) + 4, int(y1) + 4]
            crops.append((item, box))
            x, y = fitted.pixel_to_map(px, py)
            lon, lat = F.to_wgs84(float(x), float(y))
            feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [
                round(float(lon), 7), round(float(lat), 7)]}, "properties": {
                "kind": "name_point", "id": item, "sheet": sheet, "point_px": [px, py], "reading": 1, "name": name,
                "crop": f"data/transcription/{era}/crops/{item}-r1.png", "crop_box_px": box,
                "reader": "fixture-reader"}})

        ip = STORE / f"atlas-{era}" / dataset / f"{sheet}.png"
        ip.parent.mkdir(parents=True)
        im.save(ip, optimize=True)
        cd = DATA / "transcription" / era / "crops"
        cd.mkdir(parents=True)
        for lot, box in crops:
            im.crop(tuple(box)).save(cd / f"{lot}-r1.png", optimize=True)
        write(DATA / "transcription" / era / "lots.geojson", {"type": "FeatureCollection", "features": feats})
        (DATA / "transcription" / era / "readings.jsonl").write_text("".join(json.dumps({
            "lot": item_id(f), "sheet": sheet, "reading": 1, "name": f["properties"]["name"],
            "crop": f["properties"]["crop"], "crop_box_px": f["properties"]["crop_box_px"],
            "reader": f["properties"]["reader"], "date": CHECKED}) + "\n" for f in feats), encoding="utf-8")

        row = {"url": f"https://example.org/fixture/{sheet}.png", "fetched_at": FETCHED, "sha256": sha(ip),
               "bytes": ip.stat().st_size, "store_path": ip.relative_to(STORE).as_posix(), "dataset": dataset,
               "sheet": sheet, "title": f"Fixture atlas {era}, plate 1", "via": "curl"}
        (DATA / "manifest" / f"atlas-{era}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

        image = {"width": w, "height": h, "sha256": row["sha256"]}
        write(DATA / "sheets" / era / f"{sheet}.json", {
            "sheet": sheet, "era": era, "image": image, "control_points": cps,
            "transform": fitted.transform_json(), "residual_m": round(fitted.residual_m, 3),
            "neatline_px": neat, "footprint": F.footprint(fitted, neat),
            "placed_by": "fixture", "placed_at": CHECKED})

        verdicts = [{"lot": item_id(f), "reading": 1, "name": "pass",
                     "line": "pass" if f["properties"]["kind"] == "lot" else None,
                     "checker": "fixture-checker", "date": CHECKED, "note": "Fixture verdict."} for f in feats]
        write(DATA / "checks" / f"{era}.json", {"era": era, "verdicts": verdicts,
                                                 "areas_done": [area_id] if era == "1873" else []})
        editions.append({"era": era, "year": int(era), "dataset": dataset, "publisher": "Fixture Publisher",
                         "title": f"Fixture atlas {era}", "catalog_url": f"https://example.org/fixture/{era}",
                         "sheets": [{"sheet": sheet, "plate": "1", "kind": "map", "title": f"Fixture plate 1, {era}",
                                     "image_url": row["url"], "catalog_url": f"https://example.org/fixture/{sheet}"}]})
    write(DATA / "atlas" / "editions.json", {"editions": editions})


def item_id(f: dict) -> str:
    """A lot's id, or a name point's (docs/DATA.md "Transcription")."""
    return f["properties"].get("lot") or f["properties"]["id"]


def write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
