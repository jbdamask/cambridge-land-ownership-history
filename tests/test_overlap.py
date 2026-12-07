"""Rule 8 (spec acceptance 20) on the fixture, whose 1873 sheet holds a sliver neighbor: a lot whose overlap
with one of today's lots covers at least the rule 8 share of it but vanishes when shrunk by the sheet's
placement error, beside a lot that overlaps it enough (tests/fixtures/make_eras_fixture.py).

The expected rows are computed here lot by lot, from the fixture's traced lots and sheet files.
"""
import json
from pathlib import Path

import pytest
import shapely
from shapely.geometry import shape

from landmap.build import __main__ as B
from landmap.build import geo, overlap

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    B.run(DATA, STORE, out, log=lambda *_: None)
    return out


def _lots(out, era):
    lots = {}
    for f in _load(out / "eras" / era / "lots.geojson")["features"]:
        p = f["properties"]
        if p["kind"] == "lot":
            lots.setdefault(p["lot"], (p, []))[1].append(geo.to_map([shape(f["geometry"])])[0])
    return {k: (p, shapely.union_all(gs)) for k, (p, gs) in lots.items()}


def _expected(out, era):
    """(listed, slivers): the rows rule 8 lists, and the pairs over the share that the error removes."""
    frac = geo.config()["rule8_min_share"]
    sheet_of = {f["properties"]["lot"]: f["properties"]["sheet"]
                for f in _load(DATA / "transcription" / era / "lots.geojson")["features"]
                if f["properties"]["kind"] == "lot"}  # a name point has no area and is never listed
    err = {s: _load(DATA / "sheets" / era / f"{s}.json")["residual_m"] for s in set(sheet_of.values())}
    listed, slivers = {}, []
    for t, (_, tg) in _lots(out, "today").items():
        for lot, (p, pg) in _lots(out, era).items():
            inter = tg.intersection(pg)
            if inter.area < frac * tg.area:
                continue
            if inter.buffer(-err[sheet_of[lot]]).is_empty:
                slivers.append((t, lot))
                continue
            listed.setdefault(t, set()).add((lot, p["owner"], sheet_of[lot]))
    return listed, slivers


def _atlas_eras(out):
    return [e["era"] for e in _load(out / "eras.json")["eras"] if e["kind"] == "atlas"]


def test_the_sliver_neighbor_is_not_listed_and_the_overlapping_lot_is(out):
    built = _load(out / "overlap.json")
    all_slivers = []
    for era in _atlas_eras(out):
        listed, slivers = _expected(out, era)
        all_slivers += [(era, t, lot) for t, lot in slivers]
        got = {t: {(r["lot"], r["owner"], r["sheet"]) for r in rows[era]} for t, rows in built.items() if era in rows}
        assert got == listed, era
        for t, lot in slivers:
            assert lot not in {r["lot"] for r in built.get(t, {}).get(era, [])}
    assert all_slivers, "the fixture holds a sliver neighbor"
    # and at least one today's lot with a sliver neighbor lists the lot that does overlap it
    assert any(built.get(t, {}).get(era) for era, t, _ in all_slivers)


def test_rows_give_the_share_of_today_s_lot_largest_first(out):
    built = _load(out / "overlap.json")
    today = _lots(out, "today")
    frac = geo.config()["rule8_min_share"]
    assert built
    for t, eras in built.items():
        for era, rows in eras.items():
            past = _lots(out, era)
            assert [r["share"] for r in rows] == sorted((r["share"] for r in rows), reverse=True)
            for r in rows:
                share = today[t][1].intersection(past[r["lot"]][1]).area / today[t][1].area
                assert r["share"] == pytest.approx(share, abs=1e-4) and r["share"] >= frac


def test_a_lower_share_lists_more_and_the_error_still_holds(out):
    loose = overlap.compute(DATA, out, min_share=0.0)
    strict = overlap.compute(DATA, out)
    n = lambda d: sum(len(rows) for e in d.values() for rows in e.values())  # noqa: E731
    assert n(loose) >= n(strict)
    for era in _atlas_eras(out):
        _, slivers = _expected(out, era)
        for t, lot in slivers:
            assert lot not in {r["lot"] for r in loose.get(t, {}).get(era, [])}
