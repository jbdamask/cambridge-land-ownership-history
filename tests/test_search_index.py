"""The search index (spec acceptance 7 and 12, rule 1): addresses, streets and owners drawn at random from
the fixture's city rows and traced lots return their lots.

Draws use a fixed seed so a failure repeats; every value is read from fixture files, none written here.
"""
import csv
import json
import random
import shutil
from pathlib import Path

import pytest

from landmap.build import __main__ as B
from landmap.build import search

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
SEED = 20261207
DRAWS = 12


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _build(data: Path, out: Path) -> dict:
    B.run(data, STORE, out, log=lambda *_: None)
    return _load(out / "search.json")


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    _build(DATA, out)
    return out


@pytest.fixture(scope="module")
def idx(out):
    return _load(out / "search.json")


def _city_rows():
    rows = [json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l]
    row = next(r for r in rows if r["dataset"].startswith("city-property-fy"))
    with open(STORE / row["store_path"], encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _today_lots(out):
    return {f["properties"]["lot"] for f in _load(out / "eras" / "today" / "lots.geojson")["features"]}


def _condo_classes():
    return set(_load(DATA / "city" / "condo-classes.json")["building_classes"])


def _draw(items):
    items = sorted(items)
    return random.Random(SEED).sample(items, min(DRAWS, len(items)))


def test_an_address_returns_today_s_lot_there(idx, out):
    lots = _today_lots(out)
    pairs = {(r["Address"], r["GISID"]) for r in _city_rows() if r["Address"].strip() and r["GISID"] in lots}
    assert len(pairs) >= DRAWS
    for address, lot in _draw(pairs):
        hits = search.lookup(idx, address)["addresses"]
        assert lot in {h["lot"] for h in hits}, address
        assert all(len(h["center"]) == 2 for h in hits)
    assert {a["lot"] for a in idx["addresses"]} <= lots


def test_a_street_returns_every_lot_on_it(idx, out):
    lots = _today_lots(out)
    on = {}
    for r in _city_rows():
        words = r["Address"].split()
        if r["GISID"] in lots and len(words) > 1 and any(c.isdigit() for c in words[0]):
            on.setdefault(" ".join(words[1:]), set()).add(r["GISID"])
    assert len(on) >= 3
    for street in _draw(on):
        hits = search.lookup(idx, street.upper())["streets"]
        assert len(hits) == 1, street
        assert on[street] <= set(hits[0]["lots"])
        w, s, e, n = hits[0]["bbox"]
        assert w < e and s < n


def test_a_today_owner_returns_its_lots_and_units(idx):
    classes = _condo_classes()
    condo_lots = {r["GISID"] for r in _city_rows() if r["PropertyClass"] in classes}
    mailing = tuple(p.casefold() for p in _load(DATA / "city" / "mailing-contacts.json")["prefixes"])
    want = {}
    for r in _city_rows():
        if r["PropertyClass"] in classes or not r["Owner_Name"].strip():
            continue  # a condominium building's own row is never an owner
        if r["Owner_Name"].lstrip().casefold().startswith(mailing):
            continue  # a mailing contact is not an owner (docs/DATA.md)
        unit = r["Unit"].strip()
        want.setdefault(r["Owner_Name"], set()).add((r["GISID"], unit) if r["GISID"] in condo_lots else (r["GISID"], None))
    assert len(want) >= DRAWS
    for name in _draw(want):
        hits = search.lookup(idx, name)["owners"]
        assert len(hits) == 1 and hits[0]["spelling"] == name
        rows = [row for row in hits[0]["rows"] if row["era"] == "today"]
        assert len(rows) == 1
        got = {(lot, None) for lot in rows[0]["lots"]} | {tuple(u) for u in rows[0]["units"]}
        assert want[name] <= got, name
        assert rows[0]["today_addresses"]


def _shown_names(out):
    """(era, name, lot or name point id, kind) for every traced lot and name point whose owner is shown."""
    found = []
    for e in _load(out / "eras.json")["eras"]:
        if e["kind"] != "atlas":
            continue
        shown = {f["properties"]["lot"] for f in _load(out / "eras" / e["era"] / "lots.geojson")["features"]
                 if f["properties"]["shade"] == "owner"}
        for f in _load(DATA / "transcription" / e["era"] / "lots.geojson")["features"]:
            p = f["properties"]
            item = p["lot"] if p["kind"] == "lot" else p["id"]
            if p["name"] and item in shown:
                found.append((e["era"], p["name"], item, p["kind"]))
    return found


def test_a_past_owner_returns_its_era_lots_and_today_s_addresses(idx, out):
    found = _shown_names(out)
    assert {k for *_, k in found} == {"lot", "name_point"}, "the fixture shows a traced lot and a name point"
    overlap = _load(out / "overlap.json")
    for era, name, item, kind in found:
        hits = search.lookup(idx, name.lower())["owners"]
        assert len(hits) == 1
        rows = [r for r in hits[0]["rows"] if r["era"] == era]
        assert rows and item in rows[0]["lots"]
        if kind == "lot":
            assert [t for t, eras in overlap.items() if item in {x["lot"] for x in eras.get(era, [])}]
        assert rows[0]["today_addresses"], (era, item)


def _eras_of(out, kind):
    return [e for e in _load(out / "eras.json")["eras"] if e["kind"] == kind and e["era"] != "today"]


def _listed(out, era, lot):
    return [t for t, eras in _load(out / "overlap.json").items() if lot in {x["lot"] for x in eras.get(era, [])}]


def test_a_deed_era_owner_returns_its_era_lots_and_today_s_addresses(idx, out):
    """A deed era's owner is the first grantee of the deed in force, as the deed spells it (data/deeds/)."""
    found = []
    for e in _eras_of(out, "deed"):
        sources = _load(out / "eras" / e["era"] / "sources.json")
        for f in _load(out / "eras" / e["era"] / "lots.geojson")["features"]:
            p = f["properties"]
            if p["kind"] == "lot" and p["shade"] == "owner":
                deed = _load(DATA / "deeds" / f"{sources[p['source']]['deed']}.json")
                found.append((e["era"], deed["grantees"][0], p["lot"]))
    assert len({era for era, *_ in found}) >= 2, "the fixture shows owners in two deed eras"
    for era, name, lot in found:
        hits = search.lookup(idx, name.upper())["owners"]
        assert len(hits) == 1 and hits[0]["spelling"] == name
        rows = [r for r in hits[0]["rows"] if r["era"] == era]
        assert len(rows) == 1 and lot in rows[0]["lots"], (era, name)
        assert _listed(out, era, lot) and rows[0]["today_addresses"], (era, lot)


def test_a_2014_or_2020_owner_returns_its_era_lots_and_today_s_addresses(idx, out):
    """Owners of the 2014 and 2020 eras, drawn from those years' property files in the fixture store."""
    mailing = tuple(p.casefold() for p in _load(DATA / "city" / "mailing-contacts.json")["prefixes"])
    config = {e["era"]: e for e in _load(DATA / "city" / "eras.json")["eras"]}
    manifest = [json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l]
    eras = [e["era"] for e in _eras_of(out, "city")]
    assert {"2014", "2020"} <= set(eras)
    for era in eras:
        prop = config[era]["property"]
        row = next(r for r in manifest if r["dataset"] == prop["dataset"] and r["store_path"].endswith(prop["file"]))
        shown = {f["properties"]["lot"] for f in _load(out / "eras" / era / "lots.geojson")["features"]
                 if f["properties"]["shade"] == "owner"}
        want = {}
        with open(STORE / row["store_path"], encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                name, lot = r[prop["owner"]], r[prop["lot_id"]]
                if (not name.strip() or name in prop["no_value"] or lot not in shown
                        or name.lstrip().casefold().startswith(mailing)):
                    continue
                want.setdefault(name, set()).add(lot)
        assert len(want) >= 5, era
        for name in _draw(want):
            hits = search.lookup(idx, name.lower())["owners"]
            assert len(hits) == 1, (era, name)
            rows = [r for r in hits[0]["rows"] if r["era"] == era]
            assert len(rows) == 1, (era, name)
            assert want[name] <= set(rows[0]["lots"]), (era, name)
            if any(_listed(out, era, lot) for lot in want[name]):
                assert rows[0]["today_addresses"], (era, name)


def test_one_spelling_in_two_eras_is_flagged_same_name_not_confirmed(idx, tmp_path):
    assert not any(o["same_name_not_confirmed"] for o in idx["owners"] if len({r["era"] for r in o["rows"]}) < 2)
    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    area = _load(data / "areas" / "areas.geojson")["features"][0]["properties"]["id"]
    for p in sorted((data / "checks").glob("*.json")):
        c = _load(p)
        c["areas_done"] = [area]
        p.write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
    both = _build(data, tmp_path / "build")
    flagged = [o for o in both["owners"] if o["same_name_not_confirmed"]]
    assert flagged, "the fixture holds one spelling in two eras"
    for o in both["owners"]:
        eras = [r["era"] for r in o["rows"]]
        assert o["same_name_not_confirmed"] == (len(set(eras)) > 1)
        # one owner record per era: rows are never merged across eras
        assert len({r["owner"] for r in o["rows"]}) == len(o["rows"])
        assert all(r["owner"].startswith(r["era"] + ":") for r in o["rows"])


def test_no_match_returns_nothing(idx):
    assert search.lookup(idx, "zzzz no such place or name zzzz") == {"addresses": [], "streets": [], "owners": []}
