"""Hex tiles and owner colors (spec "What the user sees", acceptance 9 and 12), built from the fixture.

The majority is checked against areas computed here tile by tile, without the build's spatial index.
"""
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import shapely
from shapely.geometry import Polygon, shape

from landmap.build import __main__ as B
from landmap.build import colors, geo, hex as H

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
SHADES = {"owner", "condo", "fog", "not_yet_transcribed"}


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _build(data: Path, out: Path) -> Path:
    B.run(data, STORE, out, log=lambda *_: None)
    return out


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    return _build(DATA, tmp_path_factory.mktemp("build"))


@pytest.fixture(scope="module")
def grid(out):
    fc = _load(out / "hex" / "grid.geojson")["features"]
    ids = [f["properties"]["hex"] for f in fc]
    return ids, geo.to_map([shape(f["geometry"]) for f in fc])


def _city(out):
    return shapely.union_all(geo.to_map([shape(f["geometry"]) for f in _load(out / "city.geojson")["features"]]))


def _eras(out):
    return [e["era"] for e in _load(out / "eras.json")["eras"] if (out / "eras" / e["era"]).is_dir()]


def test_the_tiles_cover_the_city_outline_and_each_touches_it(out, grid):
    ids, tiles = grid
    city = _city(out)
    radius = geo.config()["hex_radius_m"]
    assert len(ids) == len(set(ids)) > 100
    assert city.difference(shapely.union_all(tiles)).area < 1e-6 * city.area
    assert all(shapely.area(shapely.intersection(city, tiles)) > 0)
    assert np.allclose(shapely.area(tiles), 1.5 * np.sqrt(3) * radius ** 2, rtol=1e-3)
    # tiles do not overlap one another
    assert abs(shapely.union_all(tiles).area - shapely.area(tiles).sum()) < 1e-3 * shapely.area(tiles).sum()


def test_every_era_has_tiles_whose_winner_is_an_owner_of_that_era_or_a_shade(out, grid):
    ids = set(grid[0])
    eras = _eras(out)
    assert len(eras) >= 3
    for era in eras:
        hx = _load(out / "eras" / era / "hex.json")
        owners = _load(out / "eras" / era / "owners.json")
        assert hx, era
        assert set(hx) <= ids
        for t in hx.values():
            assert t["shade"] in SHADES
            assert 0 < t["share"] <= 1
            if t["shade"] == "owner":
                assert t["owner"] in owners and t["color_index"] == owners[t["owner"]]["color_index"]
            else:
                assert t["owner"] is None and t["color_index"] is None


def test_the_deed_eras_and_the_2014_and_2020_eras_have_hex_tiles_like_the_others(out):
    """The tests above run over every built era; the fixture's eras include deed eras and past city eras."""
    kinds = {e["era"]: e["kind"] for e in _load(out / "eras.json")["eras"]}
    built = set(_eras(out))
    deed = [e for e in built if kinds[e] == "deed"]
    assert deed and {"2014", "2020", "today"} <= built
    for era in deed:
        shades = {t["shade"] for t in _load(out / "eras" / era / "hex.json").values()}
        # a deed era draws its traced lines in their owners' colors, and the rest "not yet transcribed"
        assert "not_yet_transcribed" in shades, era
    assert any(t["shade"] == "owner" for era in deed for t in _load(out / "eras" / era / "hex.json").values())
    for era in ("2014", "2020"):
        shades = {t["shade"] for t in _load(out / "eras" / era / "hex.json").values()}
        assert {"owner", "condo"} <= shades, era


def _key(p):
    return (p["shade"], p["owner"] if p["shade"] == "owner" else None)


def test_each_tile_takes_whatever_covers_most_of_it(out, grid):
    ids, tiles = grid
    for era in _eras(out):
        hx = _load(out / "eras" / era / "hex.json")
        feats = _load(out / "eras" / era / "lots.geojson")["features"]
        geoms = geo.to_map([shape(f["geometry"]) for f in feats])
        for hid, tile in zip(ids, tiles):
            areas = {}
            for f, g in zip(feats, geoms):
                a = g.intersection(tile).area
                if a > 0:
                    k = _key(f["properties"])
                    areas[k] = areas.get(k, 0) + a
            if not areas:
                assert hid not in hx, (era, hid)
                continue
            best = max(areas.values())
            got = hx[hid]
            assert abs(areas[(got["shade"], got["owner"])] - best) < 1e-6 * tile.area, (era, hid)
            assert got["share"] == pytest.approx(best / tile.area, abs=1e-4)


def test_an_owner_s_lots_add_up_in_a_tile():
    tile = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    sq = lambda x0, x1: Polygon([(x0, 0), (x1, 0), (x1, 10), (x0, 10)])  # noqa: E731
    feats = [{"properties": {"kind": "lot", "shade": "owner", "owner": "e:A", "color_index": 3}},
             {"properties": {"kind": "lot", "shade": "owner", "owner": "e:B", "color_index": 5}},
             {"properties": {"kind": "lot", "shade": "owner", "owner": "e:B", "color_index": 5}},
             {"properties": {"kind": "ground", "shade": "fog", "owner": None, "color_index": None}}]
    geoms = np.array([sq(0, 4), sq(4, 6.5), sq(6.5, 8.5), sq(8.5, 10)], dtype=object)
    got = H.majority([("0,0", tile)], feats, geoms)["0,0"]
    assert got == {"shade": "owner", "owner": "e:B", "color_index": 5, "share": 0.45}


FILLED_KEYS = {"owner", "not_yet_transcribed", "fog"}
FILLED_SHADES = {"owner": {"owner", "condo"}, "not_yet_transcribed": {"not_yet_transcribed"}, "fog": {"fog"}}


def test_each_era_carries_its_three_filled_shares_summing_to_one(out):
    """docs/DATA.md "eras.json" `filled`: by area, inside the city outline, of the ground the era draws."""
    city = _city(out)
    eras = _load(out / "eras.json")["eras"]
    assert {e["kind"] for e in eras} == {"atlas", "deed", "city"}
    for e in eras:
        f = e["filled"]
        if not (out / "eras" / e["era"]).is_dir():
            assert f is None, e["era"]
            continue
        assert set(f) == FILLED_KEYS, e["era"]
        assert all(0 <= v <= 1 for v in f.values()), (e["era"], f)
        assert sum(f.values()) == pytest.approx(1, abs=1e-5), (e["era"], f)
        # each share against each shade's own area, counted here feature by feature
        feats = _load(out / "eras" / e["era"] / "lots.geojson")["features"]
        geoms = geo.to_map([shape(x["geometry"]) for x in feats])
        area = {k: sum(g.intersection(city).area for x, g in zip(feats, geoms)
                       if x["properties"]["kind"] in ("lot", "ground") and x["properties"]["shade"] in shades)
                for k, shades in FILLED_SHADES.items()}
        drawn = shapely.union_all([g for x, g in zip(feats, geoms) if x["properties"]["kind"] != "name_point"])
        total = drawn.intersection(city).area
        for k in FILLED_KEYS:
            # a feature that overlaps another is counted once in `filled`, so `filled` is at most the plain sum
            assert f[k] <= area[k] / total + 1e-5, (e["era"], k)
            assert (f[k] > 0) == (area[k] > 0), (e["era"], k)
    kinds = {e["era"]: e for e in eras}
    assert kinds["today"]["filled"]["owner"] > 0.5 and kinds["today"]["filled"]["not_yet_transcribed"] == 0
    assert any(e["kind"] == "atlas" and 0 < e["filled"]["owner"] < 0.01 for e in eras), \
        "the fixture shows a few atlas lots, a share well under 1% that still reads above 0"


def test_filled_counts_ground_two_features_cover_once_under_owners_first():
    city = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    sq = lambda x0, x1: Polygon([(x0, 0), (x1, 0), (x1, 10), (x0, 10)])  # noqa: E731
    feats = [{"properties": {"kind": "lot", "shade": "owner"}},
             {"properties": {"kind": "lot", "shade": "condo"}},
             {"properties": {"kind": "ground", "shade": "not_yet_transcribed"}},
             {"properties": {"kind": "ground", "shade": "fog"}},
             {"properties": {"kind": "name_point", "shade": "owner"}}]
    # owner 0-3, condo 3-4, "not yet transcribed" 2-6 (2-4 under the lots), fog 6-12 (10-12 outside the city)
    geoms = np.array([sq(0, 3), sq(3, 4), sq(2, 6), sq(6, 12), shapely.Point(8, 5)], dtype=object)
    assert H.filled(city, feats, geoms) == {"owner": 0.4, "not_yet_transcribed": 0.2, "fog": 0.4}
    assert H.filled(city, feats[4:], geoms[4:]) is None


def test_color_indexes_are_in_the_palette_and_neighbors_differ(out):
    cfg = geo.config()
    size = cfg["palette_size"]
    for era in _eras(out):
        owners = _load(out / "eras" / era / "owners.json")
        feats = _load(out / "eras" / era / "lots.geojson")["features"]
        for rec in owners.values():
            assert isinstance(rec["color_index"], int) and 0 <= rec["color_index"] < size
        for f in feats:
            p = f["properties"]
            if p["shade"] == "owner":
                assert p["color_index"] == owners[p["owner"]]["color_index"]
            else:
                assert p["color_index"] is None
        nb = colors._neighbors(feats, geo.to_map([shape(f["geometry"]) for f in feats]), cfg["adjacent_within_m"])
        for a, near in nb.items():
            if len(near) < size:
                assert all(owners[a]["color_index"] != owners[b]["color_index"] for b in near), (era, a)


def test_neighbors_get_different_colors_while_the_palette_allows():
    owners = {f"e:{i}": {"name": f"n{i}"} for i in range(5)}
    ring = {f"e:{i}": {f"e:{(i + 1) % 5}", f"e:{(i - 1) % 5}"} for i in range(5)}
    full = {o: set(owners) - {o} for o in owners}
    got = colors.assign(owners, ring, 3, {}, {})
    assert all(got[a] != got[b] for a in ring for b in ring[a])
    got = colors.assign(owners, full, 3, {}, {})  # five owners all touching, three colors: some must share
    assert set(got.values()) == {0, 1, 2}


def test_a_spelling_in_two_eras_gets_two_colors_unless_a_source_links_them(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    area = _load(data / "areas" / "areas.geojson")["features"][0]["properties"]["id"]
    for p in sorted((data / "checks").glob("*.json")):
        c = _load(p)
        c["areas_done"] = [area]
        p.write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
    out = _build(data, tmp_path / "build")
    by_name = {}
    for era in _eras(out):
        for rec in _load(out / "eras" / era / "owners.json").values():
            by_name.setdefault(rec["name"], []).append(rec)
    # records a saved source links (build/links.json: one deed in force across deed eras, or two city years'
    # rows naming the same owner by the same deed) are one linked owner, with one color where neighbors allow
    links = _load(out / "links.json")["links"] if (out / "links.json").is_file() else []
    group = colors.groups([r["id"] for recs in by_name.values() for r in recs], links)
    for recs in by_name.values():
        apart = {}
        for r in recs:
            apart.setdefault(group[r["id"]], r)
        if len(apart) > 1:  # one spelling, records no source links: no shared color
            assert len({r["color_index"] for r in apart.values()}) == len(apart), recs
    shared = [recs for recs in by_name.values() if len({group[r["id"]] for r in recs}) > 1]
    assert shared, "the fixture holds one spelling in two eras that no source links"
    # a saved source linking the two records makes them one owner, with one color
    recs = shared[0]
    one = colors.groups([r["id"] for r in recs], [{"owners": [r["id"] for r in recs]}])
    owners = {one[r["id"]]: r for r in recs}
    got = colors.assign(owners, {}, 24, {}, {})
    assert len(owners) == 1 and len(set(got.values())) == 1
