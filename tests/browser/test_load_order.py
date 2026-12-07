"""The hex tiles of city zoom draw before the era's lots.geojson arrives (bead
cambridge-land-ownership-history-7ky): on real data lots.geojson is megabytes and hex.json a few hundred
kilobytes, and the map stood blank until the big file was in. Here every lots.geojson response is held
until the test lets it go.
"""
from __future__ import annotations

import json
from pathlib import Path

from .conftest import settle

# each source's data as the map holds it: {hex id: [shade, owner]} for hex, the feature count for lots
SOURCES = """async () => {
  const m = window.lotByLot.map.map();
  const hex = await m.getSource('hex').getData();
  const lots = await m.getSource('lots').getData();
  return {hex: Object.fromEntries(hex.features.map((f) => [f.properties.hex, [f.properties.shade, f.properties.owner ?? null]])),
          lots: lots.features.length};
}"""

HEX_RENDERED = """() => {
  const m = window.lotByLot && window.lotByLot.map.map();
  return Boolean(m) && m.queryRenderedFeatures({layers: ['hex-fill', 'hex-texture']}).length > 0;
}"""


def _hex(built: Path, era: str) -> dict:
    grid = {f["properties"]["hex"] for f in json.loads((built / "hex" / "grid.geojson").read_text())["features"]}
    tiles = json.loads((built / "eras" / era / "hex.json").read_text(encoding="utf-8"))
    return {h: [t["shade"], t.get("owner")] for h, t in tiles.items() if h in grid}


def _hold_lots(page) -> list:
    held = []
    page.route("**/eras/*/lots.geojson", lambda route: held.append(route))
    return held


def _wait_held(page, held: list) -> None:
    for _ in range(200):
        if held:
            return
        page.wait_for_timeout(50)
    raise AssertionError("no lots.geojson request came")


def test_the_hex_tiles_draw_while_lots_geojson_is_still_loading(page, server, built):
    held = _hold_lots(page)
    page.goto(server)
    page.wait_for_function("document.body.dataset.ready === 'true' || document.body.dataset.error", timeout=60000)
    assert page.evaluate("document.body.dataset.error || ''") == ""
    _wait_held(page, held)
    assert held[0].request.url.endswith("/eras/today/lots.geojson")
    page.wait_for_function(HEX_RENDERED, timeout=30000)
    # today's hex tiles are drawn; its lots are not in, so the era is not marked shown and lot zoom is empty
    assert page.evaluate(SOURCES) == {"hex": _hex(built, "today"), "lots": 0}
    assert page.evaluate("document.body.dataset.eraShown || ''") == ""
    assert page.evaluate("document.body.dataset.zoom") == "city"

    held.pop().continue_()
    page.wait_for_function("document.body.dataset.eraShown === 'today'", timeout=30000)
    settle(page)
    got = page.evaluate(SOURCES)
    assert got["hex"] == _hex(built, "today")
    assert got["lots"] == len(json.loads((built / "eras" / "today" / "lots.geojson").read_text())["features"]) > 0
    assert page.errors == []


def test_a_step_draws_the_new_eras_hex_tiles_before_its_lots_and_never_the_last_eras_lots(page, server, built):
    held = _hold_lots(page)
    page.goto(server)
    page.wait_for_function("document.body.dataset.ready === 'true'", timeout=60000)
    _wait_held(page, held)
    held.pop().continue_()
    page.wait_for_function("document.body.dataset.eraShown === 'today'", timeout=30000)
    eras = page.evaluate("window.lotByLot.eras.map((e) => e.era)")
    other = eras[eras.index("today") - 1]
    assert _hex(built, other) != _hex(built, "today"), "the fixture's two eras differ"

    page.evaluate("(era) => { window.lotByLot.map.setEra(era); }", other)
    _wait_held(page, held)
    for _ in range(200):
        if page.evaluate(SOURCES)["hex"] == _hex(built, other):
            break
        page.wait_for_timeout(50)
    page.wait_for_function(HEX_RENDERED, timeout=30000)
    assert page.evaluate(SOURCES) == {"hex": _hex(built, other), "lots": 0}
    assert page.evaluate("document.body.dataset.eraShown") == "today"

    held.pop().continue_()
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=other, timeout=30000)
    assert page.evaluate(SOURCES)["lots"] > 0
    assert page.errors == []
