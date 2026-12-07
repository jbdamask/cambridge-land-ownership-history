"""The today era (spec acceptance 2 and 3), built from the fixture cut of the city's FY2027 files.

Every case-specific value (class names, placeholder text, area ids) is read from fixture data files, never
written here (spec check 1).
"""
import csv
import hashlib
import json
import re
from pathlib import Path

import pytest
from shapely.geometry import shape

from landmap.build import today

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
FORBIDDEN = json.loads((FIX / "forbidden.json").read_text(encoding="utf-8"))


def _manifest():
    return [json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l]


def _row(dataset_prefix, suffix):
    return next(r for r in _manifest() if r["dataset"].startswith(dataset_prefix) and r["store_path"].endswith(suffix))


def _csv_rows():
    p = STORE / _row("city-property-fy", ".csv")["store_path"]
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _parcels():
    p = STORE / _row("city-parcels-fy", ".geojson")["store_path"]
    return json.loads(p.read_text(encoding="utf-8"))["features"]


def _condo_classes():
    return set(json.loads((DATA / "city" / "condo-classes.json").read_text(encoding="utf-8"))["building_classes"])


def _mailing_prefixes():
    return json.loads((DATA / "city" / "mailing-contacts.json").read_text(encoding="utf-8"))["prefixes"]


def _is_mailing(v):
    return bool(v) and any(v.lstrip().upper().startswith(p.upper()) for p in _mailing_prefixes())


def _shown(v):
    """An owner or co-owner field as the map should show it: None when empty or a mailing contact."""
    return None if not v or _is_mailing(v) else v


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    today.build(DATA, STORE, out)
    d = out / "eras" / "today"
    load = lambda name: json.loads((d / name).read_text(encoding="utf-8"))
    return {
        "dir": out,
        "lots": load("lots.geojson")["features"],
        "owners": load("owners.json"),
        "sources": load("sources.json"),
        "notes": load("notes.json"),
    }


def test_fixture_store_matches_its_manifest():
    for row in _manifest():
        body = (STORE / row["store_path"]).read_bytes()
        assert hashlib.sha256(body).hexdigest() == row["sha256"], row["store_path"]
        assert len(body) == row["bytes"]


def test_every_parcel_shows_an_owner_the_condominium_shade_or_fog_with_a_note(built):
    """Acceptance 2."""
    prop = _row("city-property-fy", ".csv")
    parcels = _parcels()
    lots = built["lots"]
    assert len(lots) == len(parcels)
    assert sorted(f["properties"]["lot"] for f in lots) == sorted(f["properties"]["ML"] for f in parcels)
    shades = {f["properties"]["shade"] for f in lots}
    assert shades == {"owner", "condo", "fog"}, "the fixture holds all three cases"
    for f in lots:
        p = f["properties"]
        assert f["geometry"]["type"] in ("Polygon", "MultiPolygon")
        if p["shade"] == "owner":
            assert p["owner"] in built["owners"] and p["owner"] in p["owners"]
            for oid in p["owners"]:
                assert oid in built["owners"] and oid.startswith("today:")
            src = built["sources"][p["source"]]
            assert src["kind"] == "city" and src["dataset"] == prop["dataset"]
            assert src["fetched_at"] == prop["fetched_at"] and src["url"] == prop["url"]
            assert src["store_path"] == prop["store_path"]
            assert isinstance(src["fiscal_year"], int)
            assert src["name"] == built["owners"][p["owner"]]["name"]
            assert p["note"] is None
        elif p["shade"] == "condo":
            assert p["owner"] is None
            assert "units" in built["sources"][p["source"]]
        else:
            assert p["owner"] is None and p["source"] is None
            note = built["notes"][p["note"]]
            assert note["text"] and note["searched"]
            assert all(s["dataset"] and s["url"] for s in note["searched"])


def test_every_note_carries_a_listed_reason_and_its_sentence_as_result(built):
    """docs/DATA.md notes.json and "Gap log": the reason is a code in data/gaps/reasons.json, and the one
    searched entry's result is that code's sentence, read from data."""
    reasons = json.loads((DATA / "gaps" / "reasons.json").read_text(encoding="utf-8"))["reasons"]
    rows = _csv_rows()
    by_lot = {f["properties"]["lot"]: f["properties"] for f in built["lots"]}
    unit_notes = {u["note"] for f in built["lots"] if f["properties"]["shade"] == "condo"
                  for u in built["sources"][f["properties"]["source"]]["units"] if u["note"]}
    assert built["notes"] and unit_notes
    for nid, note in built["notes"].items():
        assert note["reason"] in reasons, nid
        assert [s["result"] for s in note["searched"]] == [reasons[note["reason"]]], nid
        if nid in unit_notes:
            assert note["reason"] == today.NO_UNIT_NAME, nid
            continue
        p = by_lot[nid.split(":", 1)[1]]
        lot_rows = [r for r in rows if r["GISID"] == p["lot"]]
        if p["shade"] == "condo":
            assert note["reason"] == today.NO_UNIT, nid
        elif not lot_rows:
            assert note["reason"] == today.NO_ROW, nid
        else:
            assert note["reason"] == today.NO_NAME, nid
    assert any(n["reason"] == today.NO_ROW for n in built["notes"].values()), "the fixture holds a lot with no row"


def test_fixture_reasons_match_the_gap_log(built):
    """The fixture's sentences are the gap log's own, so the fixture build writes what make build writes."""
    real = json.loads((FIX.parent.parent / "data" / "gaps" / "reasons.json").read_text(encoding="utf-8"))["reasons"]
    fixture = json.loads((DATA / "gaps" / "reasons.json").read_text(encoding="utf-8"))["reasons"]
    for code in (today.NO_ROW, today.NO_NAME, today.NO_UNIT, today.NO_UNIT_NAME):
        assert fixture[code] == real[code], code


def test_build_stops_without_reasons_json(tmp_path):
    data = tmp_path / "data"
    for name in ("manifest", "city", "areas"):
        (data / name).mkdir(parents=True)
        for p in (DATA / name).iterdir():
            (data / name / p.name).write_bytes(p.read_bytes())
    with pytest.raises(SystemExit, match="reasons.json"):
        today.build(data, STORE, tmp_path / "out")


def test_every_owner_record_has_its_sources(built):
    for oid, rec in built["owners"].items():
        assert oid == f"today:{rec['name']}" and rec["era"] == "today"
        assert rec["sources"]
        for sid in rec["sources"]:
            src = built["sources"][sid]
            assert src["name"] == rec["name"] and src["fetched_at"] and src["dataset"]


def test_every_unit_of_a_condominium_is_listed(built):
    """Acceptance 3: each unit row of a condominium building, with its name and unit as the city writes them.
    A unit row that names no owner is listed too, with name null and a note; it is never dropped."""
    classes = _condo_classes()
    rows = _csv_rows()
    condo_lots = {r["GISID"] for r in rows if r["PropertyClass"] in classes}
    assert len(condo_lots) >= 2
    by_lot = {f["properties"]["lot"]: f["properties"] for f in built["lots"]}
    unnamed = 0
    for lot in condo_lots:
        assert by_lot[lot]["shade"] == "condo"
        expected = sorted((r["Unit"], str(_shown(r["Owner_Name"])), _shown(r["Owner_CoOwnerName"])) for r in rows
                          if r["GISID"] == lot and r["Unit"] and r["PropertyClass"] not in classes)
        units = built["sources"][by_lot[lot]["source"]]["units"]
        assert expected and sorted((u["unit"], str(u["name"]), u["co_owner"]) for u in units) == expected
        for u in units:
            src = built["sources"][u["source"]]
            assert (src["unit"], src["name"]) == (u["unit"], u["name"])
            if u["name"] is None:
                unnamed += 1
                note = built["notes"][u["note"]]
                assert u["note"] == u["source"] and note["reason"] == today.NO_UNIT_NAME
                assert f"unit {u['unit']}" in note["text"] and lot in note["text"]
                assert not [o for o in built["owners"].values() if [lot, u["unit"]] in o["units"]]
            else:
                assert u["note"] is None
                assert [lot, u["unit"]] in built["owners"][f"today:{u['name']}"]["units"]
    assert unnamed >= 1, "the fixture holds a unit whose row names no owner"


def test_a_unit_whose_owner_field_is_a_mailing_contact_is_listed_with_no_owner_named(built):
    """The fixture's unit whose owner field is a mailing contact: listed with no owner, a note saying the row
    holds only a mailing contact, and the contact's text nowhere in the built files."""
    classes = _condo_classes()
    rows = [r for r in _csv_rows() if r["Unit"] and r["PropertyClass"] not in classes and _is_mailing(r["Owner_Name"])]
    assert rows, "the fixture must hold a unit whose owner field is a mailing contact"
    by_lot = {f["properties"]["lot"]: f["properties"] for f in built["lots"]}
    text = "\n".join(p.read_text(encoding="utf-8") for p in built["dir"].rglob("*") if p.is_file())
    for r in rows:
        units = built["sources"][by_lot[r["GISID"]]["source"]]["units"]
        mine = [u for u in units if u["unit"] == r["Unit"]]
        assert len(mine) == 1 and mine[0]["name"] is None and mine[0]["co_owner"] is None
        assert "mailing contact" in built["notes"][mine[0]["note"]]["text"]
        assert built["sources"][mine[0]["source"]]["pid"] == r["PID"]
        assert r["Owner_Name"] not in text


def test_a_parcel_with_several_owners_lists_them_all(built):
    classes = _condo_classes()
    rows = _csv_rows()
    by_lot = {f["properties"]["lot"]: f["properties"] for f in built["lots"]}
    several = 0
    for lot in {r["GISID"] for r in rows} - {r["GISID"] for r in rows if r["PropertyClass"] in classes}:
        names = {r["Owner_Name"] for r in rows if r["GISID"] == lot and _shown(r["Owner_Name"])}
        assert {built["owners"][o]["name"] for o in by_lot[lot]["owners"]} == names
        several += len(names) > 1
    assert several >= 1, "the fixture holds a parcel with several owners"


def test_placeholder_owner_text_never_appears_in_built_output(built):
    """Acceptance 3: the city's placeholder owner text is nowhere in what the map shows."""
    fixture_text = (STORE / _row("city-property-fy", ".csv")["store_path"]).read_text(encoding="utf-8-sig")
    files = [p for p in built["dir"].rglob("*") if p.is_file()]
    assert files
    for text in FORBIDDEN["placeholder_owner_texts"]:
        assert text in fixture_text, "the fixture must hold the placeholder for this test to mean anything"
        for p in files:
            assert text not in p.read_text(encoding="utf-8"), p


def _values(obj, key, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, str):
                out.append(v)
            _values(v, key, out)
    elif isinstance(obj, list):
        for v in obj:
            _values(v, key, out)
    return out


def test_a_mailing_contact_is_never_shown_as_a_co_owner(built):
    """C/O, ATTN and % co-owner values (data/city/mailing-contacts.json) are mailing contacts, not owners."""
    rows = _csv_rows()
    contacts = {r["Owner_CoOwnerName"] for r in rows if _is_mailing(r["Owner_CoOwnerName"])}
    assert contacts, "the fixture must hold a mailing-contact co-owner for this test to mean anything"
    kept = [r["Owner_CoOwnerName"] for r in rows if _shown(r["Owner_CoOwnerName"])]
    files = [p for p in built["dir"].rglob("*") if p.is_file()]
    shown = []
    for p in files:
        obj = json.loads(p.read_text(encoding="utf-8"))
        shown += _values(obj, "co_owner", []) + _values(obj, "name", [])
    assert shown and not [v for v in shown if _is_mailing(v)]
    text = "\n".join(p.read_text(encoding="utf-8") for p in files)
    for c in contacts:
        assert c not in text, c
    assert set(_values(built["sources"], "co_owner", [])) <= set(kept)


def test_an_owner_field_holding_a_mailing_contact_is_read_as_empty():
    """A lot whose only owner field is a mailing contact is fog with a note; such a unit is listed with no owner
    named and a note, as is a unit whose owner field is empty."""
    classes = _condo_classes()
    rows = _csv_rows()
    prop = _row("city-property-fy", ".csv")
    prefixes = tuple(p.casefold() for p in _mailing_prefixes())
    condo_lots = {r["GISID"] for r in rows if r["PropertyClass"] in classes}
    lot = next(r["GISID"] for r in rows if r["GISID"] not in condo_lots and r["Owner_Name"])
    for prefix in _mailing_prefixes():
        era = today._Era(prop, 2027, today._reasons(DATA), prefixes)
        changed = [dict(r, Owner_Name=f"{prefix} {r['Owner_Name']}") for r in rows if r["GISID"] == lot]
        p = era.lot(lot, changed, classes)
        assert p["shade"] == "fog" and p["owner"] is None and p["owners"] == [], prefix
        assert "mailing contact" in era.notes[p["note"]]["text"]
        assert era.notes[p["note"]]["reason"] == today.NO_NAME
        assert not era.owners

    # A condominium whose units all name owners in the fixture, with one unit's owner field changed.
    condo = next(lot for lot in sorted(condo_lots)
                 if all(_shown(r["Owner_Name"]) for r in rows if r["GISID"] == lot and r["Unit"]
                        and r["PropertyClass"] not in classes))
    units = [r for r in rows if r["GISID"] == condo and r["Unit"] and r["PropertyClass"] not in classes]
    first = units[0]["PID"]
    for owner, says in ((f"{_mailing_prefixes()[0]} {units[0]['Owner_Name']}", "mailing contact"), ("", "empty")):
        era = today._Era(prop, 2027, today._reasons(DATA), prefixes)
        changed = [dict(r, Owner_Name=owner) if r["PID"] == first else r for r in rows if r["GISID"] == condo]
        p = era.lot(condo, changed, classes)
        assert p["shade"] == "condo" and p["note"] is None
        listed = era.sources[p["source"]]["units"]
        assert len(listed) == len(units)
        gone = [u for u in listed if u["unit"] == units[0]["Unit"]]
        assert len(gone) == 1 and gone[0]["name"] is None, says
        note = era.notes[gone[0]["note"]]
        assert says in note["text"] and note["reason"] == today.NO_UNIT_NAME
        assert not [u for u in listed if _is_mailing(u["name"])]
        assert not [o for o in era.owners.values() if _is_mailing(o["name"])]
        assert not [o for o in era.owners.values() if [condo, units[0]["Unit"]] in o["units"]]


def _keys(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)
    return out


def test_no_mailing_address_value_or_sale_price_is_kept(built):
    """Spec DECIDED on living owners: the owner's name, unit, dataset and date, and nothing else."""
    keys = set()
    for p in built["dir"].rglob("*"):
        if p.is_file():
            _keys(json.loads(p.read_text(encoding="utf-8")), keys)
    assert not keys & set(FORBIDDEN["owner_fields_never_kept"])
    assert not [k for k in keys if re.search(r"price|value|sale|tax|zip|mail|book|deed", k, re.I)]

    rows = _csv_rows()
    shown = {v.casefold() for r in rows for v in (r["Address"], r["Owner_Name"], r["Owner_CoOwnerName"]) if v}
    text = "\n".join(p.read_text(encoding="utf-8") for p in built["dir"].rglob("*") if p.is_file())
    checked = 0
    for r in rows:
        for field in ("Owner_Address", "Owner_Address2", "BookPage", "SaleDate"):
            v = r[field]
            if len(v) < 6 or v == "NULL" or any(v.casefold() in s for s in shown):
                continue
            assert v not in text, (field, r["PID"])
            checked += 1
    assert checked > 10


def test_lots_take_their_area_from_data(built):
    areas = json.loads((DATA / "areas" / "areas.geojson").read_text(encoding="utf-8"))["features"]
    polys = {a["properties"]["id"]: shape(a["geometry"]) for a in areas}
    inside = [f for f in built["lots"] if f["properties"]["area"]]
    assert 0 < len(inside) < len(built["lots"])
    for f in built["lots"]:
        pt = shape(f["geometry"]).representative_point()
        hits = [aid for aid, g in polys.items() if g.contains(pt)]
        assert f["properties"]["area"] == (hits[0] if hits else None)


def test_city_outline_is_written(built):
    city = json.loads((built["dir"] / "city.geojson").read_text(encoding="utf-8"))
    assert len(city["features"]) == 1
    f = city["features"][0]
    assert f["geometry"]["type"] in ("Polygon", "MultiPolygon")
    assert f["properties"]["dataset"] == _row("city-boundary", ".geojson")["dataset"]


def test_report_counts_add_up(built):
    r = today.report(DATA, built["dir"])
    assert r["parcels"] == len(_parcels()) == r["owners"] + r["condominiums"] + r["fog"]
    assert r["units"] == sum(len(built["sources"][f["properties"]["source"]]["units"])
                             for f in built["lots"] if f["properties"]["shade"] == "condo")
    assert [a["parcels"] for a in r["areas"]] == [sum(1 for f in built["lots"] if f["properties"]["area"])]
