"""The 2014 and 2020 eras (spec acceptance 26), built from the fixture cuts of the city's FY2015 and FY2021 files.

Every header, class and placeholder is read from the fixture's data/city/eras.json and data files, never written
here (spec check 1). Expected owners and units are worked out from the fixture copies by the rules in
docs/DATA.md "Past city eras", independently of the build's code.
"""
import csv
import datetime as dt
import json
import re
import shutil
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


LATER_KEY = "\x00later"  # what _by_lot keeps on a row whose owner is a later grantee (test-side only)


def _by_lot(e):
    """The property rows of each lot, as the era shows them: a row whose owner is a later grantee (_later) has
    the owner and co-owner read for the era's date instead, or none, and keeps what replaced it under LATER_KEY."""
    p = e["property"]
    later = _later(e)[0] if e.get("later_grantee") else {}
    out = {}
    for r in _rows(e):
        L = later.get((r[p["lot_id"]], r[p["pid"]], r[p["building"]]))
        if L is not None:
            r = {**r, p["owner"]: L["read"][2] if L["read"] else "", p["co_owner"]: L["co"] or "", LATER_KEY: L}
        out.setdefault(r[p["lot_id"]], []).append(r)
    return out


def _unwrap(v):
    return v[2:-1] if v and v.startswith('="') and v.endswith('"') else v


def _text_rows(e) -> dict[str, list[dict]]:
    """The owner-text copy's rows of each parcel lot the property copy has no row for, cells unwrapped."""
    t = e.get("owner_text")
    if not t:
        return {}
    no_row = {f["properties"][e["parcels"]["lot_id"]] for f in _parcels(e)} - set(_by_lot(e))
    out = {}
    for r in _csv(e["property"]["dataset"], t["file"]):
        r = {h: _unwrap(v) for h, v in r.items()}
        if r[t["lot_id"]] in no_row:
            out.setdefault(r[t["lot_id"]], []).append(r)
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
    text_lots = _text_rows(e)
    tprop = _row(e["property"]["dataset"], e["owner_text"]["file"]) if e.get("owner_text") else None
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
            if p["lot"] in text_lots:
                # no property row, and owner-text rows none of which reads: both copies are named
                assert note["reason"] == city_eras.NO_READ
                assert [s["url"] for s in note["searched"][:2]] == [prop["url"], tprop["url"]]
                assert note["searched"][0]["result"] == REASONS[today.NO_ROW]
                assert all(s["result"] == REASONS[city_eras.NO_READ] for s in note["searched"][1:])
                continue
            if note["reason"] == city_eras.LATER_REASON:
                # its rows name only a later grantee, and no owner on the era's date reads: test_a_later_grantee_*
                assert note["searched"][0]["url"] == prop["url"]
                assert note["searched"][0]["result"] == REASONS[city_eras.LATER_REASON]
                assert tprop["url"] in [s["url"] for s in note["searched"]]
                continue
            [s] = note["searched"]
            assert s["dataset"] == prop["dataset"] and s["url"] == prop["url"]
            assert s["result"].startswith(REASONS[note["reason"]])
            continue
        want = tprop if p["lot"] in text_lots else prop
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
            # a row whose owner is a later grantee shows the name read from the owner-text row: its source
            w = tprop if src.get("name_from") else want
            assert (src["dataset"], src["url"], src["store_path"]) == (w["dataset"], w["url"], w["store_path"])
            assert src["fetched_at"] == w["fetched_at"] and src["fiscal_year"] == e["fiscal_year"]


@pytest.mark.parametrize("e", ERAS, ids=lambda e: e["era"])
def test_every_unit_of_a_condominium_is_listed(built, e):
    """Acceptance 3 in a past era: each unit row of the lot, with its owner and unit as the city writes them."""
    b = built["eras"][e["era"]]
    by_lot = _by_lot(e)
    shown = {f["properties"]["lot"]: f["properties"] for f in b["lots"]}
    condos = _condo_lots(e) & set(shown)
    assert condos
    text_lots = _text_rows(e)  # a lot read from the owner text: test_the_owner_text_* below
    assert {lot for lot, p in shown.items() if p["shade"] == "condo" and lot not in text_lots} == condos
    cls = e["property"]["property_class"]
    key = lambda t: tuple("" if x is None else x for x in t)
    for lot in condos:
        expected = sorted(((_unit(e, r), _shown(e, r, "owner"), _shown(e, r, "co_owner")) for r in by_lot[lot]
                           if _unit(e, r) and r[cls] not in e["condo_building_classes"]), key=key)
        units = b["sources"][shown[lot]["source"]]["units"]
        assert sorted(((u["unit"], u["name"], u["co_owner"]) for u in units), key=key) == expected, lot
        assert len({u["source"] for u in units}) == len(units), f"{lot}: two units share a source id"
        later = {_unit(e, r) for r in by_lot[lot] if r.get(LATER_KEY)}
        for u in units:
            src = b["sources"][u["source"]]
            assert (src["unit"], src["name"], src["co_owner"]) == (u["unit"], u["name"], u["co_owner"])
            if u["name"] is None:
                reason = city_eras.LATER_REASON if u["unit"] in later else today.NO_UNIT_NAME
                assert b["notes"][u["note"]]["reason"] == reason and u["note"] == u["source"]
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
    text_lots = _text_rows(e)
    several = 0
    for f in b["lots"]:
        p = f["properties"]
        if p["shade"] != "owner" or p["lot"] in text_lots:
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
    own = _row(p["dataset"], p["file"])["store_path"]
    for src in b["sources"].values():
        if src["store_path"] != own:
            continue  # a row of the owner-text copy: test_the_owner_text_* below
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


def _built_without_owner_text(tmp_path) -> dict:
    """The eras built from a copy of the fixture data whose eras.json has no owner_text (nor later_grantee, which
    reads the owner on the era's date from it)."""
    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    doc = _load(data / "city" / "eras.json")
    for e in doc["eras"]:
        e.pop("owner_text", None)
        e.pop("later_grantee", None)
    (data / "city" / "eras.json").write_text(json.dumps(doc), encoding="utf-8")
    out = tmp_path / "out"
    city_eras.build(data, STORE, out)
    return {e["era"]: {"lots": _load(out / "eras" / e["era"] / "lots.geojson")["features"],
                       "notes": _load(out / "eras" / e["era"] / "notes.json")} for e in ERAS}


def test_rows_that_join_no_parcel_are_named_in_the_fog_note_never_joined(tmp_path):
    """A lot with no row, whose id begins the row id of rows that join no parcel: the note says so (the gap
    log carries it), and the lot stays fog. Built without owner_text, which reads the fixture's one such
    lot from another copy (test_the_owner_text_* below)."""
    built = _built_without_owner_text(tmp_path)
    hits = 0
    for e in ERAS:
        p = e["property"]
        b = built[e["era"]]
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


# ---- owners read from owner text (docs/DATA.md "Owners read from owner text") ----

TEXT_ERAS = [e for e in ERAS if e.get("owner_text")]


def _collapse(v: str) -> str:
    return " ".join(v.split())


def _name_rows(e, extra: list[dict] = ()) -> dict[str, list[tuple]]:
    """Each map-lot's (copy order, fiscal year, name, row, manifest row) over the `names` copies' rows (and the
    `extra` names copies after them) that count: a name that is not empty or a no-value text, and, where the copy
    has a sale date, a sale before as_of."""
    as_of = dt.date.fromisoformat(e["as_of"])
    out: dict[str, list[tuple]] = {}
    for order, n in enumerate(list(e["owner_text"]["names"]) + list(extra)):
        m = _row(n["dataset"], n["file"])
        for r in _csv(n["dataset"], n["file"]):
            name = r[n["owner"]]
            if not name.strip() or name in n["no_value"]:
                continue
            if n["sale_date"]:
                try:
                    if dt.datetime.strptime(r[n["sale_date"]], n["sale_date_format"]).date() >= as_of:
                        continue
                except ValueError:
                    continue
            fy = int(r[n["fiscal_year"]]) if n["fiscal_year"] else (n.get("copy_fiscal_year") or e["fiscal_year"])
            out.setdefault(r[n["map_lot"]], []).append((order, fy, name, r, m, n))
    return out


def _expected_read(e, row, names) -> tuple | None:
    """The name row the owner text reads by: the longest name the text begins with (ending at a space, a
    comma or the text's end), then the first copy, then the lowest fiscal year."""
    t = e["owner_text"]
    text = _collapse(row[t["owners"]])
    hits = [c for c in names.get(row[t["map_lot"]], [])
            if text == _collapse(c[2]) or text.startswith(_collapse(c[2]) + " ") or text.startswith(_collapse(c[2]) + ",")]
    if not hits or row[t["property_class"]] in t["condo_building_classes"]:
        return None
    return min(hits, key=lambda c: (-len(_collapse(c[2])), c[0], c[1]))


def _expected_co(e, row, c) -> str | None:
    """The co-owner shown beside a read name (lead's rule, bead phku): the name row's co-owner, as that row
    spells it, when it is not empty, a no-value text or a mailing contact and the owner text goes on with exactly
    it right after the name (ending at a space, a comma or the text's end)."""
    if not c:
        return None
    order, fy, name, r, m, n = c
    co = r[n["co_owner"]]
    if not co.strip() or co in n["no_value"] or _is_mailing(co):
        return None
    rest = _collapse(row[e["owner_text"]["owners"]])[len(_collapse(name)):]
    return co if any(rest == f" {_collapse(co)}" or rest.startswith(f" {_collapse(co)}{end}") for end in " ,") else None


def _name_from(c, co=None) -> dict:
    order, fy, name, r, m, n = c
    return {"dataset": m["dataset"], "title": m["title"], "url": m["url"], "store_path": m["store_path"],
            "fetched_at": m["fetched_at"], "fiscal_year": fy, "pid": r[n["pid"]], "map_lot": r[n["map_lot"]],
            "name": name, "co_owner": co}


@pytest.mark.parametrize("e", TEXT_ERAS, ids=lambda e: e["era"])
def test_the_owner_text_gives_an_owner_only_where_a_city_row_spells_the_name(built, e):
    """A lot with no property row and owner-text rows: each row's owner is the name a city row spells for the
    row's map-lot (sold before as_of) that the text begins with, and its co-owner that row's co-owner when the
    text goes on with it and it is not a mailing contact; the lot is a condominium with its units when a row is
    a condominium building's, else shows its read owners; with no row read it stays fog (no_owner_read)."""
    t = e["owner_text"]
    b = built["eras"][e["era"]]
    tprop = _row(e["property"]["dataset"], t["file"])
    names = _name_rows(e)
    shown = {f["properties"]["lot"]: f["properties"] for f in b["lots"]}
    seen = {"owner": 0, "condo": 0, "fog": 0, "unit_unread": 0, "co_shown": 0, "co_not_shown": 0}
    copies_used = set()
    for lot, rows in _text_rows(e).items():
        p = shown[lot]
        reads = [(r, _expected_read(e, r, names)) for r in rows]
        bldg = any(r[t["property_class"]] in t["condo_building_classes"] for r in rows)
        if not any(c for _, c in reads):
            assert p["shade"] == "fog", lot
            assert b["notes"][p["note"]]["reason"] == city_eras.NO_READ
            seen["fog"] += 1
            continue
        for _, c in reads:
            if c:
                copies_used.add(c[4]["store_path"])
        if bldg:
            assert p["shade"] == "condo", lot
            units = b["sources"][p["source"]]["units"]
            want = sorted((r[t["unit"]], c[2] if c else None) for r, c in reads if r[t["unit"]] and
                          r[t["property_class"]] not in t["condo_building_classes"])
            assert sorted((u["unit"], u["name"]) for u in units) == want, lot
            for (r, c) in reads:
                u = next((u for u in units if u["unit"] == r[t["unit"]]), None)
                if u is None:
                    continue
                src = b["sources"][u["source"]]
                assert src["store_path"] == tprop["store_path"] and src["map_lot"] == r[t["map_lot"]]
                if c:
                    co = _expected_co(e, r, c)
                    assert src["name_from"] == _name_from(c, co) and u["note"] is None
                    assert u["co_owner"] == src["co_owner"] == co, (lot, u["unit"])
                    if co:
                        seen["co_shown"] += 1
                    elif (c[3][c[5]["co_owner"]] or "").strip() not in ("", *c[5]["no_value"]):
                        seen["co_not_shown"] += 1  # a mailing contact, or a co-owner the text does not go on with
                else:
                    seen["unit_unread"] += 1
                    note = b["notes"][u["note"]]
                    assert src["name_from"] is None and note["reason"] == city_eras.NO_READ
                    assert tprop["url"] in [s["url"] for s in note["searched"]]
            seen["condo"] += 1
        else:
            assert p["shade"] == "owner", lot
            assert {b["owners"][o]["name"] for o in p["owners"]} == {c[2] for _, c in reads if c}
            src = b["sources"][p["source"]]
            r0, first = next((r, c) for r, c in reads if c)
            co = _expected_co(e, r0, first)
            assert src["name_from"] == _name_from(first, co) and src["co_owner"] == co
            seen["owner"] += 1
    assert all(seen.values()), f"the fixture holds each case: {seen}"
    assert len(copies_used) == len(t["names"]), "the fixture reads a name from every names copy"


@pytest.mark.parametrize("e", TEXT_ERAS, ids=lambda e: e["era"])
def test_the_fixture_holds_names_the_text_rule_must_not_take(e):
    """A name a city row spells for the map-lot that the text does not begin with, and a name the text begins
    with on a row sold after as_of or with no sale date: none of them reads."""
    t = e["owner_text"]
    rows = [r for rs in _text_rows(e).values() for r in rs]
    texts = {r[t["map_lot"]]: _collapse(r[t["owners"]]) for r in rows}
    later = 0
    other = 0
    for n in t["names"]:
        if not n["sale_date"]:
            continue
        for r in _csv(n["dataset"], n["file"]):
            text = texts.get(r[n["map_lot"]])
            if text is None or not r[n["owner"]].strip():
                continue
            begins = text.startswith(_collapse(r[n["owner"]]))
            try:
                after = dt.datetime.strptime(r[n["sale_date"]], n["sale_date_format"]).date() >= dt.date.fromisoformat(e["as_of"])
            except ValueError:
                after = True
            later += begins and after
            other += not begins and not after
    assert later >= 2 and other >= 1


@pytest.mark.parametrize("e", TEXT_ERAS, ids=lambda e: e["era"])
def test_the_owner_text_is_never_kept(built, e):
    """Only the name read from the owner text reaches a built file: never the text, its mailing address or
    any other column of the owner-text or names copies."""
    t = e["owner_text"]
    b = built["eras"][e["era"]]
    text = "\n".join(p.read_text(encoding="utf-8") for p in b["dir"].iterdir() if p.is_file())
    names = _name_rows(e)
    checked = 0
    for rows in _text_rows(e).values():
        for r in rows:
            whole = _collapse(r[t["owners"]])
            assert whole not in text
            c = _expected_read(e, r, names)
            rest = whole[len(_collapse(c[2])):].lstrip(" ,") if c else whole
            co = _expected_co(e, r, c)
            if co:  # what follows the shown co-owner: the mailing address
                rest = rest[len(_collapse(co)):].lstrip(" ,")
            if len(rest) >= 6:
                assert rest not in text, rest
                checked += 1
    read_lots = {r[t["map_lot"]] for rows in _text_rows(e).values() for r in rows}
    for n in t["names"]:
        for r in _csv(n["dataset"], n["file"]):
            if r[n["map_lot"]] not in read_lots:
                continue
            for h, v in r.items():
                if re.search(r"owner_address|mailing", h, re.I) and v and len(v) >= 8:
                    assert v not in text, (h, v)
                    checked += 1
    assert checked >= 5
    keys = set()
    for p in b["dir"].iterdir():
        if p.is_file():
            _keys(_load(p), keys)
    assert t["owners"] not in keys and not keys & set(FORBIDDEN["owner_fields_never_kept"])


@pytest.mark.parametrize("e", TEXT_ERAS, ids=lambda e: e["era"])
def test_a_lot_with_a_property_row_never_reads_the_owner_text(built, e):
    t = e["owner_text"]
    b = built["eras"][e["era"]]
    tpath = _row(e["property"]["dataset"], t["file"])["store_path"]
    by_lot = _by_lot(e)
    both = set()
    for r in _csv(e["property"]["dataset"], t["file"]):
        if _unwrap(r[t["lot_id"]]) in by_lot:
            both.add(_unwrap(r[t["lot_id"]]))
    assert both, "the fixture's owner-text copy has rows for a lot the property copy has rows for"
    # only a row whose owner is a later grantee reads its owner-text row (test_a_later_grantee_* below)
    later_reads = {}
    for lot, rows in by_lot.items():
        for r in rows:
            if r.get(LATER_KEY) and r[LATER_KEY]["read"]:
                later_reads.setdefault(lot, set()).add(r[LATER_KEY]["read"][2])
    for sid, src in b["sources"].items():
        lot = sid.split(":")[1]
        if lot in both and src["name"] not in later_reads.get(lot, set()):
            assert src["store_path"] != tpath and not src.get("name_from"), sid


def test_owner_text_lacking_a_key_stops_the_build():
    e = json.loads(json.dumps(TEXT_ERAS[0]))
    del e["owner_text"]["owners"]
    with pytest.raises(SystemExit, match="owners"):
        city_eras.text_config(e)
    e = json.loads(json.dumps(TEXT_ERAS[0]))
    del e["owner_text"]["names"][0]["sale_date"]
    with pytest.raises(SystemExit, match="names.sale_date"):
        city_eras.text_config(e)
    e = json.loads(json.dumps(TEXT_ERAS[0]))
    del e["owner_text"]["names"][1]["co_owner"]
    with pytest.raises(SystemExit, match="names.co_owner"):
        city_eras.text_config(e)


# ---- a later grantee is not the owner on the era's date (docs/DATA.md; lead's rule, bead 8e4v) ----

LATER_ERAS = [e for e in ERAS if e.get("later_grantee")]


def _begins(text: str, name: str) -> bool:
    t, n = _collapse(text), _collapse(name)
    return t == n or t.startswith(n + " ") or t.startswith(n + ",")


def _later(e) -> tuple[dict, dict]:
    """(the property rows whose owner is a later grantee, keyed by (lot, pid, building), each with what the era
    shows instead; and for each map-lot the names the deeds copy's rows name on a deed dated on or after as_of).
    A row's owner is a later grantee when the owner-text row for its own map-lot on its lot (with several, the one
    of its building number) does not begin with it, and a deeds row of the named fiscal years names it on a deed
    dated on or after as_of, or that owner-text row names it right after C/O. What is shown instead is the name
    read from that owner-text row by the owner-text rule, with the later_grantee names copies added."""
    lg, t, p = e["later_grantee"], e["owner_text"], e["property"]
    as_of = dt.date.fromisoformat(e["as_of"])
    text = {}
    for r in _csv(p["dataset"], t["file"]):
        r = {h: _unwrap(v) for h, v in r.items()}
        text.setdefault(r[t["map_lot"]], []).append(r)
    d = lg["deeds"]
    deeds = {}
    for r in _csv(d["dataset"], d["file"]):
        if r[d["fiscal_year"]] not in d["fiscal_years"] or not r[d["owner"]].strip():
            continue
        try:
            day = dt.datetime.strptime(r[d["sale_date"]], d["sale_date_format"]).date()
        except ValueError:
            continue
        if day >= as_of:
            deeds.setdefault(r[d["map_lot"]], set()).add(_collapse(r[d["owner"]]))
    names = _name_rows(e, lg["names"])
    out = {}
    for r in _rows(e):
        owner = _shown(e, r, "owner")
        if not owner:
            continue
        lot, ml = r[p["lot_id"]], r[lg["row_map_lot"]]
        g = [x for x in text.get(ml, []) if x[t["lot_id"]] == lot]
        if len(g) > 1:
            g = [x for x in g if x[lg["text_building"]] == r[p["building"]]]
        if any(_begins(x[t["owners"]], owner) for x in g):
            continue
        by_deed = _collapse(owner) in deeds.get(ml, set())
        care = "|".join(re.escape(c) for c in lg["care_of"])
        by_care_of = any(re.search(rf"(^| )({care}) ?{re.escape(_collapse(owner))}($|[ ,])", _collapse(x[t["owners"]]))
                         for x in g)
        if not (by_deed or by_care_of):
            continue
        tr = g[0] if len(g) == 1 else None
        c = _expected_read(e, tr, names) if tr is not None else None
        out[(lot, r[p["pid"]], r[p["building"]])] = {
            "row": r, "grantee": owner, "by_deed": by_deed, "by_care_of": by_care_of, "text_row": tr, "read": c,
            "co": _expected_co(e, tr, c) if c else None}
    return out, deeds


@pytest.mark.parametrize("e", LATER_ERAS, ids=lambda e: e["era"])
def test_a_later_grantee_is_not_shown_for_the_eras_date(built, e):
    """A property row whose owner took title after as_of (a deed the deeds copy dates on or after it, or a name
    the owner-of-record text gives only after C/O) shows the owner read from that owner-of-record text instead,
    with the owner-text row as its source and the name row as name_from; with none read, the lot is fog, or the
    unit is listed with no owner named, under a later_grantee note naming the later grantee."""
    t, p = e["owner_text"], e["property"]
    b = built["eras"][e["era"]]
    prop, tprop = _row(p["dataset"], p["file"]), _row(p["dataset"], t["file"])
    dprop = _row(e["later_grantee"]["deeds"]["dataset"], e["later_grantee"]["deeds"]["file"])
    later, deeds = _later(e)
    shown = {f["properties"]["lot"]: f["properties"] for f in b["lots"]}
    seen = {"deed": 0, "care_of": 0, "deed+care_of": 0, "read_lot": 0, "read_unit": 0, "unread_lot": 0,
            "unread_unit": 0, "co_shown": 0}
    for (lot, pid, bldg), L in later.items():
        if lot not in shown:
            continue
        r, f = L["row"], shown[lot]
        unit = _unit(e, r)
        seen["deed+care_of" if L["by_deed"] and L["by_care_of"] else "deed" if L["by_deed"] else "care_of"] += 1
        u = None
        if unit:
            assert f["shade"] == "condo", lot
            [u] = [u for u in b["sources"][f["source"]]["units"] if u["unit"] == unit]
        if L["read"]:
            name, tr = L["read"][2], L["text_row"]
            if u is not None:
                assert u["name"] == name and u["co_owner"] == L["co"], (lot, unit)
                src = b["sources"][u["source"]]
            else:
                assert f["shade"] == "owner" and f"{e['era']}:{name}" in f["owners"], lot
                [src] = [b["sources"][s] for s in b["owners"][f"{e['era']}:{name}"]["sources"]
                         if s.split(":")[1] == lot]
            assert (src["dataset"], src["store_path"], src["fetched_at"]) == (
                tprop["dataset"], tprop["store_path"], tprop["fetched_at"])
            assert src["pid"] == tr[t["pid"]] and src["map_lot"] == tr[t["map_lot"]]
            assert src["fiscal_year"] == int(tr[t["fiscal_year"]]) and src["unit"] == unit
            assert src["address"] == (_collapse(tr[t["address"]]) or None)
            assert src["name"] == name and src["co_owner"] == L["co"]
            assert src["name_from"] == _name_from(L["read"], L["co"])
            seen["co_shown"] += bool(L["co"])
            seen["read_unit" if unit else "read_lot"] += 1
        else:
            if u is not None:
                assert u["name"] is None and u["co_owner"] is None
                note = b["notes"][u["note"]]
            else:
                assert f["shade"] == "fog", lot
                note = b["notes"][f["note"]]
            assert note["reason"] == city_eras.LATER_REASON and L["grantee"] in note["text"]
            urls = [s["url"] for s in note["searched"]]
            assert urls[0] == prop["url"] and note["searched"][0]["result"] == REASONS[city_eras.LATER_REASON]
            assert tprop["url"] in urls and (dprop["url"] in urls) == L["by_deed"]
            seen["unread_unit" if unit else "unread_lot"] += 1
    assert all(seen.values()), f"the fixture holds each case: {seen}"
    # rows the rule must not take: a deed dated after as_of to the row's own owner whose owner-of-record text
    # begins with that name (the copies agree), and a deed dated after as_of to someone else
    agree = other = 0
    for lot, rows in _by_lot(e).items():
        for r in rows:
            ml = r[e["later_grantee"]["row_map_lot"]]
            if r.get(LATER_KEY) or not deeds.get(ml) or not _shown(e, r, "owner"):
                continue
            agree += _collapse(r[p["owner"]]) in deeds[ml]
            other += _collapse(r[p["owner"]]) not in deeds[ml]
            if lot in shown and not _unit(e, r):
                assert f"{e['era']}:{r[p['owner']]}" in shown[lot]["owners"], lot
    assert agree >= 1 and other >= 1


@pytest.mark.parametrize("e", LATER_ERAS, ids=lambda e: e["era"])
def test_a_later_grantees_owner_text_and_deed_are_never_kept(built, e):
    """Only the name read for the era's date reaches a built file: not the owner-of-record text, its mailing
    address, nor the later deed's sale date or book and page."""
    t, d = e["owner_text"], e["later_grantee"]["deeds"]
    b = built["eras"][e["era"]]
    text = "\n".join(p.read_text(encoding="utf-8") for p in b["dir"].iterdir() if p.is_file())
    later, _ = _later(e)
    checked = 0
    for L in later.values():
        tr = L["text_row"]
        if tr is None:
            continue
        whole = _collapse(tr[t["owners"]])
        assert whole not in text
        rest = whole[len(_collapse(L["read"][2])):].lstrip(" ,") if L["read"] else whole
        if L["co"]:
            rest = rest[len(_collapse(L["co"])):].lstrip(" ,")
        if len(rest) >= 6:
            assert rest not in text, rest
            checked += 1
    mls = {L["row"][e["later_grantee"]["row_map_lot"]] for L in later.values()}
    for r in _csv(d["dataset"], d["file"]):
        if r[d["map_lot"]] in mls:
            for h in (d["sale_date"], "Book/Page"):
                if r.get(h) and len(r[h].strip()) >= 6:
                    assert r[h] not in text, (h, r[h])
                    checked += 1
    assert checked >= 5


def test_later_grantee_lacking_a_key_stops_the_build():
    e = json.loads(json.dumps(LATER_ERAS[0]))
    del e["later_grantee"]["care_of"]
    with pytest.raises(SystemExit, match="care_of"):
        city_eras.later_config(e)
    e = json.loads(json.dumps(LATER_ERAS[0]))
    del e["later_grantee"]["deeds"]["sale_date"]
    with pytest.raises(SystemExit, match="deeds.sale_date"):
        city_eras.later_config(e)
    e = json.loads(json.dumps(LATER_ERAS[0]))
    del e["later_grantee"]["names"][0]["co_owner"]
    with pytest.raises(SystemExit, match="names.co_owner"):
        city_eras.later_config(e)
    e = json.loads(json.dumps(LATER_ERAS[0]))
    del e["owner_text"]
    with pytest.raises(SystemExit, match="owner_text"):
        city_eras.later_config(e)


def test_care_of_finds_the_name_right_after_c_o_only():
    assert city_eras.care_of("WURZUL, JAIME C/O CAMPBELL, CATARINA D. & JASON D. 23 NEWMAN ST",
                             "CAMPBELL, CATARINA D. &", ["C/O"])
    assert city_eras.care_of("BRAUN, RICHARD K. C/O 51 CEDAR STREET LLC 165 SHARON ST.", "51 CEDAR STREET LLC", ["C/O"])
    assert city_eras.care_of("MSJ-BK LLC C/OTAG ASSOCIATED 1 MAIN", "TAG ASSOCIATED", ["C/O"])  # no space after C/O
    assert city_eras.care_of("A, B  C/O  KAY,  ANN 1 MAIN", "KAY, ANN", ["C/O"])  # runs of spaces read as one
    assert not city_eras.care_of("KAY, ANN 1 MAIN ST", "KAY, ANN", ["C/O"])  # the text begins with it: no C/O
    assert not city_eras.care_of("A, B C/O KAY, ANNE 1 MAIN", "KAY, ANN", ["C/O"])  # ends inside a word
    assert not city_eras.care_of("A, B XC/O KAY, ANN 1 MAIN", "KAY, ANN", ["C/O"])  # C/O inside a word
    assert not city_eras.care_of(None, "KAY, ANN", ["C/O"]) and not city_eras.care_of("", "KAY, ANN", ["C/O"])


def test_read_owner_takes_the_longest_name_ending_at_a_word():
    a, b, c = {"n": "a"}, {"n": "b"}, {"n": "c"}
    names = {"KAY, ANN": a, "KAY, ANN & BO KAY": b, "KAY": c}
    assert city_eras.read_owner("KAY, ANN & BO KAY 1 MAIN ST", names) is b
    assert city_eras.read_owner("KAY, ANN 1 MAIN ST", names) is a
    assert city_eras.read_owner("KAY, ANNE 1 MAIN ST", names) is c  # "KAY," ends at a comma
    assert city_eras.read_owner("KAYE 1 MAIN ST", names) is None
    assert city_eras.read_owner("KAY,  ANN   1 MAIN", names) is a  # runs of spaces read as one
    assert city_eras.read_owner("", names) is None and city_eras.read_owner(None, names) is None


def test_read_co_owner_takes_the_name_rows_co_owner_only_where_the_text_goes_on_with_it():
    """Lead's rule (bead phku): the co-owner as the name row spells it, when the owner text goes on with exactly
    it right after the name; never a mailing contact, never a co-owner the text does not go on with."""
    pre = today.mailing_prefixes(DATA)
    rec = {"name": "KAY, ANN &", "co_owner": "BO  KAY"}
    assert city_eras.read_co_owner("KAY, ANN & BO KAY 1 MAIN ST", rec, pre) == "BO  KAY"  # as the row spells it
    assert city_eras.read_co_owner("KAY,  ANN &  BO KAY", rec, pre) == "BO  KAY"  # runs of spaces read as one
    assert city_eras.read_co_owner("KAY, ANN & BO KAY, TRS 1 MAIN", rec, pre) == "BO  KAY"
    assert city_eras.read_co_owner("KAY, ANN & BO KAYE 1 MAIN ST", rec, pre) is None  # ends inside a word
    assert city_eras.read_co_owner("KAY, ANN & CY KAY BO KAY 1 MAIN", rec, pre) is None  # not right after the name
    assert city_eras.read_co_owner("KAY, ANN & 1 MAIN ST", rec, pre) is None
    trust = {"name": "SOZIO, A. LOUIS, TRUSTEE", "co_owner": "A.L.S. REALTY TRUST"}
    assert city_eras.read_co_owner("SOZIO, A. LOUIS, TRUSTEE OF A. L. S. REALTY TRUST 61 SQUIRE", trust, pre) is None
    co = {"name": "SHAD CAPITAL HOLDINGS, LLC", "co_owner": "C/O CAMRAN SHAHIDI, MEMBER"}
    assert city_eras.read_co_owner("SHAD CAPITAL HOLDINGS, LLC C/O CAMRAN SHAHIDI, MEMBER 1643 CAMBRIDGE",
                                   co, pre) is None  # a mailing contact, though the text goes on with it
    assert city_eras.read_co_owner("KAY, ANN & BO KAY", {"name": "KAY, ANN &", "co_owner": None}, pre) is None
    assert city_eras.read_co_owner("KAY, ANN & BO KAY", {"name": "KAY, ANN &", "co_owner": "  "}, pre) is None
    assert city_eras.read_co_owner("KAY, ANN & BO KAY", None, pre) is None
