"""Streets are not lots (docs/DATA.md "Streets are not lots"): in every city era (today, 2014, 2020) a parcel
polygon whose id is listed in data/city/not-lots.json is not drawn, not fog, and has no note, so the gap log
gets no row for it.

The fixture's parcel cuts hold no such polygon, so each test copies the fixture store and adds one polygon
under each listed id to each era's parcels. The ids are read from the fixture's not-lots.json, never written
here (spec check 1).
"""
import json
import shutil
from pathlib import Path

import pytest
from shapely.geometry import box, mapping, shape

from landmap.build import city_eras, today

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
NOT_LOTS = json.loads((DATA / "city" / "not-lots.json").read_text(encoding="utf-8"))["lot_ids"]
MANIFEST = [json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l]
ERAS = json.loads((DATA / "city" / "eras.json").read_text(encoding="utf-8"))["eras"]


def _parcel_files() -> dict[str, tuple[Path, str]]:
    """Era id -> (parcels copy relative to the store, its lot id header)."""
    newest = max(int(r["dataset"][-4:]) for r in MANIFEST if r["dataset"].startswith("city-parcels-fy")
                 and r["store_path"].endswith(".geojson"))
    out = {"today": (next(Path(r["store_path"]) for r in MANIFEST if r["dataset"] == f"city-parcels-fy{newest}"
                          and r["store_path"].endswith(".geojson")), "ML")}
    for e in ERAS:
        p = e["parcels"]
        out[e["era"]] = (next(Path(r["store_path"]) for r in MANIFEST if r["dataset"] == p["dataset"]
                              and r["store_path"].endswith("/" + p["file"])), p["lot_id"])
    return out


def _store_with_not_lots(tmp: Path) -> tuple[Path, dict[str, int]]:
    """A copy of the fixture store whose parcels also hold one polygon per not-lots id, beside the lots;
    and each era's count of polygons that are lots."""
    store = tmp / "store"
    shutil.copytree(STORE, store)
    lots = {}
    for era, (rel, lot_id) in _parcel_files().items():
        p = store / rel
        fc = json.loads(p.read_text(encoding="utf-8"))
        lots[era] = len(fc["features"])
        x0, y0, x1, y1 = shape(fc["features"][0]["geometry"]).bounds
        for i, lid in enumerate(NOT_LOTS):
            g = box(x1 + (i + 1) * (x1 - x0), y0, x1 + (i + 2) * (x1 - x0), y1)
            fc["features"].append({"type": "Feature", "properties": {lot_id: lid}, "geometry": mapping(g)})
        p.write_text(json.dumps(fc), encoding="utf-8")
    return store, lots


def _built(data: Path, store: Path, out: Path) -> dict[str, dict]:
    today.build(data, store, out)
    city_eras.build(data, store, out)
    load = lambda p: json.loads(p.read_text(encoding="utf-8"))
    return {era: {"lots": load(out / "eras" / era / "lots.geojson")["features"],
                  "notes": load(out / "eras" / era / "notes.json"),
                  "sources": load(out / "eras" / era / "sources.json")}
            for era in ["today"] + [e["era"] for e in ERAS]}


def test_the_rule_names_at_least_one_id():
    assert NOT_LOTS, "data/city/not-lots.json lists the ids that are not lots"


def test_a_polygon_that_is_not_a_lot_is_not_drawn_not_fog_and_has_no_note(tmp_path):
    store, lots = _store_with_not_lots(tmp_path)
    built = _built(DATA, store, tmp_path / "out")
    assert set(built) == {"today", "2014", "2020"}
    for era, b in built.items():
        ids = {f["properties"]["lot"] for f in b["lots"]}
        assert not ids & set(NOT_LOTS), era
        assert len(b["lots"]) == lots[era], f"{era}: every other polygon is still a lot"
        for lid in NOT_LOTS:
            assert not [k for k in list(b["notes"]) + list(b["sources"]) if k.split(":")[1] == lid], era


def test_without_the_rule_the_same_polygon_would_be_a_fog_lot_with_a_note(tmp_path):
    """The control: the added polygons reach the build, so the test above holds only because of the rule."""
    store, lots = _store_with_not_lots(tmp_path)
    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    (data / "city" / "not-lots.json").write_text(json.dumps({"lot_ids": [], "note": ""}), encoding="utf-8")
    built = _built(data, store, tmp_path / "out")
    for era, b in built.items():
        fog = {f["properties"]["lot"] for f in b["lots"] if f["properties"]["shade"] == "fog"}
        assert set(NOT_LOTS) <= fog, era
        assert len(b["lots"]) == lots[era] + len(NOT_LOTS), era
        assert all(f"{era}:{lid}" in b["notes"] for lid in NOT_LOTS), era


@pytest.mark.parametrize("module", [today, city_eras])
def test_the_build_stops_without_the_rule_file(tmp_path, module):
    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    (data / "city" / "not-lots.json").unlink()
    with pytest.raises(FileNotFoundError):
        module.build(data, STORE, tmp_path / "out")
