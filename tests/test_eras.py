"""The era list and the atlas eras (spec acceptance 4, 6 and 12), built from the fixture over the today
fixture's ground (tests/fixtures/make_eras_fixture.py writes it).

Every case-specific value (edition years, area ids, sheet ids, names) is read from fixture data files.
"""
import json
import shutil
from pathlib import Path

import pytest
import shapely
from PIL import Image
from shapely.geometry import Point, shape

from landmap.build import eras, sources, today
from landmap.store import Store

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _build(data: Path, out: Path) -> dict:
    today.build(data, STORE, out)
    eras.build(data, STORE, out)
    era_list = _load(out / "eras.json")["eras"]
    built = {"dir": out, "eras": era_list}
    for e in era_list:
        d = out / "eras" / e["era"]
        if d.is_dir():
            built[e["era"]] = {name: _load(d / f"{name}.json") for name in ("owners", "sources", "notes")}
            built[e["era"]]["lots"] = _load(d / "lots.geojson")["features"]
    return built


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return _build(DATA, tmp_path_factory.mktemp("build"))


def _copy_data(tmp_path: Path) -> Path:
    d = tmp_path / "data"
    shutil.copytree(DATA, d)
    return d


def _editions():
    return _load(DATA / "atlas" / "editions.json")["editions"]


def _checks(era):
    return _load(DATA / "checks" / f"{era}.json")


def _trans(era):
    return _load(DATA / "transcription" / era / "lots.geojson")["features"]


def _areas():
    return {f["properties"]["id"]: shape(f["geometry"]) for f in _load(DATA / "areas" / "areas.geojson")["features"]}


def _footprints(era):
    return {p.stem: shape(_load(p)["footprint"]) for p in sorted((DATA / "sheets" / era).glob("*.json"))}


def _done_era():
    return next(ed["era"] for ed in _editions() if _checks(ed["era"])["areas_done"])


def _undone_era():
    return next(ed["era"] for ed in _editions() if not _checks(ed["era"])["areas_done"])


def _at(features, pt):
    return [f["properties"] for f in features if shape(f["geometry"]).contains(pt)]


# ---- acceptance 4: the era list -----------------------------------------------------------------
def test_era_list_is_every_edition_then_today_in_year_order(built):
    listed = built["eras"]
    assert [e["year"] for e in listed] == sorted(e["year"] for e in listed)
    atlas = [e for e in listed if e["kind"] == "atlas"]
    assert [(e["era"], e["dataset"], e["title"]) for e in atlas] == \
        sorted(((ed["era"], ed["dataset"], ed["title"]) for ed in _editions()), key=lambda t: t[0])
    assert len(atlas) >= 2
    last = listed[-1]
    assert last["era"] == today.ERA and last["kind"] == "city" and last["fiscal_year"] == last["year"]
    for e in listed:
        assert e["kind"] in ("atlas", "deed", "city") and e["title"] and e["dataset"] and e["label"]


# The deed and city eras in the list, from the fixture's data files: tests/test_era_list.py.


# ---- acceptance 6: owners, fog and "not yet transcribed" in an atlas era ------------------------
def test_each_lot_in_a_transcribed_area_shows_its_checked_owner_or_fog(built):
    era = _done_era()
    areas = _areas()
    done = shapely.union_all([areas[a] for a in _checks(era)["areas_done"]])
    want = {f["properties"]["lot"]: f["properties"] for f in _trans(era)
            if f["properties"]["kind"] == "lot" and done.contains(shape(f["geometry"]).representative_point())}
    assert len(want) >= 4
    got = {f["properties"]["lot"]: f["properties"] for f in built[era]["lots"] if f["properties"]["kind"] == "lot"}
    assert set(got) == set(want)
    b = built[era]
    shades = set()
    for lot, t in want.items():
        p = got[lot]
        shades.add(p["shade"])
        if t["name"] is None:
            assert p["shade"] == "fog" and p["owner"] is None and p["source"] is None
            note = b["notes"][p["note"]]
            assert p["note"] == f"{era}:{lot}"
            assert [s["sheet"] for s in note["searched"]] == [t["sheet"]] and note["text"] and note["reason"]
        else:
            assert p["shade"] == "owner" and p["owner"] == f"{era}:{t['name']}" and p["owners"] == [p["owner"]]
            assert b["owners"][p["owner"]]["name"] == t["name"]
            src = b["sources"][p["source"]]
            assert src["kind"] == "atlas" and src["sheet"] == t["sheet"] and src["plate"]
            assert src["crop"] == t["crop"] and (DATA.parent / src["crop"]).is_file()
            assert src["outline_px"] == t["polygon_px"]
            assert (built["dir"] / src["sheet_image"]).is_file() and 0 < src["sheet_scale"] <= 1
    assert shades == {"owner", "fog"}, "the fixture holds a named lot and a lot with no name"


def test_ground_is_fog_or_not_yet_transcribed_by_where_the_sheets_and_areas_are(built):
    for ed in _editions():
        era = ed["era"]
        feats = built[era]["lots"]
        foot = shapely.union_all(list(_footprints(era).values()))
        done = shapely.union_all([_areas()[a] for a in _checks(era)["areas_done"]] or [shapely.Polygon()])
        for f in feats:
            p, g = f["properties"], shape(f["geometry"])
            inner = g.buffer(-1e-6)  # degrees: ignore shared edges
            if p["shade"] == "not_yet_transcribed":
                assert p["kind"] == "ground" and p["sheets"] and p["note"] is None
                assert set(p["sheets"]) <= set(_footprints(era))
                assert inner.difference(foot).area == 0 or inner.difference(foot).area < 1e-12
            if p["kind"] == "ground" and p["shade"] == "fog":
                note = built[era]["notes"][p["note"]]
                assert note["searched"] and note["text"]
                if note["reason"] == "no_sheet_covers":
                    assert inner.intersection(foot).area < 1e-12
                    assert [s["dataset"] for s in note["searched"]] == [ed["dataset"]]
                else:
                    assert inner.difference(done.intersection(foot)).area < 1e-12
                    assert {s["sheet"] for s in note["searched"]} <= set(_footprints(era))
        shades = {(f["properties"]["kind"], f["properties"]["shade"]) for f in feats}
        assert ("ground", "not_yet_transcribed") in shades and ("ground", "fog") in shades


def test_points_on_the_ground_show_the_right_shade(built):
    era = _done_era()
    feats = built[era]["lots"]
    area = shapely.union_all([_areas()[a] for a in _checks(era)["areas_done"]])
    foot = shapely.union_all(list(_footprints(era).values()))
    city = shape(_load(built["dir"] / "city.geojson")["features"][0]["geometry"])
    lots = shapely.union_all([shape(f["geometry"]) for f in _trans(era) if f["properties"]["kind"] == "lot"])
    named = [shape(f["geometry"]) for f in _name_points(era)]
    # a point under the sheet, outside the area; a point in the city that no sheet covers; a point in the
    # area that no lot covers
    beyond = foot.difference(area.buffer(1e-4)).representative_point()
    uncovered = city.difference(foot.buffer(1e-4)).representative_point()
    bare = area.difference(lots.buffer(1e-5)).difference(shapely.union_all(named).buffer(1e-5)).representative_point()
    assert [p["shade"] for p in _at(feats, beyond)] == ["not_yet_transcribed"]
    assert [p["shade"] for p in _at(feats, uncovered)] == ["fog"]
    assert [p["shade"] for p in _at(feats, bare)] == ["fog"]
    ground = next(shape(f["geometry"]) for f in feats if f["properties"]["note"] == _at(feats, bare)[0]["note"])
    written = any(ground.intersects(n) for n in named)  # a name with no lot line on the same piece of ground
    assert built[era]["notes"][_at(feats, bare)[0]["note"]]["reason"] == \
        ("no_lot_line_on_sheet" if written else "no_name_on_sheet")


def test_ground_with_no_lot_and_no_name_says_so(tmp_path):
    era = _done_era()
    d = _copy_data(tmp_path)
    tp = d / "transcription" / era / "lots.geojson"
    fc = _load(tp)
    fc["features"] = [f for f in fc["features"] if f["properties"]["kind"] == "lot"]
    tp.write_text(json.dumps(fc), encoding="utf-8")
    again = _build(d, tmp_path / "build")
    fog_in = [f["properties"] for f in again[era]["lots"]
              if f["properties"]["kind"] == "ground" and f["properties"]["shade"] == "fog" and f["properties"]["area"]]
    assert fog_in
    for p in fog_in:
        note = again[era]["notes"][p["note"]]
        assert note["reason"] == "no_name_on_sheet" and "no lot or name is drawn" in note["text"]
        assert {s["result"] for s in note["searched"]} == {eras.NO_LOT_ON_GROUND}


def test_a_checked_lot_outside_every_done_area_is_not_shown(built):
    era = _undone_era()
    trans = _trans(era)
    assert trans and all(f["properties"]["kind"] == "lot" for f in trans)
    feats = built[era]["lots"]
    assert not [f for f in feats if f["properties"]["kind"] == "lot"]
    assert built[era]["owners"] == {} and built[era]["sources"] == {}
    for f in trans:
        hits = _at(feats, shape(f["geometry"]).representative_point())
        assert [h["shade"] for h in hits] == ["not_yet_transcribed"]
        assert hits[0]["sheets"] == [f["properties"]["sheet"]]


def _name_points(era):
    return [f for f in _trans(era) if f["properties"]["kind"] == "name_point"]


def test_a_checked_name_point_shows_its_owner_with_a_source_over_fog(built):
    era = _done_era()
    b = built[era]
    want = _name_points(era)
    assert want, "the fixture holds a name point in a done area"
    got = {f["properties"]["lot"]: f for f in b["lots"] if f["properties"]["kind"] == "name_point"}
    assert set(got) == {f["properties"]["id"] for f in want}
    for t in want:
        tp, pt = t["properties"], shape(t["geometry"])
        f = got[tp["id"]]
        p = f["properties"]
        # drawn where the sheet writes the name, as a point: no lot line is made up around it
        assert f["geometry"]["type"] == "Point" and shape(f["geometry"]).equals_exact(pt, 1e-9)
        assert p["shade"] == "owner" and p["owner"] == f"{era}:{tp['name']}" and p["owners"] == [p["owner"]]
        assert p["area"] in _checks(era)["areas_done"] and p["note"] is None
        rec = b["owners"][p["owner"]]
        assert rec["name"] == tp["name"] and tp["id"] in rec["lots"] and p["source"] in rec["sources"]
        src = b["sources"][p["source"]]
        assert src["kind"] == "atlas" and src["sheet"] == tp["sheet"] and src["plate"]
        assert src["crop"] == tp["crop"] and (DATA.parent / src["crop"]).is_file()
        assert src["point_px"] == tp["point_px"] and src["outline_px"] is None
        assert (built["dir"] / src["sheet_image"]).is_file() and 0 < src["sheet_scale"] <= 1
        # the ground under it stays fog, and its note says the sheet writes the name there with no lot line
        under = [q for q in _at(b["lots"], pt) if q["kind"] != "name_point"]
        assert [(q["kind"], q["shade"]) for q in under] == [("ground", "fog")]
        note = b["notes"][under[0]["note"]]
        assert note["reason"] == "no_lot_line_on_sheet" and tp["name"] in note["text"]
        mine = [s for s in note["searched"] if s["sheet"] == tp["sheet"]]
        assert len(mine) == 1 and tp["name"] in mine[0]["result"]


@pytest.mark.parametrize("why", ["failed", "area_not_done"])
def test_a_name_point_not_passed_or_outside_done_areas_is_not_shown(tmp_path, why):
    era = _done_era()
    d = _copy_data(tmp_path)
    cp = d / "checks" / f"{era}.json"
    checks = _load(cp)
    for t in _name_points(era):
        tp = t["properties"]
        if why == "failed":
            checks["verdicts"].append({"lot": tp["id"], "reading": tp["reading"], "name": "fail", "line": None,
                                       "checker": "test", "date": "2026-12-07", "note": "Test verdict."})
        else:
            checks["areas_done"] = []
    cp.write_text(json.dumps(checks), encoding="utf-8")
    again = _build(d, tmp_path / "build")
    feats = again[era]["lots"]
    assert not [f for f in feats if f["properties"]["kind"] == "name_point"]
    for t in _name_points(era):
        assert f"{era}:{t['properties']['name']}" not in again[era]["owners"]
        hits = _at(feats, shape(t["geometry"]))
        assert [(h["kind"], h["shade"]) for h in hits] == [("ground", "not_yet_transcribed")]
        assert t["properties"]["sheet"] in hits[0]["sheets"]


# ---- a name read from a key list (spec "How a name gets onto the map" step 3, 1900 Stadly) --------------
def _with_key_page(tmp_path: Path, listed: bool):
    """A copy of the fixture where the done era's first named lot was read from a key page: the edition
    gains a `key` sheet, listed in the manifest when `listed`, and the lot gains `key`. Returns
    (data dir, era, lot properties, key sheet entry, key manifest row)."""
    era = _done_era()
    d = _copy_data(tmp_path)
    eds = _load(d / "atlas" / "editions.json")
    ed = next(e for e in eds["editions"] if e["era"] == era)
    plate = next(s for s in ed["sheets"] if s.get("kind", "map") == "map")
    ksid = f"{era}-key-test"
    sheet = {"sheet": ksid, "plate": None, "kind": "key", "title": f"Key page of {plate['title']}",
             "image_url": f"{plate['image_url']}?key-page", "catalog_url": plate["catalog_url"]}
    ed["sheets"].append(sheet)
    (d / "atlas" / "editions.json").write_text(json.dumps(eds), encoding="utf-8")
    prow = next(r for r in sources.manifest_rows(d) if r.get("sheet") == plate["sheet"])
    krow = dict(prow, url=sheet["image_url"], sheet=ksid, title=f"{prow['title']}, key page",
                store_path=prow["store_path"].replace(plate["sheet"], ksid))
    if listed:
        mf = next(f for f in sorted((d / "manifest").glob("*.jsonl")) if plate["sheet"] in f.read_text())
        mf.write_text(mf.read_text(encoding="utf-8") + json.dumps(krow) + "\n", encoding="utf-8")
    tp = d / "transcription" / era / "lots.geojson"
    fc = _load(tp)
    p = next(f["properties"] for f in fc["features"] if f["properties"]["kind"] == "lot" and f["properties"]["name"])
    p["key"] = {"sheet": ksid, "crop": p["crop"].replace(".png", "-key.png"), "crop_box_px": [10, 20, 300, 44]}
    tp.write_text(json.dumps(fc), encoding="utf-8")
    return d, era, p, sheet, krow


def test_a_name_read_from_a_key_page_names_the_key_page_and_its_row_crop(tmp_path):
    d, era, t, sheet, krow = _with_key_page(tmp_path, listed=True)
    b = _build(d, tmp_path / "build")[era]
    lot = next(f["properties"] for f in b["lots"] if f["properties"]["lot"] == t["lot"])
    assert lot["shade"] == "owner" and lot["owner"] == f"{era}:{t['name']}"
    src = b["sources"][lot["source"]]
    # the plate is still the source's sheet, and its crop is the lot's printed number on the plate
    assert src["sheet"] == t["sheet"] and src["crop"] == t["crop"] and src["outline_px"] == t["polygon_px"]
    assert src["key"] == {"sheet": sheet["sheet"], "title": krow["title"], "url": krow["url"],
                          "store_path": krow["store_path"], "fetched_at": krow["fetched_at"],
                          "crop": t["key"]["crop"], "crop_box_px": t["key"]["crop_box_px"]}
    # every other atlas source has no key
    assert all(s["key"] is None for sid, s in b["sources"].items() if sid != lot["source"])


def test_a_name_read_from_a_key_page_with_no_saved_copy_is_not_shown(tmp_path):
    d, era, t, _, _ = _with_key_page(tmp_path, listed=False)
    b = _build(d, tmp_path / "build")[era]
    assert not [f for f in b["lots"] if f["properties"]["lot"] == t["lot"]]
    assert f"{era}:{t['name']}" not in b["owners"] or t["lot"] not in b["owners"][f"{era}:{t['name']}"]["lots"]
    hits = _at(b["lots"], shape(next(f["geometry"] for f in _trans(era)
                                     if f["properties"]["lot"] == t["lot"])).representative_point())
    assert [h["shade"] for h in hits if h["kind"] == "ground"] == ["not_yet_transcribed"]


def test_areas_say_which_eras_they_are_done_in(built):
    fc = _load(built["dir"] / "areas.geojson")
    done = {f["properties"]["id"]: f["properties"]["done_in"] for f in fc["features"]}
    for aid in done:
        assert done[aid] == [ed["era"] for ed in _editions() if aid in _checks(ed["era"])["areas_done"]]
    assert any(done.values())


# ---- acceptance 12: owners belong to one era ----------------------------------------------------
def test_no_owner_record_spans_two_eras(built):
    seen = {}
    for e in built["eras"]:
        if e["era"] not in built:
            continue
        for oid, rec in built[e["era"]]["owners"].items():
            assert oid == f"{e['era']}:{rec['name']}" and rec["era"] == e["era"]
            assert oid not in seen, (oid, seen.get(oid))
            seen[oid] = e["era"]
            for sid in rec["sources"]:
                assert built[e["era"]]["sources"][sid]["era"] == e["era"]
    links = built["dir"] / "links.json"
    if links.is_file():
        for link in _load(links)["links"]:
            assert link["source"]["url"] and len({o.split(":", 1)[0] for o in link["owners"]}) >= 2


def test_one_spelling_in_two_eras_gives_two_owner_records(tmp_path):
    d = _copy_data(tmp_path)
    undone = _undone_era()
    cp = d / "checks" / f"{undone}.json"
    checks = _load(cp)
    checks["areas_done"] = sorted(_areas())
    cp.write_text(json.dumps(checks), encoding="utf-8")
    built = _build(d, tmp_path / "build")
    names = {e: {r["name"]: oid for oid, r in built[e]["owners"].items()} for e in (undone, _done_era())}
    shared = set(names[undone]) & set(names[_done_era()])
    assert shared, "the fixture holds one spelling in both editions"
    for name in shared:
        a, b = names[undone][name], names[_done_era()][name]
        assert a != b and a == f"{undone}:{name}" and b == f"{_done_era()}:{name}"
        assert not set(built[undone]["owners"][a]["sources"]) & set(built[_done_era()]["owners"][b]["sources"])


# ---- fog ground ids and sheet web copies --------------------------------------------------------
def test_fog_ground_keeps_the_id_of_its_open_gap_row(tmp_path, built):
    era = _done_era()
    feats = built[era]["lots"]
    ground = [f for f in feats if f["properties"]["kind"] == "ground" and f["properties"]["shade"] == "fog"]
    assert len(ground) >= 2
    kept, other = ground[0], ground[1]
    d = _copy_data(tmp_path)
    (d / "gaps").mkdir(exist_ok=True)  # the fixture's gaps/ holds reasons.json and no log
    row = {"type": "Feature", "geometry": kept["geometry"], "properties": {
        "id": f"{era}:ground-0007", "scope": "ground", "era": era,
        "history": [{"date": "2026-12-07", "status": "open", "by": "test", "how": None, "sources": []}]}}
    (d / "gaps" / "gaps.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    again = _build(d, tmp_path / "build")
    ids = {}
    for f in again[era]["lots"]:
        if f["properties"]["kind"] == "ground" and f["properties"]["shade"] == "fog":
            ids[f["properties"]["note"]] = shape(f["geometry"])
    assert ids[f"{era}:ground-0007"].equals_exact(shape(kept["geometry"]), 1e-9)
    assert f"{era}:ground-0008" in ids and shape(other["geometry"]).equals_exact(ids[f"{era}:ground-0008"], 1e-9)


# ---- tie marks (docs/DATA.md "Tie marks") --------------------------------------------------------
def _tie(tmp_path, *, named_again=None, confirmed=True):
    """The done era's first no-name lot read again (reading 2) as held with its first named lot through a tie
    mark, and passed; or, with confirmed=False, read again as no-name noting a possible tie mark. With
    named_again, the named lot is read again under that spelling and passed. Returns (built era, tied lot,
    named lot's properties)."""
    era = _done_era()
    d = _copy_data(tmp_path)
    tp = d / "transcription" / era / "lots.geojson"
    fc = _load(tp)
    lots = [f["properties"] for f in fc["features"] if f["properties"]["kind"] == "lot"]
    tied = next(p for p in lots if p["name"] is None)
    named = next(p for p in lots if p["name"] is not None and p["sheet"] == tied["sheet"])
    tied["reading"] = 2
    tied["held_with"] = named["lot"]
    if confirmed:
        tied["name"], tied["crop"], tied["crop_box_px"] = named["name"], named["crop"], named["crop_box_px"]
    verdict = {"name": "pass", "line": "pass", "checker": "test", "date": "2026-12-07", "note": "Test verdict."}
    cp = d / "checks" / f"{era}.json"
    checks = _load(cp)
    checks["verdicts"].append({"lot": tied["lot"], "reading": 2, **verdict})
    if named_again:
        named["name"] = named_again
        named["reading"] += 1
        checks["verdicts"].append({"lot": named["lot"], "reading": named["reading"], **verdict})
    tp.write_text(json.dumps(fc), encoding="utf-8")
    cp.write_text(json.dumps(checks), encoding="utf-8")
    return _build(d, tmp_path / "build")[era], era, tied["lot"], named


def test_a_lot_held_with_a_named_lot_by_a_tie_mark_shows_that_owner_with_the_mark_as_source(tmp_path):
    b, era, lot, named = _tie(tmp_path)
    got = {f["properties"]["lot"]: f["properties"] for f in b["lots"] if f["properties"]["kind"] == "lot"}
    p = got[lot]
    assert p["shade"] == "owner" and p["owner"] == f"{era}:{named['name']}" and p["note"] is None
    assert got[named["lot"]]["owner"] == p["owner"], "both lots show one owner record"
    assert {lot, named["lot"]} <= set(b["owners"][p["owner"]]["lots"])
    src = b["sources"][p["source"]]
    assert src["held_with"] == named["lot"] and src["crop"] and src["outline_px"]
    assert b["sources"][got[named["lot"]]["source"]]["held_with"] is None
    assert f"{era}:{lot}" not in b["notes"]


def test_a_tied_lot_waits_while_the_lot_it_is_held_with_carries_another_name(tmp_path):
    b, era, lot, named = _tie(tmp_path, named_again="Someone Else Test")
    assert lot not in {f["properties"]["lot"] for f in b["lots"] if f["properties"]["kind"] == "lot"}
    assert f"{era}:{lot}" not in b["notes"]


def test_a_possible_tie_mark_the_check_could_not_confirm_leaves_fog_with_a_note_saying_so(tmp_path):
    b, era, lot, named = _tie(tmp_path, confirmed=False)
    p = next(f["properties"] for f in b["lots"] if f["properties"]["lot"] == lot)
    assert p["shade"] == "fog" and p["owner"] is None and p["note"] == f"{era}:{lot}"
    note = b["notes"][p["note"]]
    assert note["reason"] == "no_name_on_sheet"
    assert named["lot"] in note["text"] and "could not confirm" in note["text"]
    assert named["lot"] in note["searched"][0]["result"]


def test_sheet_web_copy_is_downscaled_with_its_scale(tmp_path, monkeypatch):
    rows = sources.manifest_rows(DATA)
    row = next(r for r in rows if r.get("sheet"))
    monkeypatch.setattr(sources, "WEB_MAX_SIDE", 300)
    scale = sources.sheet_web_copy(Store(root=STORE, data_dir=DATA), row, tmp_path)
    with Image.open(STORE / row["store_path"]) as full, Image.open(tmp_path / "sheets" / f"{row['sheet']}.jpg") as web:
        assert web.format == "JPEG" and max(web.size) == 300
        assert abs(scale - web.size[0] / full.size[0]) < 1e-9 and scale < 1
    assert Image.MAX_IMAGE_PIXELS > 89_478_485, "the image size limit is raised for large sheets"


# Four corners of a fog piece of the real 1854 build, in the map CRS, cut down to the part that fails: a seam
# of almost no width runs out to the third corner and back. Valid here; projected to WGS84 it crosses
# itself, and snapping it to the grid raised "unable to assign free hole to a shell".
FOLDED_SEAM = [(235423.80139177336, 902443.4278987118), (235428.14103878124, 902496.4021472867),
               (235339.67493689072, 902515.1471876579), (235462.2205358625, 902489.1810588137)]
# A 100 m square with a hole whose corner is 2 mm from the shell: on the 1e-7 degree grid they touch.
SQUARE = [(235400, 902400), (235500, 902400), (235500, 902500), (235400, 902500)]
HOLE_AT_SHELL = [(235400.002, 902450), (235450, 902440), (235450, 902460)]


@pytest.mark.parametrize("piece", [shapely.Polygon(FOLDED_SEAM), shapely.Polygon(SQUARE, [HOLE_AT_SHELL])],
                         ids=["seam folds once projected", "hole touches shell on the grid"])
def test_a_piece_that_folds_or_touches_on_the_grid_is_written(piece):
    assert piece.is_valid
    w = eras._to_wgs84(piece)
    assert w.geom_type == "Polygon" and w.is_valid
    assert shapely.set_precision(w, eras.WGS84_GRID, mode="pointwise").equals_exact(w, 0), "on the grid"
    assert abs(eras._to_map(w).area - piece.area) < 1, "the ground keeps its area to within a square metre"
