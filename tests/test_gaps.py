"""The gap log tool, landmap.gaps: check, add, close and list (docs/DATA.md "Gap log"; acceptance 29).

The fixture, tests/fixtures/gaps/, holds a build (eras 1873 and 1950) and a log: a fog lot, a fog ground,
a deed era's fog lot, a closed row on a lot that now shows an owner, and two wider rows, one open, one
closed. Each test works on a copy, so the fixture is never written.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from landmap import gaps as G
from landmap import paths
from landmap.gaps.__main__ import main

FIX = Path(__file__).parent / "fixtures" / "gaps"
BY = "e-test"

SPEC_ROWS = ["gap-name-search-before-1951", "gap-grantor-index-1896-1973", "gap-probate-after-1924",
             "gap-citywide-owners-1931-2013", "gap-city-fy2014-no-map-lot", "gap-atlas-after-1930",
             "gap-newspaper-transfers"]
SPEC_REASONS = {"no_name_on_sheet", "no_sheet_covers", "chain_stops", "no_city_row", "sheet_missing",
                "index_stops", "no_citywide_list", "not_confirmed_online"}


@pytest.fixture
def fx(tmp_path):
    shutil.copytree(FIX, tmp_path / "fx")
    return tmp_path / "fx" / "log", tmp_path / "fx" / "build"


def _rows(gaps_dir):
    rows, problems = G.read_rows(gaps_dir / G.LOG)
    assert not problems
    return rows


def _by_id(gaps_dir):
    return {G.row_id(r): r for r in _rows(gaps_dir)}


def _write_raw(gaps_dir, rows):
    (gaps_dir / G.LOG).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _edit_row(gaps_dir, rid, fn):
    rows = _rows(gaps_dir)
    for r in rows:
        if G.row_id(r) == rid:
            fn(r["properties"])
    _write_raw(gaps_dir, rows)


def _edit_json(path, fn):
    obj = json.loads(path.read_text(encoding="utf-8"))
    fn(obj)
    path.write_text(json.dumps(obj), encoding="utf-8")


def _wider(**over):
    p = {"id": "gap-test-new", "scope": "source", "era": None, "years": [1930, 1940], "lot": None,
         "today_lots": [], "addresses": [], "neighborhoods": [], "reason": "index_stops",
         "searched": [{"dataset": None, "sheet": None, "book": None, "page": None, "title": "A test index",
                       "url": "https://example.org/index", "result": "The index stops in 1940."}]}
    p.update(over)
    return {"type": "Feature", "geometry": None, "properties": p}


def _row_file(tmp_path, feature):
    f = tmp_path / "row.json"
    f.write_text(json.dumps(feature), encoding="utf-8")
    return f


# ---------------------------------------------------------------- check

def test_check_passes_on_the_fixture(fx):
    gaps_dir, build_dir = fx
    assert G.check(gaps_dir, build_dir) == []
    assert main(["check", "--gaps", str(gaps_dir), "--build", str(build_dir)]) == 0


def test_the_fixture_holds_each_case_check_must_see():
    rows = _by_id(FIX / "log")
    lots = {}
    for era in ("1873", "1950"):
        for f in json.loads((FIX / "build" / "eras" / era / "lots.geojson").read_text())["features"]:
            lots[(era, f["properties"]["note"] or f["properties"]["lot"])] = f["properties"]
    assert lots[("1873", "1873:1873-pG-0001")]["shade"] == "fog" and rows["1873:1873-pG-0001"]["properties"]["scope"] == "lot"
    assert lots[("1873", "1873:ground-0001")]["kind"] == "ground" and lots[("1873", "1873:ground-0001")]["shade"] == "fog"
    assert lots[("1873", "1873-pG-0002")]["shade"] == "owner" and G.status(rows["1873:1873-pG-0002"]) == "closed"
    assert G.status(rows["gap-fixture-filled"]) == "closed"


def _drop(rid):
    def f(gaps_dir, build_dir):
        _write_raw(gaps_dir, [r for r in _rows(gaps_dir) if G.row_id(r) != rid])
    return f


def _close_lot(gaps_dir, build_dir):
    _edit_row(gaps_dir, "1873:1873-pG-0001", lambda p: p["history"].append(
        {"date": "2026-12-08", "status": "closed", "by": BY, "how": "owner_shown", "sources": ["1873:x"]}))


def _lot_shows_owner(gaps_dir, build_dir):
    def fn(fc):
        for f in fc["features"]:
            if f["properties"]["lot"] == "1873-pG-0001":
                f["properties"].update(shade="owner", note=None, owner="1873:Someone", owners=["1873:Someone"])
    _edit_json(build_dir / "eras" / "1873" / "lots.geojson", fn)


def _searched_url(gaps_dir, build_dir):
    _edit_row(gaps_dir, "1873:ground-0001", lambda p: p["searched"][0].update(url="https://example.org/other"))


def _searched_entry_dropped(gaps_dir, build_dir):
    _edit_row(gaps_dir, "1950:9-100", lambda p: p["searched"].pop())


def _searched_book(gaps_dir, build_dir):
    _edit_row(gaps_dir, "1950:9-100", lambda p: p["searched"][0].update(book="7001"))


def _closed_no_source(gaps_dir, build_dir):
    _edit_row(gaps_dir, "1873:1873-pG-0002", lambda p: p["history"][-1].update(sources=[]))


def _wider_closed_no_source(gaps_dir, build_dir):
    _edit_row(gaps_dir, "gap-fixture-filled", lambda p: p["history"][-1].update(sources=[]))


def _lacks_field(gaps_dir, build_dir):
    _edit_row(gaps_dir, "gap-fixture-index-stops", lambda p: p.pop("might_exist"))


def _wrong_type(gaps_dir, build_dir):
    _edit_row(gaps_dir, "1873:ground-0001", lambda p: p.update(years="1873"))


def _wrong_type_list(gaps_dir, build_dir):
    _edit_row(gaps_dir, "1873:1873-pG-0001", lambda p: p.update(neighborhoods="North Fixture"))


def _unknown_reason(gaps_dir, build_dir):
    _edit_row(gaps_dir, "gap-fixture-index-stops", lambda p: p.update(reason="made_up_reason"))


def _shared_id(gaps_dir, build_dir):
    rows = _rows(gaps_dir)
    _write_raw(gaps_dir, rows + [rows[-1]])


def _no_note(gaps_dir, build_dir):
    _edit_json(build_dir / "eras" / "1873" / "notes.json", lambda n: n.pop("1873:ground-0001"))


def _no_build(gaps_dir, build_dir):
    (build_dir / "eras.json").unlink()


BROKEN = [
    ("fog lot with no row", _drop("1873:1873-pG-0001"), "1873:1873-pG-0001: fog lot in era 1873 has no open row"),
    ("fog ground with no row", _drop("1873:ground-0001"), "1873:ground-0001: fog ground in era 1873 has no open row"),
    ("deed era fog with no row", _drop("1950:9-100"), "1950:9-100: fog ground in era 1950 has no open row"),
    ("fog lot whose row is closed", _close_lot, "1873:1873-pG-0001: fog lot in era 1873 has no open row"),
    ("open row with no fog", _lot_shows_owner, "1873:1873-pG-0001: open lot row has no fog under its id in era 1873"),
    ("searched url differs", _searched_url, "1873:ground-0001: searched differs from its fog note's"),
    ("searched entry missing", _searched_entry_dropped, "1950:9-100: searched differs from its fog note's"),
    ("searched book differs", _searched_book, "1950:9-100: searched differs from its fog note's"),
    ("closed lot row with no source", _closed_no_source, "1873:1873-pG-0002: history event 2: a closed event names no source"),
    ("closed wider row with no source", _wider_closed_no_source, "gap-fixture-filled: history event 2: a closed event names no source"),
    ("row lacks a field", _lacks_field, "gap-fixture-index-stops: lacks the field might_exist"),
    ("field of the wrong type", _wrong_type, "1873:ground-0001: years is not [first, last]"),
    ("list field of the wrong type", _wrong_type_list, "1873:1873-pG-0001: neighborhoods is not a list of strings"),
    ("reason not in reasons.json", _unknown_reason, "gap-fixture-index-stops: reason 'made_up_reason' is not in"),
    ("two rows share an id", _shared_id, "gap-fixture-index-stops: 2 rows share this id"),
    ("fog with no note", _no_note, "1873:ground-0001: fog ground in era 1873 has no note"),
    ("no build", _no_build, "eras.json is missing"),
]


@pytest.mark.parametrize("name,breaks,expect", BROKEN, ids=[b[0] for b in BROKEN])
def test_check_fails_on_each_broken_case(fx, name, breaks, expect, capsys):
    gaps_dir, build_dir = fx
    breaks(gaps_dir, build_dir)
    problems = G.check(gaps_dir, build_dir)
    assert any(expect in p for p in problems), problems
    assert main(["check", "--gaps", str(gaps_dir), "--build", str(build_dir)]) == 1
    assert expect in capsys.readouterr().err


def test_check_does_not_ask_rows_for_not_yet_transcribed_ground(fx):
    gaps_dir, build_dir = fx
    shades = [f["properties"]["shade"] for f in
              json.loads((build_dir / "eras" / "1873" / "lots.geojson").read_text())["features"]]
    assert "not_yet_transcribed" in shades
    assert G.check(gaps_dir, build_dir) == []


# A city era added to a copy of the fixture: one condominium with no unit rows, and one whose unit "2" names no
# owner (docs/DATA.md "Gap log": each has a note, so each is a gap with a lot row, though neither is fog).
SQUARE = {"type": "Polygon", "coordinates": [[[-71.1, 42.36], [-71.0995, 42.36], [-71.0995, 42.3604],
                                              [-71.1, 42.3604], [-71.1, 42.36]]]}
SEARCHED = {"dataset": "city-property-fixture", "sheet": None, "book": None, "page": None,
            "title": "Fixture property database", "url": "https://example.org/property.csv"}


def _add_city_era(gaps_dir, build_dir):
    _edit_json(gaps_dir / G.REASONS, lambda r: r["reasons"].update(
        no_unit_row="Fixture: no unit rows.", no_name_on_unit_row="Fixture: the unit's row names no owner."))
    _edit_json(build_dir / "eras.json", lambda e: e["eras"].append(
        {"era": "city", "year": 2026, "kind": "city", "label": "Today", "dataset": "city-property-fixture",
         "title": "Fixture property database", "as_of": None, "fiscal_year": 2027}))
    d = build_dir / "eras" / "city"
    d.mkdir()
    base = {"kind": "lot", "shade": "condo", "owner": None, "owners": [], "color_index": None, "sheets": [],
            "area": None, "address": None}
    (d / "lots.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": SQUARE, "properties": dict(base, lot="5-1", source="city:5-1", note="city:5-1")},
        {"type": "Feature", "geometry": SQUARE, "properties": dict(base, lot="5-2", source="city:5-2", note=None)},
    ]}), encoding="utf-8")
    (d / "sources.json").write_text(json.dumps({
        "city:5-1": {"id": "city:5-1", "units": []},
        "city:5-2": {"id": "city:5-2", "units": [
            {"unit": "1", "name": "Fixture Unit Owner", "co_owner": None, "source": "city:5-2:1", "note": None},
            {"unit": "2", "name": None, "co_owner": None, "source": "city:5-2:2", "note": "city:5-2:2"}]},
    }), encoding="utf-8")
    note = lambda nid, reason: {"id": nid, "era": "city", "text": "Fixture note.", "reason": reason,
                                "searched": [dict(SEARCHED, query=None, store_path="city/property.csv",
                                                  result="Fixture result.")]}
    (d / "notes.json").write_text(json.dumps({"city:5-1": note("city:5-1", "no_unit_row"),
                                              "city:5-2:2": note("city:5-2:2", "no_name_on_unit_row")}),
                                  encoding="utf-8")


def _city_row(rid, lot, reason):
    return {"type": "Feature", "geometry": SQUARE, "properties": {
        "id": rid, "scope": "lot", "era": "city", "years": [2026, 2026], "lot": lot, "today_lots": [lot],
        "addresses": [], "neighborhoods": [], "reason": reason, "searched": [dict(SEARCHED, result="Fixture result.")],
        "might_exist": [], "history": [{"date": "2026-12-07", "status": "open", "by": BY, "how": None, "sources": []}]}}


def test_check_asks_a_row_for_each_condominium_note(fx):
    """A condominium with no unit rows and a unit with no owner named each need an open lot row (bead xro)."""
    gaps_dir, build_dir = fx
    _add_city_era(gaps_dir, build_dir)
    problems = G.check(gaps_dir, build_dir)
    assert any(p.startswith("city:5-1: condominium with no unit rows in era city has no open row") for p in problems)
    assert any(p.startswith("city:5-2:2: condominium unit 2 with no owner named in era city has no open row")
               for p in problems)
    _write_raw(gaps_dir, _rows(gaps_dir) + [_city_row("city:5-1", "5-1", "no_unit_row"),
                                            _city_row("city:5-2:2", "5-2", "no_name_on_unit_row")])
    assert G.check(gaps_dir, build_dir) == []
    assert main(["check", "--gaps", str(gaps_dir), "--build", str(build_dir)]) == 0


def test_check_fails_on_a_unit_row_whose_note_is_gone(fx):
    """A unit that names an owner again has no note; its open row is then reported, as a lot no longer fog."""
    gaps_dir, build_dir = fx
    _add_city_era(gaps_dir, build_dir)
    _write_raw(gaps_dir, _rows(gaps_dir) + [_city_row("city:5-1", "5-1", "no_unit_row"),
                                            _city_row("city:5-2:2", "5-2", "no_name_on_unit_row")])

    def named(s):
        s["city:5-2"]["units"][1].update(name="Fixture Owner Two", note=None)
    _edit_json(build_dir / "eras" / "city" / "sources.json", named)
    _edit_json(build_dir / "eras" / "city" / "notes.json", lambda n: n.pop("city:5-2:2"))
    problems = G.check(gaps_dir, build_dir)
    assert any(p.startswith("city:5-2:2: open lot row has no fog under its id in era city") for p in problems)


def test_a_lot_rows_id_is_its_note_id_with_a_unit_or_without():
    reasons = {"no_unit_row": "x.", "no_name_on_unit_row": "x."}
    assert G.row_problems(_city_row("city:5-2:2", "5-2", "no_name_on_unit_row"), reasons) == []
    assert G.row_problems(_city_row("city:5-2", "5-2", "no_unit_row"), reasons) == []
    for bad in ("city:5-3:2", "city:5-2:", "city:5-22"):
        assert any("id is not <era>:<lot>" in p for p in G.row_problems(_city_row(bad, "5-2", "no_unit_row"), reasons))


# ---------------------------------------------------------------- add

def test_add_writes_a_wider_row_with_its_first_open_event(fx, tmp_path, capsys):
    gaps_dir, build_dir = fx
    assert main(["add", str(_row_file(tmp_path, _wider())), "--gaps", str(gaps_dir), "--by", BY]) == 0
    row = _by_id(gaps_dir)["gap-test-new"]
    p = row["properties"]
    assert list(p) == list(G.FIELDS)
    assert len(p["history"]) == 1
    ev = p["history"][0]
    assert ev["status"] == "open" and ev["by"] == BY and ev["how"] is None and ev["sources"] == []
    assert G.DATE_RE.match(ev["date"])
    # No might_exist in the row file: its reason's places from where.json, each checked null.
    where = json.loads((gaps_dir / "where.json").read_text())["where"]["index_stops"]
    assert p["might_exist"] == [dict(e, checked=None) for e in where]
    ids = [G.row_id(r) for r in _rows(gaps_dir)]
    assert ids == sorted(ids)
    assert G.check(gaps_dir, build_dir) == []


def test_add_keeps_the_row_files_own_places(fx, tmp_path):
    gaps_dir, _ = fx
    own = [{"where": "Somewhere specific", "what": "A record", "url": None, "checked": None}]
    G.add(_wider(might_exist=own), gaps_dir, by=BY)
    assert _by_id(gaps_dir)["gap-test-new"]["properties"]["might_exist"] == own


def test_add_takes_the_agent_from_beads_actor(fx, monkeypatch):
    gaps_dir, _ = fx
    monkeypatch.setenv("BEADS_ACTOR", "e-from-env")
    G.add(_wider(), gaps_dir)
    assert _by_id(gaps_dir)["gap-test-new"]["properties"]["history"][0]["by"] == "e-from-env"
    monkeypatch.delenv("BEADS_ACTOR")
    with pytest.raises(G.GapError):
        G.add(_wider(id="gap-test-other"), gaps_dir)


REFUSED_ADDS = [
    ("lot row", _wider(id="1873:1873-pG-0009", scope="lot", era="1873", lot="1873-pG-0009"), "comes from sync alone"),
    ("ground row", _wider(id="1873:ground-0009", scope="ground", era="1873"), "comes from sync alone"),
    ("id used by an open row", _wider(id="gap-fixture-index-stops"), "already used"),
    ("id used by a closed row", _wider(id="gap-fixture-filled"), "already used"),
    ("id without gap-", _wider(id="probate-after-1924"), "starts with gap-"),
    ("id not lower-case words", _wider(id="gap-Probate_1924"), "lower-case words"),
    ("row with a history", _wider(history=[]), "holds a history"),
    ("missing field", {"type": "Feature", "geometry": None,
                       "properties": {k: v for k, v in _wider()["properties"].items() if k != "searched"}},
     "lacks the field searched"),
    ("unknown reason", _wider(reason="made_up_reason"), "is not in data/gaps/reasons.json"),
    ("years of the wrong type", _wider(years=[1930]), "years is not"),
]


@pytest.mark.parametrize("name,feature,expect", REFUSED_ADDS, ids=[r[0] for r in REFUSED_ADDS])
def test_add_refuses(fx, tmp_path, name, feature, expect, capsys):
    gaps_dir, _ = fx
    before = (gaps_dir / G.LOG).read_text()
    assert main(["add", str(_row_file(tmp_path, feature)), "--gaps", str(gaps_dir), "--by", BY]) == 1
    assert expect in capsys.readouterr().err
    assert (gaps_dir / G.LOG).read_text() == before


# ---------------------------------------------------------------- close

def test_close_appends_a_closed_event_with_each_source(fx, capsys):
    gaps_dir, build_dir = fx
    before = _by_id(gaps_dir)["gap-fixture-index-stops"]["properties"]["history"]
    assert main(["close", "gap-fixture-index-stops", "--how", "source_found", "--source", "1950:9-100",
                 "--source", "https://example.org/index-page", "--gaps", str(gaps_dir), "--by", BY]) == 0
    h = _by_id(gaps_dir)["gap-fixture-index-stops"]["properties"]["history"]
    assert h[:-1] == before
    assert h[-1]["status"] == "closed" and h[-1]["how"] == "source_found" and h[-1]["by"] == BY
    assert h[-1]["sources"] == ["1950:9-100", "https://example.org/index-page"]
    assert G.check(gaps_dir, build_dir) == []


REFUSED_CLOSES = [
    ("lot row", "1873:1873-pG-0001", "source_found", "closed by sync"),
    ("ground row", "1873:ground-0001", "source_found", "closed by sync"),
    ("closed row", "gap-fixture-filled", "source_found", "already closed"),
    ("unknown id", "gap-no-such-row", "source_found", "no row has this id"),
    ("other how", "gap-fixture-index-stops", "owner_shown", "source_found only"),
]


@pytest.mark.parametrize("name,rid,how,expect", REFUSED_CLOSES, ids=[r[0] for r in REFUSED_CLOSES])
def test_close_refuses(fx, name, rid, how, expect, capsys):
    gaps_dir, _ = fx
    before = (gaps_dir / G.LOG).read_text()
    assert main(["close", rid, "--how", how, "--source", "x:1", "--gaps", str(gaps_dir), "--by", BY]) == 1
    assert expect in capsys.readouterr().err
    assert (gaps_dir / G.LOG).read_text() == before


# ---------------------------------------------------------------- list

def _list(capsys, *args):
    assert main(["list", "--gaps", str(FIX / "log"), *args]) == 0
    return capsys.readouterr().out


def test_list_groups_by_era_then_todays_neighborhood(capsys):
    out = _list(capsys).splitlines()
    assert "today's neighborhoods" in out[0] and "4 gaps" in out[0]
    heads = [l for l in out if l and not l.startswith(" ")][1:]
    assert heads == ["Era 1873 (2 gaps)", "Era 1950 (1 gap)", "Across eras (1 gap)"]
    hoods = [l.strip() for l in out if l.startswith("  ") and not l.startswith("    ")]
    assert hoods == ["North Fixture (2 gaps)", "South Fixture (1 gap)", "South Fixture (1 gap)", "No neighborhood (1 gap)"]
    gap_lines = [l.strip() for l in out if l.startswith("    ")]
    assert [l.split(" | ")[0] for l in gap_lines] == [
        "1873:1873-pG-0001", "1873:ground-0001", "1873:ground-0001", "1950:9-100", "gap-fixture-index-stops"]
    # id, reason sentence, then today's address or else the first place a record might be
    assert gap_lines[0] == "1873:1873-pG-0001 | Fixture: the sheet writes no name on the lot. | today's address: 9 Fixture Road"
    assert gap_lines[1].endswith("might be found at: Fixture catalog")
    assert not any("1873-pG-0002" in l or "gap-fixture-filled" in l for l in out)


def test_list_narrows_by_era_and_by_neighborhood(capsys):
    out = _list(capsys, "--era", "1950")
    assert "1950:9-100" in out and "1873:" not in out and "gap-fixture" not in out
    out = _list(capsys, "--neighborhood", "South Fixture")
    ids = [l.strip().split(" | ")[0] for l in out.splitlines() if l.startswith("    ")]
    assert ids == ["1873:ground-0001", "1950:9-100"]
    assert "North Fixture" not in out


def test_list_closed_gives_the_sources_that_filled_each(capsys):
    out = _list(capsys, "--closed")
    assert "1873:1873-pG-0001 " not in out
    lines = {l.strip().split(" | ")[0]: l for l in out.splitlines() if l.startswith("    ")}
    assert set(lines) == {"1873:1873-pG-0002", "gap-fixture-filled"}
    assert lines["1873:1873-pG-0002"].endswith("(owner_shown): 1873:1873-pG-0002")
    assert lines["gap-fixture-filled"].endswith("(source_found): https://example.org/filled")


def test_list_json_prints_the_matching_rows(capsys):
    rows = [json.loads(l) for l in _list(capsys, "--json").splitlines()]
    assert [G.row_id(r) for r in rows] == ["1873:1873-pG-0001", "1873:ground-0001", "1950:9-100", "gap-fixture-index-stops"]
    assert rows[0] == _by_id(FIX / "log")["1873:1873-pG-0001"]
    rows = [json.loads(l) for l in _list(capsys, "--json", "--closed", "--era", "1873").splitlines()]
    assert [G.row_id(r) for r in rows] == ["1873:1873-pG-0002"]


def _run_elsewhere(tmp_path, *args):
    """The command as an agent runs it, from a folder with no build/ and a source store that is not there."""
    env = dict(os.environ, CAMBRIDGE_SOURCE_STORE=str(tmp_path / "no-store"),
               PYTHONPATH=str(paths.ROOT) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    return subprocess.run([sys.executable, "-m", "landmap.gaps", *args], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=60)


def test_list_runs_with_no_build_and_no_store(tmp_path):
    shutil.copytree(FIX / "log", tmp_path / "log")
    r = _run_elsewhere(tmp_path, "list", "--gaps", str(tmp_path / "log"))
    assert r.returncode == 0, r.stderr
    assert "Era 1873 (2 gaps)" in r.stdout
    assert not (tmp_path / "build").exists()


# ---------------------------------------------------------------- the committed log

def test_reasons_hold_the_spec_codes_and_where_lists_places_for_each():
    reasons = G.load_reasons(G.GAPS_DIR)
    assert SPEC_REASONS <= set(reasons)
    assert all(isinstance(s, str) and s.endswith(".") for s in reasons.values())
    where = G.load_where(G.GAPS_DIR)
    assert set(where) == set(reasons)
    for code, places in where.items():
        assert places, code
        for e in places:
            assert set(e) == {"where", "what", "url"} and e["where"] and e["what"], (code, e)


def test_the_committed_log_passes_its_row_checks_and_is_written_in_order():
    text = (G.GAPS_DIR / G.LOG).read_text(encoding="utf-8")
    rows, problems = G.read_rows(G.GAPS_DIR / G.LOG)
    assert not problems
    assert G.log_problems(rows, G.load_reasons(G.GAPS_DIR)) == []
    ids = [G.row_id(r) for r in rows]
    assert ids == sorted(ids)
    assert text == "".join(json.dumps(G._ordered(r), ensure_ascii=False) + "\n" for r in rows)


def test_the_log_starts_with_the_seven_wider_rows_open():
    rows = _by_id(G.GAPS_DIR)
    for rid in SPEC_ROWS:
        assert rid in rows, rid
        assert rows[rid]["properties"]["history"][0]["status"] == "open"
        assert rows[rid]["properties"]["scope"] in G.WIDER_SCOPES


def test_list_of_the_committed_log_runs_with_no_build_and_no_store(tmp_path):
    r = _run_elsewhere(tmp_path, "list")
    assert r.returncode == 0, r.stderr
    for rid in SPEC_ROWS:
        assert rid in r.stdout
