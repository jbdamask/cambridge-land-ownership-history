"""Partial eras (docs/DATA.md "Partial eras"; spec "Eras"): a map that names owners on only part of the city.

Outside the map the ground is fog with one note, "No owner found: no map of this year covers this ground.",
id gap-<era>-outside-map, logged as one area row in the gap log and never as one row per piece of ground.
The fixture's partial edition is made here, on a copy of the eras fixture, by marking one edition
`partial: true`; the other edition stays whole-city and must build exactly as before.
"""
import json
import re
import shutil
from pathlib import Path

import pytest
import shapely
from shapely.geometry import mapping, shape

from landmap import gaps as G
from landmap.build import eras, today

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
BY = "e-test"


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _editions(data: Path):
    return _load(data / "atlas" / "editions.json")["editions"]


def _done(data: Path, era: str) -> list[str]:
    p = data / "checks" / f"{era}.json"
    return _load(p)["areas_done"] if p.is_file() else []


def _copy(tmp_path: Path, partial: str, drop_sheets: bool = False) -> Path:
    d = tmp_path / "data"
    shutil.copytree(DATA, d)
    ed = _load(d / "atlas" / "editions.json")
    for e in ed["editions"]:
        if e["era"] == partial:
            e["partial"] = True
    (d / "atlas" / "editions.json").write_text(json.dumps(ed), encoding="utf-8")
    if drop_sheets:
        shutil.rmtree(d / "sheets" / partial)
    return d


def _build(data: Path, out: Path) -> Path:
    today.build(data, STORE, out)
    eras.build(data, STORE, out)
    return out


def _era(out: Path, era: str):
    d = out / "eras" / era
    return _load(d / "lots.geojson")["features"], _load(d / "notes.json")


def _city(out: Path):
    return shape(_load(out / "city.geojson")["features"][0]["geometry"])


def _footprints(data: Path, era: str):
    return shapely.union_all([shape(_load(p)["footprint"]) for p in sorted((data / "sheets" / era).glob("*.json"))])


def _outside(feats, era):
    return [f for f in feats if f["properties"]["note"] == eras.outside_map_id(era)]


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    return _build(DATA, tmp_path_factory.mktemp("base"))


@pytest.fixture(scope="module")
def partial(tmp_path_factory):
    """The done edition (an area transcribed: owners, fog lots and fog ground inside the map) made partial."""
    era = next(e["era"] for e in _editions(DATA) if _done(DATA, e["era"]))
    tmp = tmp_path_factory.mktemp("partial")
    data = _copy(tmp, era)
    return era, data, _build(data, tmp / "build")


def test_fog_outside_the_map_has_one_note_saying_no_map_of_this_year_covers_it(partial):
    era, data, out = partial
    feats, notes = _era(out, era)
    nid = eras.outside_map_id(era)
    assert nid == f"gap-{era}-outside-map"
    outside = _outside(feats, era)
    assert outside, "the fixture's city reaches past the sheet's footprint"
    for f in outside:
        assert f["properties"]["kind"] == "ground" and f["properties"]["shade"] == "fog"
    note = notes[nid]
    assert note["text"] == "No owner found: no map of this year covers this ground."
    assert note["reason"] == "no_sheet_covers" and note["era"] == era
    ed = next(e for e in _editions(data) if e["era"] == era)
    assert [(s["dataset"], s["sheet"], s["url"]) for s in note["searched"]] == [(ed["dataset"], None, ed["catalog_url"])]
    # every no_sheet_covers note of the era is that one note: no ground ids outside the map
    assert [n for n, v in notes.items() if v["reason"] == "no_sheet_covers"] == [nid]


def test_the_fog_outside_the_map_is_the_city_less_the_map_footprints(partial):
    era, data, out = partial
    feats, _ = _era(out, era)
    got = shapely.union_all([shape(f["geometry"]) for f in _outside(feats, era)])
    want = _city(out).difference(_footprints(data, era))
    assert got.symmetric_difference(want).area < 1e-3 * want.area
    assert got.intersection(_footprints(data, era)).area < 1e-6 * want.area


def test_inside_the_map_a_partial_era_builds_like_any_atlas_era(partial, base):
    era, data, out = partial
    feats, notes = _era(out, era)
    base_feats, base_notes = _era(base, era)
    inside = [f for f in feats if f["properties"]["note"] != eras.outside_map_id(era)]
    base_inside = [f for f in base_feats if base_notes.get(f["properties"]["note"] or "", {}).get("reason")
                   != "no_sheet_covers"]
    assert inside == base_inside
    assert {k: v for k, v in notes.items() if v["reason"] != "no_sheet_covers"} == \
        {k: v for k, v in base_notes.items() if v["reason"] != "no_sheet_covers"}
    shades = {(f["properties"]["kind"], f["properties"]["shade"]) for f in inside}
    assert {("lot", "owner"), ("lot", "fog"), ("ground", "fog"), ("ground", "not_yet_transcribed")} <= shades
    assert any(re.fullmatch(rf"{era}:ground-\d{{4}}", n) for n in notes), "fog ground inside the map keeps ground ids"


def test_whole_city_editions_are_unchanged(partial, base):
    era, data, out = partial
    for ed in _editions(data):
        if ed["era"] == era:
            continue
        assert not ed.get("partial")
        assert _era(out, ed["era"]) == _era(base, ed["era"])
        feats, notes = _era(base, ed["era"])
        out_notes = [v for v in notes.values() if v["reason"] == "no_sheet_covers"]
        assert out_notes and not _outside(feats, ed["era"])
        for v in out_notes:
            assert re.fullmatch(rf"{ed['era']}:ground-\d{{4}}", v["id"])
            assert v["text"] == f"No owner found: no placed sheet of the {ed['title']} covers this ground."


def test_before_its_sheets_are_placed_the_fog_covers_the_whole_city(tmp_path):
    era = next(e["era"] for e in _editions(DATA) if not _done(DATA, e["era"]))
    data = _copy(tmp_path, era, drop_sheets=True)
    out = _build(data, tmp_path / "build")
    feats, notes = _era(out, era)
    assert list(notes) == [eras.outside_map_id(era)]
    assert {(f["properties"]["kind"], f["properties"]["shade"]) for f in feats} == {("ground", "fog")}
    got = shapely.union_all([shape(f["geometry"]) for f in feats])
    city = _city(out)
    assert got.symmetric_difference(city).area < 1e-3 * city.area


# ---- the gap log: one area row, never a row per piece --------------------------------------------
def _scope(nid: str) -> str:
    return "ground" if re.search(r":ground-\d{4}$", nid) else "lot"


def _log(out: Path, gaps_dir: Path) -> None:
    """A log with a row for every fog note of the build: the lot and ground rows written as sync would
    (bead cambridge-land-ownership-history-9d0), and the outside-map area row written with add."""
    gaps_dir.mkdir()
    shutil.copyfile(DATA / "gaps" / "reasons.json", gaps_dir / "reasons.json")
    rows = []
    for e in _load(out / "eras.json")["eras"]:
        d = out / "eras" / e["era"]
        if not d.is_dir():
            continue
        feats, notes = _era(out, e["era"])
        srcs = _load(d / "sources.json") if (d / "sources.json").exists() else {}
        fog, unit_lot = {}, {}
        for f in feats:
            if f["properties"]["shade"] == "fog":
                fog.setdefault(f["properties"]["note"], []).append(shape(f["geometry"]))
            elif f["properties"]["shade"] == "condo":  # condominium notes take lot rows too (bead xro, arm.7)
                units = srcs[f["properties"]["source"]]["units"]
                for nid in [f["properties"]["note"]] + [u["note"] for u in units]:
                    if nid:
                        fog.setdefault(nid, []).append(shape(f["geometry"]))
                        unit_lot[nid] = f["properties"]["lot"]
        for nid, geoms in sorted(fog.items()):
            note = notes[nid]
            p = {"id": nid, "era": e["era"], "years": [e["year"], e["year"]], "today_lots": [], "addresses": [],
                 "neighborhoods": [], "reason": note["reason"],
                 "searched": [{k: s.get(k) for k in G.SEARCHED_KEYS} for s in note["searched"]],
                 "might_exist": []}
            geom = json.loads(json.dumps(mapping(shapely.union_all(geoms))))  # tuples to lists, as read from a file
            if nid.startswith("gap-"):
                p.update(scope="area", lot=None)
                G.add({"type": "Feature", "geometry": geom, "properties": p}, gaps_dir, by=BY)
                continue
            scope = _scope(nid)
            p.update(scope=scope, lot=unit_lot.get(nid, nid.split(":", 1)[1]) if scope == "lot" else None,
                     history=[{"date": "2026-12-07", "status": "open", "by": BY, "how": None, "sources": []}])
            rows.append({"type": "Feature", "geometry": geom, "properties": p})
    G.write_rows(gaps_dir / G.LOG, G.read_rows(gaps_dir / G.LOG)[0] + rows)


def _check(gaps_dir: Path, out: Path) -> list[str]:
    """The check's problems, less the deed and city eras' lots.geojson, which landmap.build.eras does not write."""
    return [p for p in G.check(gaps_dir, out) if not p.endswith("lots.geojson is missing")]


def test_the_gap_log_takes_one_area_row_for_the_fog_outside_the_map(partial, tmp_path):
    era, data, out = partial
    gaps_dir = tmp_path / "gaps"
    _log(out, gaps_dir)
    assert _check(gaps_dir, out) == []
    rows =[r for r in G.read_rows(gaps_dir / G.LOG)[0] if r["properties"]["era"] == era
            and r["properties"]["reason"] == "no_sheet_covers"]
    assert [(G.row_id(r), r["properties"]["scope"]) for r in rows] == [(f"gap-{era}-outside-map", "area")]
    want = _city(out).difference(_footprints(data, era))
    assert shape(rows[0]["geometry"]).symmetric_difference(want).area < 1e-3 * want.area


def test_check_fails_when_the_outside_map_fog_has_no_open_area_row(partial, tmp_path):
    era, data, out = partial
    gaps_dir = tmp_path / "gaps"
    _log(out, gaps_dir)
    nid = eras.outside_map_id(era)
    rows = G.read_rows(gaps_dir / G.LOG)[0]
    G.write_rows(gaps_dir / G.LOG, [r for r in rows if G.row_id(r) != nid])
    assert any(p.startswith(f"{nid}: fog ground in era {era} has no open row") for p in G.check(gaps_dir, out))
    # a ground row under that id is no substitute: ground rows are named <era>:ground-<serial>
    row = next(r for r in rows if G.row_id(r) == nid)
    row["properties"]["scope"] = "ground"
    G.write_rows(gaps_dir / G.LOG, [r for r in rows if G.row_id(r) != nid] + [row])
    assert any(p.startswith(f"{nid}: fog ground in era {era} has no open row") for p in G.check(gaps_dir, out))
