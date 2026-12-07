"""Acceptance 27: every deed era lot names the source of its line (the 2014 era's parcel, a traced 1930 atlas
lot, or a traced recorded plan) and the deeds that make it the same premises; ground no such source draws
shows "not yet transcribed", naming the deed (spec "Owners after 1930" step 7; docs/DATA.md "A deed era, lot
by lot" step 4).
"""
import json
from pathlib import Path

from shapely.geometry import shape

from conftest import DATA, build_deeds
from landmap.build import deeds


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _dump(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def _props(out: Path, era: str, lot: str) -> dict:
    return next(f["properties"] for f in _load(out / "eras" / era / "lots.geojson")["features"]
                if f["properties"]["chain"] == lot)


def _feature(out: Path, era: str, lot: str) -> dict:
    return next(f for f in _load(out / "eras" / era / "lots.geojson")["features"] if f["properties"]["chain"] == lot)


def test_every_deed_era_lot_names_its_line_and_the_deeds_that_make_it(deeds_built):
    plans = {f["properties"]["lot"]: f for f in _load(DATA / "transcription" / "plans" / "lots.geojson")["features"]}
    parcels_2014 = {f["properties"]["lot"]: f for f in
                    _load(deeds_built / "eras" / deeds.LINE_2014 / "lots.geojson")["features"]}
    kinds = set()
    for e in deeds.deed_eras(DATA):
        srcs = _load(deeds_built / "eras" / e["era"] / "sources.json")
        for f in _load(deeds_built / "eras" / e["era"] / "lots.geojson")["features"]:
            p = f["properties"]
            if p["kind"] != "lot":
                assert p["line"] is None
                continue
            line = p["line"]
            assert line and line["lot"] and line["deeds"], p
            assert srcs[p["source"]]["deed"] in line["deeds"]
            chain = [x["deed"] for x in _load(DATA / "chains" / f"{p['chain']}.json")["links"]]
            assert set(line["deeds"]) <= set(chain)
            kinds.add(line["kind"])
            if line["kind"] == "city":
                assert (line["era"], line["sheet"]) == (deeds.LINE_2014, None) and line["lot"] in parcels_2014
            elif line["kind"] == "atlas":
                assert line["era"] == deeds.LINE_1930 and line["sheet"]
            else:
                assert line["kind"] == "plan" and line["era"] == deeds.PLANS
                assert plans[line["lot"]]["properties"]["sheet"] == line["sheet"]
                assert shape(f["geometry"]).equals(shape(plans[line["lot"]]["geometry"]))
    assert kinds == {"city", "plan"}


def test_the_fixture_lines(deeds_built):
    def line(era, lot):
        return _props(deeds_built, era, lot)["line"]

    assert line("1940", "168-47") == {"kind": "city", "era": "2014", "sheet": None, "lot": "168-47",
                                      "deeds": ["rec-53750-198", "rec-24000-100", "rec-4800-50"]}
    assert line("1960", "168-47")["deeds"] == ["rec-53750-198", "rec-24000-100"]
    assert line("1960", "168-51") == {"kind": "city", "era": "2014", "sheet": None, "lot": "168-51",
                                      "deeds": ["reg-1230-180", "rec-9800-77"]}
    for era in ("1940", "1960"):
        assert line(era, "168-48") == {"kind": "plan", "era": "plans", "sheet": "plan-512-33",
                                       "lot": "plan-512-33-0001", "deeds": ["rec-6100-12"]}


def test_ground_no_source_draws_is_not_yet_transcribed_naming_the_deed(deeds_built):
    # 168-52 in 1940: the 1928 certificate counts, but the 2014 line runs through the 1945 one, which does not
    p = _props(deeds_built, "1940", "168-52")
    assert p["kind"] == "ground" and p["shade"] == "not_yet_transcribed" and p["line"] is None
    assert p["registry"] == {"dataset": "registry-registered", "book_page": "934/187", "deed": "cert-41200"}


def test_a_deed_between_that_changes_the_premises_stops_the_2014_line(deeds_data_copy, tmp_path):
    p = deeds_data_copy / "deeds" / "rec-24000-100.json"
    d = _load(p)
    d["premises"] = "changed"
    _dump(p, d)
    out = build_deeds(deeds_data_copy, tmp_path / "out")
    early = _props(out, "1940", "168-47")
    assert early["shade"] == "not_yet_transcribed" and early["registry"]["deed"] == "rec-4800-50"
    # in 1960 the changed deed is the one in force: only the deeds after it must keep the premises
    assert _props(out, "1960", "168-47")["line"]["deeds"] == ["rec-53750-198", "rec-24000-100"]


def test_a_line_waits_for_the_chain_check(deeds_data_copy, tmp_path):
    p = deeds_data_copy / "checks" / "chains" / "168-47.json"
    c = _load(p)
    c["verdicts"].append(dict(c["verdicts"][-1], line_2014="fail", note="The 2014 parcel is larger."))
    _dump(p, c)
    p = deeds_data_copy / "checks" / "plans.json"
    c = _load(p)
    c["verdicts"].append(dict(c["verdicts"][-1], line="fail"))
    _dump(p, c)
    out = build_deeds(deeds_data_copy, tmp_path / "out")
    for era, lot, deed in (("1940", "168-47", "rec-4800-50"), ("1960", "168-47", "rec-24000-100"),
                           ("1940", "168-48", "rec-6100-12")):
        p = _props(out, era, lot)
        assert p["shade"] == "not_yet_transcribed" and p["registry"]["deed"] == deed, (era, lot)


def test_a_chain_borrows_the_traced_1930_lot(deeds_data_copy, tmp_path):
    """A traced and checked 1930 lot, named by the chain and passed by its check, draws each deed era whose
    deeds back to the one before 1930 keep the premises."""
    parcels = _load(Path(__file__).parent / "fixtures" / "store" / "city" / "city-parcels-fy2027"
                    / "ASSESSING_ParcelsFY2027.geojson")
    geom = next(f["geometry"] for f in parcels["features"] if f["properties"]["ML"] == "168-47")
    lot = "1930-p01-0001"
    _dump(deeds_data_copy / "transcription" / "1930" / "lots.geojson", {"type": "FeatureCollection", "features": [{
        "type": "Feature", "geometry": geom, "properties": {
            "kind": "lot", "lot": lot, "sheet": "1930-p01", "status": "traced", "polygon_px": [], "reading": 1,
            "name": None, "crop": None, "crop_box_px": None, "tracer": "t", "reader": "r"}}]})
    _dump(deeds_data_copy / "checks" / "1930.json", {"era": "1930", "areas_done": [], "verdicts": [
        {"lot": lot, "reading": 1, "name": "pass", "line": "pass", "checker": "c", "date": "2026-12-07", "note": ""}]})
    p = deeds_data_copy / "chains" / "168-47.json"
    c = _load(p)
    c.update(line_2014=None, line_1930={"lot": lot, "note": "The 1925 deed's premises."})
    _dump(p, c)
    p = deeds_data_copy / "checks" / "chains" / "168-47.json"
    v = _load(p)
    v["verdicts"].append(dict(v["verdicts"][-1], line_2014=None, line_1930="pass"))
    _dump(p, v)

    out = build_deeds(deeds_data_copy, tmp_path / "out")
    assert _props(out, "1940", "168-47")["line"] == {"kind": "atlas", "era": "1930", "sheet": "1930-p01",
                                                     "lot": lot, "deeds": ["rec-4800-50"]}
    assert _props(out, "1960", "168-47")["line"]["deeds"] == ["rec-24000-100", "rec-4800-50"]
    assert shape(_feature(out, "1940", "168-47")["geometry"]).equals(shape(geom))
