"""The legend names the owners behind the colors on screen (bead cambridge-land-ownership-history-arm.36).

John, 2026-12-07: "A fundamental flaw of your UI is that there is no legend, so I have no idea what the
colors mean."

- At city zoom and at lot zoom, in today and in an atlas era, the legend lists the owners holding the most
  ground in view (up to 8), most first, each with the swatch of the color the map draws it in, its name as
  owners.json spells it (the owner card's name) and its share of the ground in view. The expected list is
  worked out here from the built files: hex tiles whose center is in view at city zoom, lot area clipped to
  the view at lot zoom.
- It changes when the era steps, and follows Animated history.
- Hovering the map names the owner, or the shade, under the pointer.
- Clicking a legend owner outlines its lots without moving the map; clicking it again clears the outline.

The eras, lots and owners are drawn from the fixture build, never named here.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from shapely.geometry import box, shape

from .conftest import settle, show_era

MAX_OWNERS = 8
THEME = Path(__file__).resolve().parents[2] / "web" / "theme.css"
SHADE_WORDS = {"fog": "Fog: no saved source names an owner", "not_yet_transcribed": "Not yet transcribed",
               "condo": "Condominium, many owners"}

LEGEND = """() => { const l = document.getElementById('legend');
  return {era: l.dataset.era, zoom: l.dataset.zoom, ready: l.dataset.ready,
    heading: document.getElementById('legend-heading').textContent,
    other: document.getElementById('legend-other').textContent,
    owners: [...l.querySelectorAll('.legend-owner')].map((b) => ({
      owner: b.dataset.owner, color_index: Number(b.dataset.colorIndex), share: Number(b.dataset.share),
      name: b.querySelector('.legend-owner-name').textContent,
      share_text: b.querySelector('.legend-owner-share').textContent,
      swatch: getComputedStyle(b.querySelector('.owner-swatch')).backgroundColor,
      pressed: b.getAttribute('aria-pressed')}))}; }"""


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _eras(built: Path) -> list[dict]:
    return _load(built / "eras.json")["eras"]


def _owners(built: Path, era: str) -> dict:
    return _load(built / "eras" / era / "owners.json")


def _lots(built: Path, era: str) -> list[dict]:
    return _load(built / "eras" / era / "lots.geojson")["features"]


def _theme_rgb(i: int) -> str:
    m = re.search(rf"--owner-{i}:\s*#([0-9a-fA-F]{{6}})", THEME.read_text(encoding="utf-8"))
    r, g, b = (int(m.group(1)[k:k + 2], 16) for k in (0, 2, 4))
    return f"rgb({r}, {g}, {b})"


def _bounds(page) -> list[float]:
    return page.evaluate("""() => { const b = window.lotByLot.map.map().getBounds();
      return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]; }""")


def _ranked(ground: dict, points: dict) -> list[str]:
    ids = set(ground) | set(points)
    return sorted(ids, key=lambda o: (-ground.get(o, 0), -points.get(o, 0), o))


def _expected_city(built: Path, era: str, b: list[float]):
    grid = _load(built / "hex" / "grid.geojson")["features"]
    centers = {}
    for f in grid:
        ring = f["geometry"]["coordinates"][0][:-1]
        centers[f["properties"]["hex"]] = (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
    ground: dict[str, float] = defaultdict(float)
    total = 0
    for h, t in _load(built / "eras" / era / "hex.json").items():
        c = centers.get(h)
        if not c or not (b[0] <= c[0] <= b[2] and b[1] <= c[1] <= b[3]):
            continue
        total += 1
        if t["shade"] == "owner" and t["owner"]:
            ground[t["owner"]] += 1
    return _ranked(ground, {}), {o: g / total for o, g in ground.items()}


def _expected_lot(built: Path, era: str, b: list[float]):
    view = box(*b)
    ground: dict[str, float] = defaultdict(float)
    points: dict[str, int] = defaultdict(int)
    total = 0.0
    for f in _lots(built, era):
        p = f["properties"]
        g = shape(f["geometry"])
        if p["kind"] == "name_point":
            if p["shade"] == "owner" and view.intersects(g):
                points[p["owner"]] += 1
            continue
        a = g.intersection(view).area
        if a <= 0:
            continue
        total += a
        if p["shade"] == "owner" and p["owner"]:
            ground[p["owner"]] += a
    return _ranked(ground, points), {o: (ground.get(o, 0) / total if total else 0) for o in set(ground) | set(points)}


def _wait_legend(page, era: str, zoom: str) -> dict:
    settle(page)
    page.wait_for_timeout(200)  # the legend draws once after the map's burst of draws
    page.wait_for_function("""([era, zoom]) => { const l = document.getElementById('legend');
      return l.dataset.era === era && l.dataset.zoom === zoom && l.dataset.ready === 'true'; }""", arg=[era, zoom])
    return page.evaluate(LEGEND)


def _check(page, built: Path, era: str, zoom: str) -> dict:
    """The legend on show matches the built files for the view, and the map draws each owner in its swatch."""
    legend = _wait_legend(page, era, zoom)
    b = _bounds(page)
    order, share = (_expected_city if zoom == "city" else _expected_lot)(built, era, b)
    owners = _owners(built, era)
    assert [o["owner"] for o in legend["owners"]] == order[:MAX_OWNERS], (era, zoom)
    assert legend["heading"] == ("No owner's ground is in view" if not order else
                                 "Owners in view, by share of the ground" if len(order) <= MAX_OWNERS else
                                 f"{MAX_OWNERS} of {len(order):,} owners in view, by share of the ground")
    for o in legend["owners"]:
        rec = owners[o["owner"]]
        assert o["name"] == rec["name"], o
        assert o["color_index"] == rec["color_index"], o
        assert abs(o["share"] - share[o["owner"]]) < 1e-6, (o, share[o["owner"]])
        assert o["share_text"].endswith("%") or o["share_text"] == "name only, no lot line", o
        assert o["swatch"] == _theme_rgb(o["color_index"]), o
    # the map draws each listed owner in the swatch's color index
    drawn = page.evaluate("""(layers) => window.lotByLot.map.map().queryRenderedFeatures({layers})
      .map((f) => [f.properties.owner, f.properties.color_index])""",
                          ["hex-fill"] if zoom == "city" else ["lot-fill", "name-points"])
    colors = defaultdict(set)
    for owner, ci in drawn:
        colors[owner].add(ci)
    for o in legend["owners"]:
        assert colors[o["owner"]] == {o["color_index"]}, (o, colors.get(o["owner"]))
    assert legend["other"].startswith("Any other color is an owner too")
    return legend


def _owner_lot(built: Path, era: str):
    """A lot with an owner in an era, the one with the largest area."""
    lots = [f for f in _lots(built, era) if f["properties"]["kind"] == "lot" and f["properties"]["shade"] == "owner"]
    assert lots, era
    f = max(lots, key=lambda x: shape(x["geometry"]).area)
    pt = shape(f["geometry"]).representative_point()
    return f["properties"], [pt.x, pt.y]


def _to_lot_zoom(page, point) -> None:
    page.evaluate("(c) => window.lotByLot.map.moveTo({center: c, zoom: 17.5})", point)


def _pixel(page, point) -> tuple[float, float]:
    p = page.evaluate("(c) => { const p = window.lotByLot.map.map().project(c); return [p.x, p.y]; }", point)
    return p[0], p[1]


def test_legend_lists_the_owners_in_view_at_both_zooms(app, built):
    page = app
    eras = [e["era"] for e in _eras(built)]
    atlas = next(e["era"] for e in _eras(built) if e["kind"] == "atlas" and _owners(built, e["era"]))
    for era in ["today", atlas]:
        show_era(page, era)
        page.evaluate("() => window.lotByLot.map.fitTo(window.lotByLot.cityBbox)")
        city = _check(page, built, era, "city")
        if era == "today":
            assert city["owners"], "today's city zoom shows owners"
        lot, pt = _owner_lot(built, era)
        _to_lot_zoom(page, pt)
        legend = _check(page, built, era, "lot")
        assert lot["owner"] in [o["owner"] for o in legend["owners"]]
    assert "today" in eras
    assert page.errors == []


def test_legend_changes_when_the_era_steps_and_follows_animated_history(app, built):
    page = app
    lot, pt = _owner_lot(built, "today")
    _to_lot_zoom(page, pt)
    today = _check(page, built, "today", "lot")
    eras = [e["era"] for e in _eras(built)]
    before = eras[eras.index("today") - 1]
    show_era(page, before)
    other = _check(page, built, before, "lot")
    assert [o["owner"] for o in other["owners"]] != [o["owner"] for o in today["owners"]]

    # Animated history: the legend shows each era as it plays
    page.evaluate("""() => { window.lotByLot.history.options.dwell = 400; window.__legendEras = [];
      new MutationObserver(() => { const l = document.getElementById('legend');
        if (l.dataset.ready === 'true' && window.__legendEras.at(-1) !== l.dataset.era) window.__legendEras.push(l.dataset.era);
      }).observe(document.getElementById('legend'), {attributes: true}); }""")
    played = page.evaluate("window.lotByLot.history.play()")
    assert played["played"] == eras
    _check(page, built, "today", "lot")
    seen = page.evaluate("window.__legendEras")
    assert [e for e in eras if e in seen] == eras, seen
    assert page.errors == []


def test_hover_names_the_owner_or_shade_under_the_pointer(app, built):
    page = app
    lot, pt = _owner_lot(built, "today")
    _to_lot_zoom(page, pt)
    _wait_legend(page, "today", "lot")
    page.mouse.move(*_pixel(page, pt))
    page.wait_for_function("() => !document.getElementById('map-hover').hidden")
    hover = page.evaluate("() => { const h = document.getElementById('map-hover'); return [h.textContent, h.dataset.owner]; }")
    name = _owners(built, "today")[lot["owner"]]["name"]
    others = len(lot["owners"]) - 1
    assert hover[1] == lot["owner"]
    assert hover[0] == name if not others else hover[0].startswith(f"{name} and {others} other owner")

    # the owner card names the same owner
    page.mouse.click(*_pixel(page, pt))
    page.evaluate("window.lotByLot.card.ready()")
    names = page.evaluate("() => [...document.querySelectorAll('#owner-card .card-owner-name')].map((n) => n.textContent)")
    assert name in names

    # a shade at city zoom: a fog hex tile near the middle of the city, clear of the panels
    page.evaluate("() => window.lotByLot.card.close()")
    page.evaluate("() => window.lotByLot.map.fitTo(window.lotByLot.cityBbox)")
    _wait_legend(page, "today", "city")
    hexes = _load(built / "eras" / "today" / "hex.json")
    grid = {f["properties"]["hex"]: f for f in _load(built / "hex" / "grid.geojson")["features"]}
    shaded = [(h, t["shade"]) for h, t in hexes.items() if t["shade"] != "owner"]
    assert shaded
    for h, want in shaded:
        x, y = _pixel(page, list(shape(grid[h]["geometry"]).centroid.coords[0]))
        if not (380 < x < 860 and 140 < y < 660):
            continue
        page.mouse.move(x, y)
        page.wait_for_function("(s) => document.getElementById('map-hover').dataset.shade === s", arg=want)
        assert page.inner_text("#map-hover") == SHADE_WORDS[want]
        break
    else:
        raise AssertionError("no shaded hex tile in the clear middle of the map")
    page.mouse.move(2, 400)  # off the map's tiles: the label goes
    page.wait_for_function("() => document.getElementById('map-hover').hidden")
    assert page.errors == []


def test_clicking_a_legend_owner_outlines_its_ground_without_moving_the_map(app, built):
    page = app
    lot, pt = _owner_lot(built, "today")
    _to_lot_zoom(page, pt)
    legend = _wait_legend(page, "today", "lot")
    owner = legend["owners"][0]["owner"]
    view = page.evaluate("window.lotByLot.map.view()")
    page.click(f".legend-owner[data-owner='{owner}']")
    settle(page)
    assert page.evaluate("window.lotByLot.map.outlined()") == owner
    assert page.get_attribute(f".legend-owner[data-owner='{owner}']", "aria-pressed") == "true"
    outlined = page.evaluate("""() => window.lotByLot.map.map().queryRenderedFeatures({layers: ['territory-lot']})
      .map((f) => f.properties.owners_key)""")
    assert outlined and all(f"\u001f{owner}\u001f" in k for k in outlined)
    after = page.evaluate("window.lotByLot.map.view()")
    assert after["zoom"] == view["zoom"] and after["center"] == view["center"]
    # again: the outline goes
    page.click(f".legend-owner[data-owner='{owner}']")
    settle(page)
    assert page.evaluate("window.lotByLot.map.outlined()") is None
    assert page.evaluate("""() => window.lotByLot.map.map().queryRenderedFeatures({layers: ['territory-lot']}).length""") == 0
    assert page.errors == []
