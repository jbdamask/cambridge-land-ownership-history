"""The 2014 and 2020 eras (spec acceptance 26), built from the fixture cuts of the city's FY2015 and FY2021 files.

Every header, class and placeholder is read from the fixture's data/city/eras.json and data files, never written
here (spec check 1). Expected owners and units are worked out from the fixture copies by the rules in
docs/DATA.md "Past city eras", independently of the build's code.
"""
import csv
import json
import re
from pathlib import Path

import pytest

from landmap.build import city_eras, today

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
FORBIDDEN = json.loads((FIX / "forbidden.json").read_text(encoding="utf-8"))


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


ERAS = _load(DATA / "city" / "eras.json")["eras"]
MANIFEST = [json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l]
REASONS = _load(DATA / "gaps" / "reasons.json")["reasons"]
PREFIXES = _load(DATA / "city" / "mailing-contacts.json")["prefixes"]


def _row(dataset: str, file: str) -> dict:
    return next(r for r in MANIFEST if r["dataset"] == dataset and r["store_path"].endswith("/" + file))


def _csv(dataset: str, file: str) -> list[dict]:
    with open(STORE / _row(dataset, file)["store_path"], encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _rows(e: dict) -> list[dict]:
    p = e["property"]
    return _csv(p["dataset"], p["file"])


def _parcels(e: dict) -> list[dict]:
    return _load(STORE / _row(e["parcels"]["dataset"], e["parcels"]["file"])["store_path"])["features"]


def _is_mailing(v):
    return bool(v) and any(v.lstrip().upper().startswith(x.upper()) for x in PREFIXES)


def _cell(e, row, role):
    h = e["property"][role]
    v = row.get(h) if h else None
    return None if v is None or v in e["property"]["no_value"] or not v.strip() else v


def _shown(e, row, role):
    v = _cell(e, row, role)
    return None if _is_mailing(v) else v


def _is_unit_row(e, row):
    cu = e.get("condo_units")
    return row[e["property"]["property_class"]] in cu["classes"] if cu else False


def _unit(e, row):
    cu = e.get("condo_units")
    if cu:
        return row[cu["unit"]] or None if _is_unit_row(e, row) else None
    return _cell(e, row, "unit")


def _by_lot(e):
    out = {}
    for r in _rows(e):
        out.setdefault(r[e["property"]["lot_id"]], []).append(r)
    return out


def _condo_lots(e) -> set[str]:
    cls = e["property"]["property_class"]
    out = set()
    for lot, rows in _by_lot(e).items():
        if any(r[cls] in e["condo_building_classes"] for r in rows):
            out.add(lot)
        elif e.get("condo_units") and rows and all(_is_unit_row(e, r) for r in rows):
            out.add(lot)
    return out


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    city_eras.build(DATA, STORE, out)
    eras = {}
    for e in ERAS:
        d = out / "eras" / e["era"]
        eras[e["era"]] = {"dir": d, "lots": _load(d / "lots.geojson")["features"], "owners": _load(d / "owners.json"),
                          "sources": _load(d / "sources.json"), "notes": _load(d / "notes.json")}
    return {"dir": out, "eras": eras}


def test_the_fixture_holds_both_eras_and_every_case():
    assert [e["era"] for e in ERAS] == ["2014", "2020"]
    assert any(e.get("condo_units") for e in ERAS) and any(e["condo_building_classes"] for e in ERAS)
    assert any(e["property"]["address_file"] for e in ERAS) and any(e["property"]["no_value"] for e in ERAS)
    for e in ERAS:
        assert 20 <= len(_parcels(e)) <= 30
        assert _condo_lots(e), e["era"]
        assert {f["properties"]["ML"] for f in _parcels(e)} - set(_by_lot(e)), f"{e['era']}: a parcel with no row"


@pytest.mark.parametrize("e", ERAS, ids=lambda e: e["era"])
def test_every_parcel_shows_an_owner_the_condominium_shade_or_fog_with_a_note(built, e):
    """Acceptance 26: the owner from that year's property database, with dataset, fiscal year and fetch date;
    or the condominium shade with its unit owners; or fog with a note. The lot lines are that year's parcels."""
    b = built["eras"][e["era"]]
    prop = _row(e["property"]["dataset"], e["property"]["file"])
    parcels = _parcels(e)
    assert len(b["lots"]) == len(parcels)
    for f, p in zip(b["lots"], parcels):
        assert f["properties"]["lot"] == p["properties"][e["parcels"]["lot_id"]]
        assert f["geometry"] == p["geometry"]
    assert {f["properties"]["shade"] for f in b["lots"]} == {"owner", "condo", "fog"}
    for f in b["lots"]:
        p = f["properties"]
        assert p["kind"] == "lot"
        if p["shade"] == "fog":
            assert p["owner"] is None and p["source"] is None and p["owners"] == []
            note = b["notes"][p["note"]]
            assert note["id"] == f"{e['era']}:{p['lot']}" and note["era"] == e["era"] and note["text"]
            assert note["reason"] in REASONS
            [s] = note["searched"]
            assert s["dataset"] == prop["dataset"] and s["url"] == prop["url"]
            assert s["result"].startswith(REASONS[note["reason"]])
            continue
        srcs = [b["sources"][p["source"]]]
        if p["shade"] == "owner":
            assert p["owner"] == p["owners"][0] and p["note"] is None
            assert all(o in b["owners"] and o.startswith(f"{e['era']}:") for o in p["owners"])
        else:
            assert p["owner"] is None and p["owners"] == []
            units = srcs[0]["units"]
            assert units
            srcs += [b["sources"][u["source"]] for u in units]
        for src in srcs:
            assert src["kind"] == "city" and src["era"] == e["era"]
            assert (src["dataset"], src["url"], src["store_path"]) == (prop["dataset"], prop["url"], prop["store_path"])
            assert src["fetched_at"] == prop["fetched_at"] and src["fiscal_year"] == e["fiscal_year"]


@pytest.mark.parametrize("e", ERAS, ids=lambda e: e["era"])
def test_every_unit_of_a_condominium_is_listed(built, e):
    """Acceptance 3 in a past era: each unit row of the lot, with its owner and unit as the city writes them."""
    b = built["eras"][e["era"]]
    by_lot = _by_lot(e)
    shown = {f["properties"]["lot"]: f["properties"] for f in b["lots"]}
    condos = _condo_lots(e) & set(shown)
    assert condos
    assert {lot for lot, p in shown.items() if p["shade"] == "condo"} == condos
    cls = e["property"]["property_class"]
    key = lambda t: tuple("" if x is None else x for x in t)
    for lot in condos:
        expected = sorted(((_unit(e, r), _shown(e, r, "owner"), _shown(e, r, "co_owner")) for r in by_lot[lot]
                           if _unit(e, r) and r[cls] not in e["condo_building_classes"]), key=key)
        units = b["sources"][shown[lot]["source"]]["units"]
        assert sorted(((u["unit"], u["name"], u["co_owner"]) for u in units), key=key) == expected, lot
        assert len({u["source"] for u in units}) == len(units), f"{lot}: two units share a source id"
        for u in units:
            src = b["sources"][u["source"]]
            assert (src["unit"], src["name"], src["co_owner"]) == (u["unit"], u["name"], u["co_owner"])
            if u["name"] is None:
                assert b["notes"][u["note"]]["reason"] == today.NO_UNIT_NAME and u["note"] == u["source"]
            else:
                assert u["note"] is None
                assert [lot, u["unit"]] in b["owners"][f"{e['era']}:{u['name']}"]["units"]


def test_a_repeated_unit_id_takes_the_building_number(built):
    """docs/DATA.md "Ids": where the row id is the unit (2014's), a repeated unit adds the building number."""
    e = next(x for x in ERAS if x.get("condo_units") and x["condo_units"]["unit"] == x["property"]["pid"])
    b = built["eras"][e["era"]]
    bldg = e["property"]["building"]
    seen = {}
    repeats = 0
    for lot, rows in _by_lot(e).items():
        for r in rows:
            key = (lot, _unit(e, r))
            if key[1] is None:
                continue
            if key in seen:
                repeats += 1
                assert f"{e['era']}:{lot}:{key[1]}:{r[bldg]}" in b["sources"]
            seen[key] = r
    assert repeats >= 1, "the fixture holds a unit id on two rows"


@pytest.mark.parametrize("e", ERAS, ids=lambda e: e["era"])
def test_a_lot_that_is_not_a_condominium_lists_every_owner(built, e):
    b = built["eras"][e["era"]]
    by_lot = _by_lot(e)
    several = 0
    for f in b["lots"]:
        p = f["properties"]
        if p["shade"] != "owner":
            continue
        names = {_shown(e, r, "owner") for r in by_lot[p["lot"]]} - {None}
        assert {b["owners"][o]["name"] for o in p["owners"]} == names, p["lot"]
        several += len(names) > 1
    assert several >= 1


@pytest.mark.parametrize("e", ERAS, ids=lambda e: e["era"])
def test_every_source_keeps_its_rows_address(built, e):
    """The row's address column, or, with address_file, that file's address for the row's address_join value."""
    p = e["property"]
    b = built["eras"][e["era"]]
    rows = {r[p["pid"]]: r for r in _rows(e)}
    if p["address_file"]:
        addr = {}
        for r in _csv(p["dataset"], p["address_file"]):
            if r[p["address"]].strip():
                addr.setdefault(r[p["address_join"]], set()).add(" ".join(r[p["address"]].split()))
        want = lambda pid: next(iter(addr[pid])) if len(addr.get(pid, ())) == 1 else None
    else:
        want = lambda pid: _cell(e, rows[pid], "address")
    checked = 0
    for src in b["sources"].values():
        if src["unit"] is None and "units" in src and not e["condo_building_classes"]:
            assert src["address"] is None  # a lot of unit rows only: a unit's address is not the building's
            continue
        assert src["address"] == want(src["pid"]), src["id"]
        checked += 1
    assert checked > 10
    lot_addr = {f["properties"]["lot"]: f["properties"]["address"] for f in b["lots"]}
    assert sum(1 for a in lot_addr.values() if a) > 10


@pytest.mark.parametrize("e", ERAS, ids=lambda e: e["era"])
def test_no_value_text_and_mailing_contacts_are_never_shown(built, e):
    b = built["eras"][e["era"]]
    texts = []
    for name in ("owners.json", "sources.json", "lots.geojson"):
        obj = _load(b["dir"] / name)
        for key in ("name", "co_owner", "unit", "address"):
            texts += [v for v in _values(obj, key, []) if v is not None]
    assert texts
    assert not [v for v in texts if v in e["property"]["no_value"]]
    assert not [v for v in texts if _is_mailing(v)]


def test_a_unit_row_naming_no_owner_is_listed_with_no_owner_and_a_note(built):
    """A unit whose owner cell holds the copy's no-value text names no owner: it is listed with name null and
    a note, never with the text as its owner."""
    e = next(x for x in ERAS if x["property"]["no_value"])
    b = built["eras"][e["era"]]
    p = e["property"]
    empty = [r for r in _rows(e) if r[p["owner"]] in p["no_value"] and _unit(e, r)]
    assert empty, "the fixture holds a unit row whose owner is the no-value text"
    shown = {f["properties"]["lot"]: f["properties"] for f in b["lots"]}
    for r in empty:
        lot = shown[r[p["lot_id"]]]
        [u] = [u for u in b["sources"][lot["source"]]["units"] if u["unit"] == _unit(e, r)]
        assert u["name"] is None and u["note"] in b["notes"]
        assert b["notes"][u["note"]]["reason"] == today.NO_UNIT_NAME
        assert b["notes"][u["note"]]["searched"][0]["result"] == REASONS[today.NO_UNIT_NAME]


def test_owners_come_from_the_owner_copy_never_the_address_file(built):
    e = next(x for x in ERAS if x["property"]["address_file"])
    p = e["property"]
    b = built["eras"][e["era"]]
    names = {o["name"] for o in b["owners"].values()}
    kept = {r[p["owner"]] for r in _rows(e)}
    other = {r[p["owner"]] for r in _csv(p["dataset"], p["address_file"]) if r.get(p["owner"])} - kept
    assert other, "the fixture's address file names an owner the owner copy does not"
    assert not names & other
    text = "\n".join((b["dir"] / n).read_text(encoding="utf-8") for n in ("owners.json", "sources.json"))
    assert not [v for v in other if v in text]


def test_rows_that_join_no_parcel_are_named_in_the_fog_note_never_joined(built):
    """A lot with no row, whose id begins the row id of rows that join no parcel: the note says so (the gap
    log carries it), and the lot stays fog."""
    hits = 0
    for e in ERAS:
        p = e["property"]
        b = built["eras"][e["era"]]
        parcel_lots = {f["properties"]["ML"] for f in _parcels(e)}
        loose = [r for r in _rows(e) if r[p["lot_id"]] not in parcel_lots]
        for f in b["lots"]:
            lot = f["properties"]["lot"]
            match = [r for r in loose if r[p["pid"]] == lot or r[p["pid"]].startswith(lot + "-")]
            if not match:
                continue
            hits += 1
            assert f["properties"]["shade"] == "fog"
            note = b["notes"][f["properties"]["note"]]
            assert note["reason"] == today.NO_ROW
            for where in (note["text"], note["searched"][0]["result"]):
                assert f"{len(match)} of its rows" in where and p["pid"] in where
                assert all(f"'{r[p['lot_id']]}'" in where for r in match)
    assert hits >= 1, "the fixture holds a lot named only by the row id of rows that join no parcel"


def _values(obj, key, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and (isinstance(v, str) or v is None):
                out.append(v)
            _values(v, key, out)
    elif isinstance(obj, list):
        for v in obj:
            _values(v, key, out)
    return out


def _keys(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)
    return out


@pytest.mark.parametrize("e", ERAS, ids=lambda e: e["era"])
def test_only_the_columns_eras_json_names_are_kept(built, e):
    """No owner address, value, sale or book and page: no built key names one, and no value of a column the
    era's property keys do not name appears in its built files (unless it is also part of a kept value)."""
    b = built["eras"][e["era"]]
    files = [p for p in b["dir"].iterdir() if p.is_file()]
    keys = set()
    for p in files:
        _keys(_load(p), keys)
    assert not keys & set(FORBIDDEN["owner_fields_never_kept"])
    assert not [k for k in keys if re.search(r"price|value|sale|tax|zip|mail|book|deed", k, re.I)]

    prop = e["property"]
    named = {prop[k] for k in city_eras.ROLES if prop[k]}
    copies = [_rows(e)] + ([_csv(prop["dataset"], prop["address_file"])] if prop["address_file"] else [])
    text = "\n".join(p.read_text(encoding="utf-8") for p in files)
    kept = {v.casefold() for rows in copies[:1] for r in rows for h in named for v in [r.get(h)] if v}
    kept |= {v.casefold() for v in _values(_load(b["dir"] / "sources.json"), "address", []) if v}
    checked = 0
    for rows in copies:
        for r in rows:
            for h, v in r.items():
                if h in named or not v or len(v) < 6 or any(v.casefold() in s for s in kept):
                    continue
                assert v not in text, (e["era"], h, v)
                checked += 1
    assert checked > 50
    for t in FORBIDDEN["placeholder_owner_texts"]:
        assert t not in text


def test_report_counts_add_up_and_the_command_prints_them(built, capsys):
    for e in ERAS:
        r = today.report(DATA, built["dir"], e["era"])
        b = built["eras"][e["era"]]
        assert r["parcels"] == len(_parcels(e)) == r["owners"] + r["condominiums"] + r["fog"]
        assert r["dataset"] == e["property"]["dataset"] and r["fiscal_year"] == e["fiscal_year"]
        assert r["units"] == sum(len(b["sources"][f["properties"]["source"]]["units"])
                                 for f in b["lots"] if f["properties"]["shade"] == "condo")
    out = built["dir"].parent / "cli"
    assert city_eras.main(["--report", "--data", str(DATA), "--store", str(STORE), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    for e in ERAS:
        assert f"{e['era']} era: {e['property']['dataset']}" in printed
    for word in ("parcels:", "owners:", "condominiums:", "units:", "fog:"):
        assert printed.count(word) >= len(ERAS)
    assert printed.count("(equals parcels)") == len(ERAS)


def test_no_eras_file_builds_nothing(tmp_path):
    data = tmp_path / "data"
    (data / "city").mkdir(parents=True)
    city_eras.build(data, STORE, tmp_path / "out")
    assert not (tmp_path / "out" / "eras").exists()


def test_an_era_missing_a_header_key_stops_the_build(tmp_path):
    e = json.loads(json.dumps(ERAS[0]))
    del e["property"]["owner"]
    with pytest.raises(SystemExit, match="owner"):
        city_eras.columns(e)
