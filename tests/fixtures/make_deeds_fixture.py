"""Write the deed eras fixture over the today fixture's ground: four chains of title, their deeds with page
images, crops and checks, saved registry search pages, and one recorded plan placed and traced.

Run from the repo root to regenerate: .venv/bin/python tests/fixtures/make_deeds_fixture.py

What it holds (bead cambridge-land-ownership-history-67h), for the fixture's deed eras 1940 and 1960, every
chain on a today's lot inside the fixture area:
- 168-47: a chain ending before 1930 whose owner changes between 1940 and 1960, drawn on the 2014 parcel
  (`line_2014`): every deed after each era's deed describes the same premises.
- 168-48: a deed of 1935 that cites a recorded plan; its lot on that plan is traced and checked, so 1940 and
  1960 both show its grantee on the plan lot (`plan_lots`), and that one deed links the two eras' owners. The
  deed before it was found in the grantor index.
- 168-52: registered land, followed through certificates of title; the 1945 certificate's reading failed its
  check, so it does not count yet: 1960 waits on it, and 1940 waits on the 1928 certificate because the
  2014 line runs through the one that does not count.
- 168-51: a chain that ends with no online link at a deed of 1958 found by name search: 1940 is fog with a
  note listing every deed opened and every search page, 1960 shows the 1958 grantee on the 2014 parcel.
The other lots in the area have no chain and show "not yet transcribed".

Every name here is invented; none is in the city's data. The plan lot is drawn from today's fixture parcel
only to place it over that ground; a real plan lot is traced from its plan.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from shapely.geometry import Polygon, mapping, shape  # noqa: E402

from landmap.georef import fit as F  # noqa: E402

DATA = HERE / "data"
STORE = HERE / "store"
FETCHED = "2026-12-07T14:00:00Z"
DATE = "2026-12-07"
READER, CHECKER, WALKER = "fixture-deed-reader", "fixture-deed-checker", "fixture-walker"
PLAN = "plan-512-33"
PLAN_SCALE = 0.1  # meters per plan pixel
PLAN_SIZE = (700, 600)
PLAN_RESIDUAL = 0.4
SEARCH_URL = "https://example.org/registry/search"


def rec(book, page):
    return {"office": "recorded", "book": book, "page": page, "certificate": None}


def cert(n):
    return {"office": "registered", "book": None, "page": None, "certificate": n}


# deed id -> what its pages say. `pages`: which image page each field is written on (default 1).
DEEDS = {
    # 168-47
    "rec-53750-198": dict(office="recorded", instrument="deed", book="53750", page="198", recorded="2009-10-29",
                          grantors=["Ida M. Testerson", "Carl J. Testerson"], grantees=["Walter K. Fixturly"],
                          cites=[rec("24000", "100")], premises="same"),
    "rec-24000-100": dict(office="recorded", instrument="deed", book="24000", page="100", recorded="1950-06-01",
                          grantors=["Orrin B. Samplewood"], grantees=["Ida M. Testerson", "Carl J. Testerson"],
                          cites=[rec("4800", "50")], premises="same"),
    "rec-4800-50": dict(office="recorded", instrument="deed", book="4800", page="50", recorded="1925-03-02",
                        grantors=["Lyman R. Oldfixture"], grantees=["Orrin B. Samplewood"],
                        cites=[rec("3000", "1")], premises="same"),
    # 168-48
    "rec-25494-271": dict(office="recorded", instrument="deed", book="25494", page="271", recorded="1973-04-17",
                          grantors=["Mabel F. Grantwell"], grantees=["Norris T. Deedmore"],
                          cites=[rec("6100", "12")], premises="changed"),
    "rec-6100-12": dict(office="recorded", instrument="deed", book="6100", page="12", recorded="1935-05-10",
                        grantors=["Silas P. Plotkeeper"], grantees=["Mabel F. Grantwell"], cites=[],
                        premises="changed", plans=[{"sheet": PLAN, "as_written": "Plan Book 512, Plan 33"}],
                        pages={"premises": 2, "plans": 2}),
    "rec-4700-8": dict(office="recorded", instrument="deed", book="4700", page="8", recorded="1924-11-03",
                       grantors=["Ansel V. Firstowner"], grantees=["Silas P. Plotkeeper"], cites=[],
                       premises="unclear"),
    # 168-52, registered land
    "reg-934-187": dict(office="registered", instrument="deed", book="934", page="187", document="553311",
                        certificate="112233", recorded="1980-06-16", grantors=["Hollis D. Landcourt"],
                        grantees=["Petra L. Registerly"], cites=[cert("98765")], premises="same"),
    "cert-98765": dict(office="registered", instrument="certificate", book=None, page=None, certificate="98765",
                       recorded="1945-02-01", grantors=["Ruth E. Oldcert"], grantees=["Hollis D. Landcourt"],
                       cites=[cert("41200")], premises="same"),
    "cert-41200": dict(office="registered", instrument="certificate", book=None, page=None, certificate="41200",
                       recorded="1928-09-14", grantors=["Amos G. Decreeholder"], grantees=["Ruth E. Oldcert"],
                       cites=[], premises="same"),
    # 168-51
    "reg-1230-180": dict(office="registered", instrument="deed", book="1230", page="180", document="771200",
                         certificate=None, recorded="2000-12-01", grantors=["Vera N. Searchley"],
                         grantees=["Quincy H. Latterday"], cites=[], premises="same"),
    "rec-9800-77": dict(office="recorded", instrument="deed", book="9800", page="77", recorded="1958-04-22",
                        grantors=["Basil W. Unknownprior"], grantees=["Vera N. Searchley"], cites=[],
                        premises="same"),
}
FAILED = {"cert-98765": "grantees"}  # the checker's verdict on this field failed: the deed does not count

SEARCHES = {  # store file name -> (query as submitted, what the page shows)
    "168-48-s01.html": ({"Search Type": "Grantor Index", "Last Name": "Plotkeeper", "Party Type": "Grantee",
                         "From Date": "1896-01-01", "To Date": "1935-05-10"}, "One entry: Book 4700 Page 8."),
    "168-51-s01.html": ({"Search Type": "Name Search", "Last Name": "Searchley", "Party Type": "Grantee",
                         "From Date": "1951-01-01", "To Date": "2000-12-01"}, "One entry: Book 9800 Page 77."),
    "168-51-s02.html": ({"Search Type": "Name Search", "Last Name": "Unknownprior", "Party Type": "Grantee",
                         "From Date": "1951-01-01", "To Date": "1958-04-22"}, "No entries."),
}

CHAINS = {
    "168-47": {
        "start": ["53750/198"], "pids": ["13177"],
        "links": [("rec-53750-198", "city_book_page", None, []), ("rec-24000-100", "cited", "rec-53750-198", []),
                  ("rec-4800-50", "cited", "rec-24000-100", [])],
        "end": {"reason": "before_1930", "note": "Book 4800 Page 50 was recorded before 1930.", "searched": []},
        "line_2014": {"lot": "168-47", "note": "Every deed since 1925 conveys the same premises."},
        "verdict": {"links": "pass", "line_2014": "pass", "line_1930": None, "plan_lots": None},
    },
    "168-48": {
        "start": ["25494/271"], "pids": ["13178"],
        "links": [("rec-25494-271", "city_book_page", None, []), ("rec-6100-12", "cited", "rec-25494-271", []),
                  ("rec-4700-8", "grantor_index", "rec-6100-12", ["registry/registry-search/168-48-s01.html"])],
        "end": {"reason": "before_1930", "note": "Book 4700 Page 8 was recorded before 1930.", "searched": []},
        "plan_lots": {"rec-6100-12": f"{PLAN}-0001"},
        "verdict": {"links": "pass", "line_2014": None, "line_1930": None, "plan_lots": "pass"},
    },
    "168-52": {
        "start": ["934/187"], "pids": ["13182"],
        "links": [("reg-934-187", "city_book_page", None, []), ("cert-98765", "cited", "reg-934-187", []),
                  ("cert-41200", "cited", "cert-98765", [])],
        "end": {"reason": "before_1930", "note": "Certificate 41200 was entered before 1930.", "searched": []},
        "line_2014": {"lot": "168-52", "note": "Every document since 1928 conveys the same premises."},
        "verdict": {"links": "pass", "line_2014": "pass", "line_1930": None, "plan_lots": None},
    },
    "168-51": {
        "start": ["1230/180"], "pids": ["13181"],
        "links": [("reg-1230-180", "city_book_page", None, []),
                  ("rec-9800-77", "name_search", "reg-1230-180", ["registry/registry-search/168-51-s01.html"])],
        "end": {"reason": "no_online_link", "note": "The 1958 deed cites no earlier deed, and a name search for "
                                                    "its grantor as grantee finds none.",
                "searched": ["registry/registry-search/168-51-s02.html"]},
        "line_2014": {"lot": "168-51", "note": "The 2000 deed conveys the same premises as the 1958 deed."},
        "verdict": {"links": "pass", "line_2014": "pass", "line_1930": None, "plan_lots": None},
    },
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def font(size=18):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow built without FreeType
        return ImageFont.load_default()


def dump(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def where_words(d: dict) -> str:
    return f"Book {d['book']} Page {d['page']}" if d.get("book") else f"Certificate of Title No. {d['certificate']}"


def cite_words(c: dict) -> str:
    return f"Book {c['book']} Page {c['page']}" if c.get("book") else f"Certificate No. {c['certificate']}"


def deed_pages(did: str, d: dict) -> tuple[list[Image.Image], dict]:
    """The deed's page images and, for each field read, where it is written: field -> (page, box)."""
    on = d.get("pages", {})
    n_pages = max([1, *on.values()])
    ims = [Image.new("RGB", (900, 700), (250, 248, 240)) for _ in range(n_pages)]
    draws = [ImageDraw.Draw(im) for im in ims]
    y = {i: 40 for i in range(1, n_pages + 1)}
    boxes = {}

    def write(field, text, page=1):
        dr = draws[page - 1]
        x0, y0, x1, y1 = dr.textbbox((40, y[page]), text, font=font())
        dr.text((40, y[page]), text, font=font(), fill=(30, 30, 30))
        y[page] += 60
        if field:
            boxes[field] = (page, [x0 - 4, y0 - 4, x1 + 4, y1 + 4])

    write(None, "FIXTURE REGISTRY OF DEEDS")
    write("book_page", where_words(d))
    write("recorded", f"Received and recorded {d['recorded']}")
    write("grantors", "; ".join(d["grantors"]))
    write(None, "grant to")
    write("grantees", "; ".join(d["grantees"]))
    if d["cites"]:
        write("cites", "being the same premises conveyed by " + ", ".join(cite_words(c) for c in d["cites"]))
    if d.get("plans"):
        write("plans", "shown as lot 1 on " + ", ".join(p["as_written"] for p in d["plans"]), on.get("plans", 1))
    write("premises", {"same": "the premises are the same as conveyed before",
                       "changed": "the premises are bounded anew as described here",
                       "unclear": "the premises are described by abutters"}[d["premises"]], on.get("premises", 1))
    return ims, boxes


def parcel_m(ml: str):
    rows = [json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l]
    row = next(r for r in rows if r["dataset"].startswith("city-parcels-fy"))
    fc = json.loads((STORE / row["store_path"]).read_text(encoding="utf-8"))
    import shapely

    g = shape(next(f for f in fc["features"] if f["properties"]["ML"] == ml)["geometry"])
    return shapely.transform(g, lambda c: np.column_stack(F.from_wgs84(c[:, 0], c[:, 1])))


def plan(manifest: dict[str, list]) -> None:
    """The recorded plan: its image in the store, its placement, its traced lot and the lot's check."""
    import shapely

    lot_m = parcel_m("168-48").buffer(-0.4).simplify(0.2)
    c = lot_m.centroid
    w, h = PLAN_SIZE
    x0, y0 = c.x - w / 2 * PLAN_SCALE, c.y + h / 2 * PLAN_SCALE
    to_map = [PLAN_SCALE, 0.0, x0, 0.0, -PLAN_SCALE, y0]
    to_px = [1 / PLAN_SCALE, 0.0, -x0 / PLAN_SCALE, 0.0, -1 / PLAN_SCALE, y0 / PLAN_SCALE]

    def px(x, y):
        return [round((x - x0) / PLAN_SCALE, 1), round((y0 - y) / PLAN_SCALE, 1)]

    ring_px = [px(x, y) for x, y in lot_m.exterior.coords]
    im = Image.new("RGB", (w, h), (236, 240, 246))
    dr = ImageDraw.Draw(im)
    dr.rectangle((10, 10, w - 10, h - 10), outline=(20, 30, 60), width=3)
    dr.line([tuple(p) for p in ring_px], fill=(20, 30, 60), width=2)
    dr.text((20, 20), "FIXTURE PLAN BOOK 512 PLAN 33", font=font(), fill=(20, 30, 60))
    dr.text(tuple(px(c.x, c.y)), "LOT 1", font=font(), fill=(20, 30, 60))
    dest = STORE / "registry" / "registry-plans" / PLAN / "p01.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "PNG", optimize=True)
    digest = sha(dest)
    manifest["168-48"].append({
        "url": f"https://example.org/registry/plans/{PLAN}/p01.png", "fetched_at": FETCHED, "sha256": digest,
        "bytes": dest.stat().st_size, "store_path": str(dest.relative_to(STORE)), "dataset": "registry-plans",
        "sheet": None, "title": "Fixture registry of deeds, Plan Book 512 Plan 33, image page 1", "via": "chrome",
        "deed": PLAN, "image_page": 1, "query": None})

    corners = [(10, 10), (w - 10, 10), (w - 10, h - 10), (10, h - 10)]
    push = [(1, -1), (-1, 1), (1, 1), (-1, -1)]
    cps = []
    for (cx, cy), (dx, dy) in zip(corners, push):
        x, y = F.apply("affine", to_map, cx, cy)
        r = PLAN_RESIDUAL / np.sqrt(2)
        cps.append({"px": cx, "py": cy, "x": round(float(x + dx * r), 3), "y": round(float(y + dy * r), 3),
                    "intersection": f"Fixture plan corner {len(cps) + 1}", "residual_m": PLAN_RESIDUAL})
    neat = [[10, 10], [w - 10, 10], [w - 10, h - 10], [10, h - 10], [10, 10]]
    foot = Polygon([tuple(float(v) for v in F.to_wgs84(*F.apply("affine", to_map, x, y))) for x, y in neat])
    dump(DATA / "sheets" / "plans" / f"{PLAN}.json", {
        "sheet": PLAN, "era": "plans", "image": {"width": w, "height": h, "sha256": digest},
        "control_points": cps, "transform": {"kind": "affine", "to_map": to_map, "to_pixel": to_px},
        "residual_m": PLAN_RESIDUAL, "neatline_px": neat,
        "footprint": mapping(shapely.set_precision(foot, 1e-7)), "placed_by": "fixture-placer", "placed_at": DATE})

    lot_wgs = shapely.transform(lot_m, lambda c: np.column_stack(F.to_wgs84(c[:, 0], c[:, 1])))
    lot_wgs = Polygon([[round(float(x), 7), round(float(y), 7)] for x, y in lot_wgs.exterior.coords])
    dump(DATA / "transcription" / "plans" / "lots.geojson", {"type": "FeatureCollection", "features": [{
        "type": "Feature", "geometry": mapping(lot_wgs), "properties": {
            "kind": "lot", "lot": f"{PLAN}-0001", "sheet": PLAN, "status": "traced", "polygon_px": ring_px,
            "reading": 0, "name": None, "crop": None, "crop_box_px": None, "tracer": "fixture-tracer",
            "reader": None}}]})
    dump(DATA / "checks" / "plans.json", {"era": "plans", "verdicts": [{
        "lot": f"{PLAN}-0001", "reading": 0, "name": None, "line": "pass", "checker": "fixture-checker",
        "date": DATE, "note": "Fixture verdict: the traced line follows the plan's line for lot 1."}],
        "areas_done": []})


def main() -> None:
    for p in (DATA / "chains", DATA / "checks" / "deeds", DATA / "checks" / "chains", DATA / "deeds" / "crops",
              DATA / "sheets" / "plans", DATA / "transcription" / "plans", STORE / "registry"):
        shutil.rmtree(p, ignore_errors=True)
    for p in list((DATA / "deeds").glob("*-*.json")) + list((DATA / "manifest").glob("registry-*.jsonl")):
        p.unlink()
    (DATA / "checks" / "plans.json").unlink(missing_ok=True)

    manifest: dict[str, list] = {lot: [] for lot in CHAINS}
    owner_of = {link[0]: lot for lot, c in CHAINS.items() for link in c["links"]}

    for did, d in DEEDS.items():
        ims, boxes = deed_pages(did, d)
        office = "registry-registered" if d["office"] == "registered" else "registry-recorded"
        images = []
        for n, im in enumerate(ims, 1):
            dest = STORE / "registry" / office / did / f"p{n:02d}.png"
            dest.parent.mkdir(parents=True, exist_ok=True)
            im.save(dest, "PNG", optimize=True)
            images.append({"store_path": str(dest.relative_to(STORE)), "sha256": sha(dest), "image_page": n})
            manifest[owner_of[did]].append({
                "url": f"https://example.org/registry/{did}/p{n:02d}.png", "fetched_at": FETCHED,
                "sha256": images[-1]["sha256"], "bytes": dest.stat().st_size, "store_path": images[-1]["store_path"],
                "dataset": office, "sheet": None, "title": f"Fixture registry of deeds, {where_words(d)}, image page {n}",
                "via": "chrome", "deed": did, "image_page": n, "query": None})
        crops = {}
        for field, (page, box) in boxes.items():
            rel = f"data/deeds/crops/{did}-{field}-1-r1.png"
            dest = HERE / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            ims[page - 1].crop(tuple(box)).save(dest, "PNG", optimize=True)
            crops[field] = [{"path": rel, "image_page": page, "box_px": box}]
        dump(DATA / "deeds" / f"{did}.json", {
            "deed": did, "office": d["office"], "instrument": d["instrument"], "book": d.get("book"),
            "page": d.get("page"), "document": d.get("document"), "certificate": d.get("certificate"),
            "images": images, "reading": 1, "grantors": d["grantors"], "grantees": d["grantees"],
            "recorded": d["recorded"], "cites": d["cites"], "premises": d["premises"], "plans": d.get("plans", []),
            "crops": crops, "reader": READER, "note": None})
        verdict = {f: "pass" for f in ("grantors", "grantees", "recorded", "book_page", "cites", "premises", "plans")}
        if did in FAILED:
            verdict[FAILED[did]] = "fail"
        dump(DATA / "checks" / "deeds" / f"{did}.json", {"deed": did, "verdicts": [{
            "reading": 1, **verdict, "checker": CHECKER, "date": DATE,
            "note": "Fixture verdict: each field compared with its crop and the page image."}]})

    for name, (query, shows) in SEARCHES.items():
        dest = STORE / "registry" / "registry-search" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        rows = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in query.items())
        dest.write_text(f"<!DOCTYPE html><html><head><title>Fixture search</title></head><body><table>{rows}"
                        f"</table><p>{shows}</p></body></html>\n", encoding="utf-8")
        manifest[name.rsplit("-s", 1)[0]].append({
            "url": SEARCH_URL, "fetched_at": FETCHED, "sha256": sha(dest), "bytes": dest.stat().st_size,
            "store_path": str(dest.relative_to(STORE)), "dataset": "registry-search", "sheet": None,
            "title": f"Fixture registry of deeds, {query['Search Type']}", "via": "chrome", "deed": None,
            "image_page": None, "query": query})

    plan(manifest)

    for lot, c in CHAINS.items():
        dump(DATA / "chains" / f"{lot}.json", {
            "lot": lot,
            "start": {"dataset": "city-property-fy2027", "pids": c["pids"], "book_page": c["start"], "unit_deed": None},
            "links": [{"deed": d, "found_by": how, "from": frm, "searched": s, "note": None}
                      for d, how, frm, s in c["links"]],
            "end": c["end"], "line_2014": c.get("line_2014"), "line_1930": c.get("line_1930"),
            "plan_lots": c.get("plan_lots", {}), "walker": WALKER, "date": DATE})
        dump(DATA / "checks" / "chains" / f"{lot}.json", {"lot": lot, "verdicts": [{
            **c["verdict"], "checker": CHECKER, "date": DATE,
            "note": "Fixture verdict: each link and line compared with its pages."}]})
        mp = DATA / "manifest" / f"registry-{lot}.jsonl"
        mp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in manifest[lot]), encoding="utf-8")


if __name__ == "__main__":
    main()
