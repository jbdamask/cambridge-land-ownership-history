"""landmap.gaps sync: the gap log's lot and ground rows kept in step with the built eras (docs/DATA.md "Gap log",
"Commands"; spec "Kept in step with the fog"; acceptance 29).

Most tests work on a copy of tests/fixtures/gaps/ (a build of eras 1873, 1950 and today, and a log), changed the
way a later build would change it, with tests/fixtures/data/ for the manifests and tests/fixtures/store/ for the
saved city-neighborhoods copy. The five cases of the bead: a new fog lot opens a row; a fog lot now showing an
owner closes owner_shown; fog ground now under a placed sheet closes sheet_placed; a lot no longer drawn closes
lot_retraced; a closed row whose fog returns gets a new open event. The last test syncs a full fixture build
from an empty log and runs check on it.
"""
import json
import shutil
from pathlib import Path

import pytest

from landmap import gaps as G
from landmap.gaps.__main__ import main
from landmap.gaps.sync import sync

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
BY = "e-test"
DATE = "2026-12-08"
WIDER = ("gap-fixture-filled", "gap-fixture-index-stops")


@pytest.fixture
def fx(tmp_path):
    shutil.copytree(FIX / "gaps", tmp_path / "fx")
    return tmp_path / "fx" / "log", tmp_path / "fx" / "build"


def _sync(gaps_dir, build_dir, **kw):
    kw = {"data_dir": DATA, "store_dir": STORE, "by": BY, "date": DATE, **kw}
    return sync(gaps_dir, build_dir, **kw)


def _cli(gaps_dir, build_dir):
    return main(["sync", "--gaps", str(gaps_dir), "--build", str(build_dir), "--data", str(DATA),
                 "--store", str(STORE), "--by", BY])


def _rows(gaps_dir):
    rows, problems = G.read_rows(gaps_dir / G.LOG)
    assert not problems
    return {G.row_id(r): r for r in rows}


def _load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def _save(p, obj):
    p.write_text(json.dumps(obj), encoding="utf-8")


def _edit(p, fn):
    obj = _load(p)
    fn(obj)
    _save(p, obj)


def _era_feats(build_dir, era, fn):
    _edit(build_dir / "eras" / era / "lots.geojson", lambda fc: fn(fc["features"]))


def _notes(build_dir, era, fn):
    _edit(build_dir / "eras" / era / "notes.json", fn)


def _box(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def _lot(lot, geom, shade, era="1873", **over):
    p = {"kind": "lot", "lot": lot, "shade": shade, "owner": None, "owners": [], "color_index": None,
         "source": None, "note": f"{era}:{lot}" if shade == "fog" else None, "sheets": [], "area": None,
         "address": None, "chain": None, "line": None, "registry": None}
    if shade == "owner":
        p.update(owner=f"{era}:Fixture Owner", owners=[f"{era}:Fixture Owner"], color_index=0, source=f"{era}:{lot}")
    p.update(over)
    return {"type": "Feature", "geometry": geom, "properties": p}


def _note(nid, reason="no_name_on_sheet"):
    era = nid.split(":", 1)[0] if not nid.startswith("gap-") else nid.split("-")[1]
    return {"id": nid, "era": era, "text": "The sheet covers the lot and writes no name on it.", "reason": reason,
            "searched": [{"dataset": "atlas-1873-fixture", "sheet": "1873-p01", "deed": None, "book": None,
                          "page": None, "query": None, "title": "Fixture atlas, 1873, plate 1",
                          "url": "https://example.org/fixture/1873-p01.png",
                          "store_path": "atlas-1873/atlas-1873-fixture/1873-p01.png",
                          "result": "The sheet covers the lot and writes no name on it."}]}


def _passes(gaps_dir, build_dir):
    assert G.check(gaps_dir, build_dir) == []
    assert main(["check", "--gaps", str(gaps_dir), "--build", str(build_dir)]) == 0


def _wider_untouched(before, after):
    for rid in WIDER:
        assert after[rid] == before[rid], rid


def _closed(row, how, sources, history_before):
    h = row["properties"]["history"]
    assert h[:-1] == history_before
    assert h[-1] == {"date": DATE, "status": "closed", "by": BY, "how": how, "sources": sources}


# ---------------------------------------------------------------- refresh

def test_sync_refreshes_the_open_rows_and_check_passes(fx):
    gaps_dir, build_dir = fx
    before = _rows(gaps_dir)
    done, problems = _sync(gaps_dir, build_dir)
    assert problems == []
    assert done == {"refreshed": 3}
    after = _rows(gaps_dir)
    assert set(after) == set(before)
    lot = after["1873:1873-pG-0001"]["properties"]
    assert (lot["today_lots"], lot["addresses"], lot["neighborhoods"]) == (["9-100"], ["9 Fixture Road"], ["South Fixture"])
    ground = after["1873:ground-0001"]["properties"]
    # 9-102 and 9-103 have no address; 9-100 and 9-101 only share the ground's edge, so are not listed
    assert (ground["today_lots"], ground["addresses"], ground["neighborhoods"]) == (["9-102", "9-103"], [], ["North Fixture"])
    deed = after["1950:9-100"]["properties"]
    assert (deed["today_lots"], deed["neighborhoods"]) == (["9-100"], ["South Fixture"])
    for rid in ("1873:1873-pG-0001", "1873:ground-0001", "1950:9-100", "1873:1873-pG-0002"):
        b, a = before[rid]["properties"], after[rid]["properties"]
        assert a["history"] == b["history"] and a["might_exist"] == b["might_exist"] and a["reason"] == b["reason"]
        assert after[rid]["geometry"] == before[rid]["geometry"]
    _wider_untouched(before, after)
    _passes(gaps_dir, build_dir)
    # a second sync changes nothing
    text = (gaps_dir / G.LOG).read_text()
    assert _sync(gaps_dir, build_dir) == ({"refreshed": 3}, [])
    assert (gaps_dir / G.LOG).read_text() == text


def test_sync_refreshes_searched_from_the_note(fx):
    gaps_dir, build_dir = fx
    _notes(build_dir, "1873", lambda n: n["1873:ground-0001"]["searched"][0].update(url="https://example.org/new"))
    assert G.check(gaps_dir, build_dir) != []
    _sync(gaps_dir, build_dir)
    assert _rows(gaps_dir)["1873:ground-0001"]["properties"]["searched"][0]["url"] == "https://example.org/new"
    _passes(gaps_dir, build_dir)


# ---------------------------------------------------------------- the five cases

def test_a_new_fog_lot_opens_a_row(fx):
    gaps_dir, build_dir = fx
    before = _rows(gaps_dir)
    _era_feats(build_dir, "1873", lambda fs: fs.append(_lot("1873-pG-0003", _box(-71.099, 42.37, -71.0985, 42.3704), "fog")))
    _notes(build_dir, "1873", lambda n: n.update({"1873:1873-pG-0003": _note("1873:1873-pG-0003")}))
    assert any("1873:1873-pG-0003" in p for p in G.check(gaps_dir, build_dir))

    assert _cli(gaps_dir, build_dir) == 0
    after = _rows(gaps_dir)
    row = after["1873:1873-pG-0003"]
    p = row["properties"]
    assert list(p) == list(G.FIELDS)
    assert row["geometry"] == _box(-71.099, 42.37, -71.0985, 42.3704)
    assert (p["scope"], p["era"], p["years"], p["lot"], p["reason"]) == ("lot", "1873", [1873, 1873], "1873-pG-0003", "no_name_on_sheet")
    assert (p["today_lots"], p["addresses"], p["neighborhoods"]) == (["9-104"], ["15 Fixture Road"], ["South Fixture"])
    assert p["searched"] == [{k: v for k, v in _note("x")["searched"][0].items() if k in G.SEARCHED_KEYS}]
    where = _load(gaps_dir / "where.json")["where"]["no_name_on_sheet"]
    assert p["might_exist"] == [dict(e, checked=None) for e in where]
    assert len(p["history"]) == 1 and p["history"][0]["status"] == "open" and p["history"][0]["by"] == BY
    assert p["history"][0]["how"] is None and p["history"][0]["sources"] == []
    _wider_untouched(before, after)
    _passes(gaps_dir, build_dir)


def test_a_fog_lot_now_showing_an_owner_closes_owner_shown(fx):
    gaps_dir, build_dir = fx
    before = _rows(gaps_dir)

    def owner(fs):
        fs[0].update(_lot("1873-pG-0001", fs[0]["geometry"], "owner", area="area-fixture"))
    _era_feats(build_dir, "1873", owner)
    _notes(build_dir, "1873", lambda n: n.pop("1873:1873-pG-0001"))
    assert any("open lot row has no fog" in p for p in G.check(gaps_dir, build_dir))

    done, problems = _sync(gaps_dir, build_dir)
    assert problems == [] and done["closed owner_shown"] == 1
    after = _rows(gaps_dir)
    _closed(after["1873:1873-pG-0001"], "owner_shown", ["1873:1873-pG-0001"],
            before["1873:1873-pG-0001"]["properties"]["history"])
    _wider_untouched(before, after)
    _passes(gaps_dir, build_dir)


def test_a_lot_showing_several_owners_closes_with_each_owners_source(fx):
    gaps_dir, build_dir = fx

    def owners(fs):
        fs[0].update(_lot("1873-pG-0001", fs[0]["geometry"], "owner", owners=["1873:Fixture Owner", "1873:Second Owner"]))
    _era_feats(build_dir, "1873", owners)
    _notes(build_dir, "1873", lambda n: n.pop("1873:1873-pG-0001"))
    _save(build_dir / "eras" / "1873" / "owners.json", {
        "1873:Fixture Owner": {"id": "1873:Fixture Owner", "sources": ["1873:1873-pG-0001"]},
        "1873:Second Owner": {"id": "1873:Second Owner", "sources": ["1873:1873-pG-0001:2", "1873:1873-pG-0009"]}})
    _sync(gaps_dir, build_dir)
    h = _rows(gaps_dir)["1873:1873-pG-0001"]["properties"]["history"][-1]
    assert (h["how"], h["sources"]) == ("owner_shown", ["1873:1873-pG-0001", "1873:1873-pG-0001:2"])


def test_fog_ground_now_under_a_placed_sheet_closes_sheet_placed(fx):
    gaps_dir, build_dir = fx
    before = _rows(gaps_dir)

    def placed(fs):
        fs[2]["properties"].update(shade="not_yet_transcribed", note=None, sheets=["1873-p01"])
    _era_feats(build_dir, "1873", placed)
    _notes(build_dir, "1873", lambda n: n.pop("1873:ground-0001"))

    done, problems = _sync(gaps_dir, build_dir)
    assert problems == [] and done["closed sheet_placed"] == 1
    after = _rows(gaps_dir)
    # the manifest URL of the sheet's saved copy (tests/fixtures/data/manifest/atlas-1873.jsonl)
    _closed(after["1873:ground-0001"], "sheet_placed", ["https://example.org/fixture/1873-p01.png"],
            before["1873:ground-0001"]["properties"]["history"])
    _wider_untouched(before, after)
    _passes(gaps_dir, build_dir)


def test_a_lot_no_longer_drawn_closes_lot_retraced(fx):
    """1873-pG-0001 is traced again as two lots: one shows an owner, the other is fog with its own row."""
    gaps_dir, build_dir = fx
    before = _rows(gaps_dir)

    def retraced(fs):
        fs[:1] = [_lot("1873-pG-0004", _box(-71.1, 42.37, -71.09975, 42.3704), "owner"),
                  _lot("1873-pG-0005", _box(-71.09975, 42.37, -71.0995, 42.3704), "fog")]
    _era_feats(build_dir, "1873", retraced)
    _notes(build_dir, "1873", lambda n: (n.pop("1873:1873-pG-0001"), n.update({"1873:1873-pG-0005": _note("1873:1873-pG-0005")})))

    done, problems = _sync(gaps_dir, build_dir)
    assert problems == []
    assert done["closed lot_retraced"] == 1 and done["opened"] == 1
    after = _rows(gaps_dir)
    _closed(after["1873:1873-pG-0001"], "lot_retraced", ["1873-pG-0004", "1873-pG-0005", "1873:1873-pG-0005"],
            before["1873:1873-pG-0001"]["properties"]["history"])
    assert G.status(after["1873:1873-pG-0005"]) == "open"
    _wider_untouched(before, after)
    _passes(gaps_dir, build_dir)


def test_a_closed_row_whose_fog_returns_gets_a_new_open_event(fx):
    gaps_dir, build_dir = fx
    before = _rows(gaps_dir)
    assert G.status(before["1873:1873-pG-0002"]) == "closed"

    def fog(fs):
        fs[1].update(_lot("1873-pG-0002", fs[1]["geometry"], "fog"))
    _era_feats(build_dir, "1873", fog)
    _notes(build_dir, "1873", lambda n: n.update({"1873:1873-pG-0002": _note("1873:1873-pG-0002")}))

    done, problems = _sync(gaps_dir, build_dir)
    assert problems == [] and done["reopened"] == 1
    after = _rows(gaps_dir)
    h = after["1873:1873-pG-0002"]["properties"]["history"]
    assert h[:-1] == before["1873:1873-pG-0002"]["properties"]["history"]
    assert h[-1] == {"date": DATE, "status": "open", "by": BY, "how": None, "sources": []}
    assert sum(G.row_id(r) == "1873:1873-pG-0002" for r in G.read_rows(gaps_dir / G.LOG)[0]) == 1
    _wider_untouched(before, after)
    _passes(gaps_dir, build_dir)


# ---------------------------------------------------------------- deed eras, condominiums, partial eras

def test_a_deed_eras_fog_now_waiting_on_a_deed_closes_deed_found(fx):
    gaps_dir, build_dir = fx
    before = _rows(gaps_dir)

    def waits(fs):
        fs[0]["properties"].update(shade="not_yet_transcribed", note=None,
                                   registry={"dataset": "registry-recorded", "book_page": None, "deed": "rec-4700-8"})
    _era_feats(build_dir, "1950", waits)
    _notes(build_dir, "1950", lambda n: n.pop("1950:9-100"))
    _sync(gaps_dir, build_dir)
    # the manifest URL of the deed's first page image (tests/fixtures/data/deeds/rec-4700-8.json)
    _closed(_rows(gaps_dir)["1950:9-100"], "deed_found", ["https://example.org/registry/rec-4700-8/p01.png"],
            before["1950:9-100"]["properties"]["history"])
    _passes(gaps_dir, build_dir)


def _city_era(gaps_dir, build_dir):
    """A city era with a condominium with no unit rows (5-1) and one whose unit 2 names no owner (5-2)."""
    _edit(gaps_dir / G.REASONS, lambda r: r["reasons"].update(
        no_unit_row="Fixture: no unit rows.", no_name_on_unit_row="Fixture: the unit's row names no owner."))
    _edit(build_dir / "eras.json", lambda e: e["eras"].insert(2, {
        "era": "2014", "year": 2014, "kind": "city", "label": "2014", "dataset": "city-property-fixture",
        "title": "Fixture property database", "as_of": "2014-01-01", "fiscal_year": 2015}))
    d = build_dir / "eras" / "2014"
    d.mkdir()
    sq = _box(-71.1, 42.37, -71.0995, 42.3704)
    _save(d / "lots.geojson", {"type": "FeatureCollection", "features": [
        _lot("5-1", sq, "condo", era="2014", source="2014:5-1", note="2014:5-1"),
        _lot("5-2", _box(-71.0995, 42.37, -71.099, 42.3704), "condo", era="2014", source="2014:5-2")]})
    _save(d / "sources.json", {
        "2014:5-1": {"id": "2014:5-1", "units": []},
        "2014:5-2": {"id": "2014:5-2", "units": [
            {"unit": "1", "name": "Fixture Unit Owner", "co_owner": None, "source": "2014:5-2:1", "note": None},
            {"unit": "2", "name": None, "co_owner": None, "source": "2014:5-2:2", "note": "2014:5-2:2"}]}})
    _save(d / "notes.json", {nid: dict(_note(nid, reason), era="2014") for nid, reason in
                             (("2014:5-1", "no_unit_row"), ("2014:5-2:2", "no_name_on_unit_row"))})


def test_condominium_notes_open_lot_rows_and_close_owner_shown_when_the_unit_names_an_owner(fx):
    gaps_dir, build_dir = fx
    _city_era(gaps_dir, build_dir)
    done, problems = _sync(gaps_dir, build_dir)
    assert problems == [] and done["opened"] == 2
    rows = _rows(gaps_dir)
    for rid, lot, reason, today_lot in (("2014:5-1", "5-1", "no_unit_row", "9-100"),
                                        ("2014:5-2:2", "5-2", "no_name_on_unit_row", "9-101")):
        p = rows[rid]["properties"]
        assert (p["scope"], p["lot"], p["reason"], p["years"]) == ("lot", lot, reason, [2014, 2014])
        assert p["today_lots"] == [today_lot]
    assert rows["2014:5-2:2"]["geometry"] == _box(-71.0995, 42.37, -71.099, 42.3704)
    _passes(gaps_dir, build_dir)

    history = rows["2014:5-2:2"]["properties"]["history"]
    _edit(build_dir / "eras" / "2014" / "sources.json",
          lambda s: s["2014:5-2"]["units"][1].update(name="Fixture Owner Two", note=None))
    _notes(build_dir, "2014", lambda n: n.pop("2014:5-2:2"))
    done, problems = _sync(gaps_dir, build_dir)
    assert problems == [] and done["closed owner_shown"] == 1
    _closed(_rows(gaps_dir)["2014:5-2:2"], "owner_shown", ["2014:5-2:2"], history)
    assert G.status(_rows(gaps_dir)["2014:5-1"]) == "open"
    _passes(gaps_dir, build_dir)


def test_a_partial_eras_outside_map_fog_takes_one_area_row(fx):
    gaps_dir, build_dir = fx
    nid = "gap-1873-outside-map"
    outside = [_box(-71.11, 42.37, -71.105, 42.371), _box(-71.105, 42.372, -71.104, 42.373)]
    _era_feats(build_dir, "1873", lambda fs: fs.extend(
        {"type": "Feature", "geometry": g, "properties": dict(fs[2]["properties"], note=nid)} for g in outside))
    _notes(build_dir, "1873", lambda n: n.update({nid: dict(_note(nid, "no_sheet_covers"), era="1873")}))
    done, problems = _sync(gaps_dir, build_dir)
    assert problems == [] and done["opened"] == 1
    p = _rows(gaps_dir)[nid]["properties"]
    assert (p["scope"], p["lot"], p["era"]) == ("area", None, "1873")
    assert _rows(gaps_dir)[nid]["geometry"]["type"] == "MultiPolygon"
    _passes(gaps_dir, build_dir)

    # the map's sheets now cover it: the area row closes source_found with the sheet's manifest URL
    def placed(fs):
        for f in fs:
            if f["properties"]["note"] == nid:
                f["properties"].update(shade="not_yet_transcribed", note=None, sheets=["1873-p01"])
    _era_feats(build_dir, "1873", placed)
    _notes(build_dir, "1873", lambda n: n.pop(nid))
    done, problems = _sync(gaps_dir, build_dir)
    assert problems == [] and done["closed source_found"] == 1
    h = _rows(gaps_dir)[nid]["properties"]["history"][-1]
    assert (h["status"], h["how"], h["sources"]) == ("closed", "source_found", ["https://example.org/fixture/1873-p01.png"])
    _passes(gaps_dir, build_dir)


# ---------------------------------------------------------------- refusals

def test_a_gap_nothing_fills_is_left_open_and_reported(fx, capsys):
    gaps_dir, build_dir = fx
    _era_feats(build_dir, "1873", lambda fs: fs.pop(0))
    _notes(build_dir, "1873", lambda n: n.pop("1873:1873-pG-0001"))
    assert _cli(gaps_dir, build_dir) == 1
    assert "1873:1873-pG-0001: era 1873 no longer shows this gap" in capsys.readouterr().err
    assert G.status(_rows(gaps_dir)["1873:1873-pG-0001"]) == "open"


def test_sync_refuses_without_the_neighborhoods_copy(fx, tmp_path, capsys, memory_bucket):
    # neither in the local cache nor in the (empty) bucket
    gaps_dir, build_dir = fx
    before = (gaps_dir / G.LOG).read_text()
    assert main(["sync", "--gaps", str(gaps_dir), "--build", str(build_dir), "--data", str(DATA),
                 "--store", str(tmp_path / "no-store"), "--by", BY]) == 1
    assert "no saved city-neighborhoods copy" in capsys.readouterr().err
    assert (gaps_dir / G.LOG).read_text() == before


def test_sync_refuses_without_a_build(fx, tmp_path, capsys):
    gaps_dir, _ = fx
    assert main(["sync", "--gaps", str(gaps_dir), "--build", str(tmp_path / "none"), "--data", str(DATA),
                 "--store", str(STORE), "--by", BY]) == 1
    assert "eras.json is missing" in capsys.readouterr().err


# ---------------------------------------------------------------- a full fixture build

def test_sync_of_a_full_fixture_build_from_an_empty_log_passes_check(deeds_built, tmp_path):
    gaps_dir = tmp_path / "gaps"
    gaps_dir.mkdir()
    shutil.copyfile(DATA / "gaps" / "reasons.json", gaps_dir / G.REASONS)
    shutil.copyfile(G.GAPS_DIR / G.WHERE, gaps_dir / G.WHERE)
    assert G.check(gaps_dir, deeds_built) != []
    done, problems = _sync(gaps_dir, deeds_built)
    assert problems == []
    assert done.get("opened", 0) > 0 and set(done) == {"opened"}
    assert G.check(gaps_dir, deeds_built) == []
    rows = _rows(gaps_dir)
    eras = {e["era"]: e for e in _load(deeds_built / "eras.json")["eras"]}
    for r in rows.values():
        p = r["properties"]
        assert p["years"] == [eras[p["era"]]["year"]] * 2
        assert p["neighborhoods"] and set(p["neighborhoods"]) <= {"North Fixture", "South Fixture"}
        assert p["might_exist"] == [dict(e, checked=None) for e in G.load_where(gaps_dir).get(p["reason"], [])]
    text = (gaps_dir / G.LOG).read_text()
    done, problems = _sync(gaps_dir, deeds_built)
    assert problems == [] and set(done) == {"refreshed"}
    assert (gaps_dir / G.LOG).read_text() == text
