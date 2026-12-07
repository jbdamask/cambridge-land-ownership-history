"""The lot details on the owner card (bead cambridge-land-ownership-history-arm.39; docs/DATA.md "Lot details").

- Every lot of each city era in data/city/details.json has a record in eras/<era>/details.json, and each
  record holds what that lot's own rows in the named copy give, read here from the copy independently.
- The drawn area is the lot's polygons' area in EPSG:26986.
- No sale price, value, tax or owner's mailing address is kept: no config header names one, and no such
  value of the fixture copies appears anywhere in the whole fixture build (acceptance of the bead).

The lots are drawn from the fixture build, never named here.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import random
import re
from pathlib import Path

import pytest
import shapely
from shapely.geometry import shape

from landmap import paths
from landmap.build import __main__ as build_main
from landmap.build import details, geo

FIX = Path(__file__).resolve().parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
SEED = random.randrange(1 << 30)
RNG = random.Random(SEED)
NEVER = re.compile(r"price|value|tax|zip|mail|owner", re.I)


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


MANIFEST = [json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l]
ENTRIES = _load(DATA / "city" / "details.json")["eras"]


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("build")
    build_main.run(DATA, STORE, out, log=lambda *_: None)
    return out


def _unwrap(v):
    return v[2:-1] if v and v.startswith('="') and v.endswith('"') else v


def _cell(e, r, role):
    h = e[role]
    v = _unwrap(r.get(h)) if h else None
    v = " ".join(v.split()) if v else None
    return None if not v or v in e["no_value"] else v


def _copy_rows(built: Path, e: dict) -> tuple[dict, list[dict]]:
    d = _load(built / "eras" / e["era"] / "details.json")
    with open(STORE / d["source"]["store_path"], encoding="utf-8-sig", newline="") as f:
        return d, list(csv.DictReader(f))


@pytest.mark.parametrize("e", ENTRIES, ids=lambda e: e["era"])
def test_every_lot_has_its_own_rows_details(built, e):
    d, rows = _copy_rows(built, e)
    feats = geo.features(built, e["era"])
    lots = {f["properties"]["lot"]: f["properties"] for f in feats if f["properties"]["kind"] == "lot"}
    assert set(d["lots"]) == set(lots)
    src = next(r for r in MANIFEST if r["store_path"] == d["source"]["store_path"])
    if e["file"]:
        assert src["store_path"].endswith("/" + e["file"])
    else:
        own = {s["store_path"] for s in _load(built / "eras" / e["era"] / "sources.json").values()
               if s["kind"] == "city" and not s.get("name_from")}
        assert src["store_path"] in own
    for k in ("dataset", "title", "url", "store_path", "fetched_at"):
        assert d["source"][k] == src[k]

    checked = 0
    for lot in sorted(lots, key=lambda _: RNG.random()):
        mine = [r for r in rows if _cell(e, r, "lot_id") == lot]
        own = [r for r in mine if not _cell(e, r, "unit")] or ([] if lots[lot]["shade"] == "condo" else mine)
        rec = d["lots"][lot]
        want = lambda role: list(dict.fromkeys(v for r in own for v in [_cell(e, r, role)] if v))
        assert rec["addresses"] == want("address"), (SEED, lot)
        assert rec["classes"] == want("property_class"), (SEED, lot)
        assert rec["land_area"] == want("land_area"), (SEED, lot)
        assert rec["pids"] == want("pid"), (SEED, lot)
        sales = []
        for r in own:
            date, bp = _cell(e, r, "sale_date"), _cell(e, r, "book_page")
            if date:
                date = dt.datetime.strptime(date, e["sale_date_format"]).date().isoformat()
            if (date or bp) and {"date": date, "book_page": bp} not in sales:
                sales.append({"date": date, "book_page": bp})
        assert rec["sales"] == sales, (SEED, lot)
        checked += bool(mine)
    assert checked >= 1, e["era"]


@pytest.mark.parametrize("e", ENTRIES, ids=lambda e: e["era"])
def test_the_drawn_area_is_the_lots_polygons_in_meters(built, e):
    d = _load(built / "eras" / e["era"] / "details.json")
    feats = [f for f in geo.features(built, e["era"]) if f["properties"]["kind"] == "lot"]
    lot = RNG.choice(sorted({f["properties"]["lot"] for f in feats}))
    g = shapely.union_all(list(geo.to_map([shape(f["geometry"]) for f in feats if f["properties"]["lot"] == lot])))
    assert d["lots"][lot]["drawn_m2"] == pytest.approx(g.area, abs=0.1), (SEED, lot)
    assert d["parcels"]["dataset"].startswith("city-parcels-fy")


def _keys(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)
    return out


def test_no_config_reads_a_price_value_tax_or_mailing_column():
    for p in (DATA / "city" / "details.json", paths.DATA_DIR / "city" / "details.json"):
        for e in _load(p)["eras"]:
            headers = [e[k] for k in details.HEADERS if e[k]]
            assert not [h for h in headers if NEVER.search(h)], (p, e["era"], headers)


def test_no_sale_price_or_mailing_address_appears_anywhere_in_the_build(built):
    """Every file of a whole fixture build: no key names a price, value, tax or mailing address, and no sale
    price or owner address of the fixture's city copies appears in the text."""
    files = [p for p in built.rglob("*") if p.is_file() and p.suffix in (".json", ".geojson")]
    keys = set()
    for p in files:
        _keys(_load(p), keys)
    assert not [k for k in keys if re.search(r"price|value|tax|zip|mail", k, re.I)], keys
    text = "\n".join(p.read_text(encoding="utf-8") for p in files)
    # an owner who lives on the lot has the lot's own address as mailing address: that address is shown as the
    # lot's, never as the owner's
    shown = {m.casefold() for m in re.findall(r'"(?:address|addresses)":\["?([^"\]]*)', text)}
    shown |= {m.casefold() for m in re.findall(r'"address":"([^"]*)"', text)}
    checked = 0
    for row in MANIFEST:
        if not row["store_path"].endswith(".csv"):
            continue
        with open(STORE / row["store_path"], encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                for h, v in r.items():
                    v = _unwrap(v)
                    if not h or not v or not re.search(r"saleprice|sale price|owner_address|mailing", h, re.I):
                        continue
                    if re.fullmatch(r"[\d.]+", v) and float(v) < 100000:
                        continue  # a small number (a nominal $1 sale, a zero) matches other text by chance
                    if len(v) < 8 or any(v.casefold() in s for s in shown):
                        continue
                    assert v not in text, (row["store_path"], h, v)
                    checked += 1
    assert checked >= 10
