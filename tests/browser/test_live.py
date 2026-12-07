"""The open page picks up a new build (make live, web/js/live.js; bead cambridge-land-ownership-history-0xu).

A change of build/version.json reloads the era on show in place: the era, the zoom, the view and the open
owner card stay, the new build's lots are drawn, and a notice says "Map updated at <time>" for a few
seconds, then goes; it never shows the landed commit's subject (bead arm.36).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys

import pytest

from landmap import paths

from .conftest import STORE, settle, show_era


def _write(path, obj) -> None:
    path.write_text(json.dumps(obj) + "\n", encoding="utf-8")


@pytest.fixture
def live_build(built, tmp_path):
    """A copy of the fixture build, served on its own, so this test can change it."""
    out = tmp_path / "build"
    shutil.copytree(built, out)
    _write(out / "version.json", {"commit": "a" * 40, "subject": "First build", "built_at": "2026-12-07T15:00:00+00:00"})
    proc = subprocess.Popen(
        [sys.executable, "-m", "landmap.serve", "--port", "0", "--build", str(out), "--store", str(STORE)],
        cwd=paths.ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    first = proc.stdout.readline().strip()
    assert first.startswith("Serving "), first
    try:
        yield out, first.split()[-1]
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def _a_past_lot(out):
    """The first era, other than today, with a lot drawn by a source; that lot's feature."""
    for e in json.loads((out / "eras.json").read_text())["eras"]:
        f = out / "eras" / e["era"] / "lots.geojson"
        if e["era"] == "today" or not f.is_file():
            continue
        for i, feat in enumerate(json.loads(f.read_text())["features"]):
            if feat["properties"]["kind"] == "lot" and feat["geometry"]:
                return e["era"], i, feat
    raise AssertionError("the fixture build has no past era with a lot")


def _center(feat):
    pts = []

    def walk(c):
        if isinstance(c[0], (int, float)):
            pts.append(c)
        else:
            for x in c:
                walk(x)
    walk(feat["geometry"]["coordinates"])
    return [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]


def test_a_new_build_reloads_the_era_in_place_and_says_so(page, live_build):
    out, url = live_build
    era, i, feat = _a_past_lot(out)
    page.goto(url)
    page.wait_for_function("document.body.dataset.ready === 'true' || document.body.dataset.error", timeout=60000)
    assert page.evaluate("document.body.dataset.error || ''") == ""
    settle(page)
    assert page.evaluate("window.lotByLot.live.check()") is False  # the build the page opened on

    # an era, a place at lot zoom and an open owner card, as a user would leave them
    show_era(page, era)
    center = _center(feat)
    place = {"point": center, "era": era, "lot": feat["properties"]["lot"], "address": None, "via": "click"}
    page.evaluate("(c) => window.lotByLot.map.moveTo({center: c, zoom: 18.25})", center)
    page.evaluate("(p) => window.lotByLot.card.open(p)", place)
    settle(page)
    before = page.evaluate("window.lotByLot.nav.current()")
    assert page.evaluate("window.lotByLot.live.check()") is False  # nothing new yet
    assert page.is_hidden("#live-notice")

    # a new build lands: one lot of the era on show changes, and version.json names the commit
    lots_path = out / "eras" / era / "lots.geojson"
    lots = json.loads(lots_path.read_text())
    lots["features"][i]["properties"]["live_marker"] = "second build"
    _write(lots_path, lots)
    _write(out / "version.json", {"commit": "b" * 40, "subject": "Add the owners of one more plate",
                                  "built_at": "2026-12-07T15:02:00+00:00"})

    assert page.evaluate("window.lotByLot.live.check()") is True
    settle(page)
    after = page.evaluate("window.lotByLot.nav.current()")
    assert after["era"] == before["era"] == era
    assert after["card"] == before["card"] == place
    assert after["zoom"] == pytest.approx(before["zoom"], abs=1e-9)
    assert after["center"] == pytest.approx(before["center"], abs=1e-9)
    assert page.evaluate("document.body.dataset.eraShown") == era
    assert page.evaluate("document.body.dataset.zoom") == "lot"
    # the era's data came again from the new build, and the map draws it
    marker = page.evaluate("(i) => window.lotByLot.map.lotsOf(document.body.dataset.era).then((fc) => "
                           "fc.features[i].properties.live_marker)", i)
    assert marker == "second build"
    drawn = page.evaluate("""(lot) => window.lotByLot.map.map().queryRenderedFeatures({layers: ['lot-line']})
        .filter((f) => f.properties.lot === lot).map((f) => f.properties.live_marker)""", feat["properties"]["lot"])
    assert drawn and set(drawn) == {"second build"}
    # the card was shown again for the same place, from the new build
    assert page.evaluate("window.lotByLot.card.current()") == place

    notice = page.locator("#live-notice")
    assert notice.is_visible()
    text = notice.inner_text()
    # the build's time only: never the commit's subject (John, 2026-12-07)
    assert re.fullmatch(r"Map updated at \d{1,2}:\d{2}(\s?[AP]M)?", text), text
    assert "Add the owners" not in text
    assert notice.get_attribute("data-commit") == "b" * 40
    assert page.evaluate("window.lotByLot.live.check()") is False  # the same build is not picked up twice
    page.wait_for_function("document.getElementById('live-notice').hidden", timeout=15000)
    assert page.errors == []
