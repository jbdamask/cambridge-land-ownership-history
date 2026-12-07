"""Back on the fixture (bead cambridge-land-ownership-history-3kx; spec rule 6, acceptance 18).

The map makes three kinds of jump: a click-to-zoom at city zoom, an owner card row click and a one-match
address search. After the three in a row, each press of Back returns the map to the view before the last
jump still undone (its era, its center and zoom, and the owner card open on the same place or closed), until
there is nothing left to undo. The same holds for the browser's back. The lot, the era and the address are
drawn at random from the fixture build; none is named here.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from .conftest import settle
from .test_card import _clickable_lot, _ready, _single_address

SEED = random.randrange(1 << 30)
RNG = random.Random(SEED)

# The view on show, as nav.js records it, and whether the owner card is visible
VIEW = """() => ({...window.lotByLot.nav.current(),
  cardShown: !document.getElementById('owner-card').hidden})"""

# True once the map shows view v: same era drawn, same zoom and center, the card on the same place or closed
SHOWS = """(v) => {
  const canon = (x) => JSON.stringify(x, (k, val) => val && typeof val === 'object' && !Array.isArray(val)
    ? Object.fromEntries(Object.entries(val).sort(([a], [b]) => (a < b ? -1 : 1))) : val);
  const c = window.lotByLot.nav.current();
  return document.body.dataset.eraShown === v.era && c.era === v.era
    && Math.abs(c.zoom - v.zoom) < 1e-6
    && Math.abs(c.center[0] - v.center[0]) < 1e-7 && Math.abs(c.center[1] - v.center[1]) < 1e-7
    && canon(c.card) === canon(v.card)
    && document.getElementById('owner-card').hidden === !v.card;
}"""


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _depth(page) -> int:
    return page.evaluate("(history.state && history.state.depth) || 0")


def _view(page) -> dict:
    settle(page)
    return page.evaluate(VIEW)


def _wait_jump(page, depth_before: int) -> None:
    page.wait_for_function("(d) => history.state && history.state.depth === d + 1", arg=depth_before)
    _ready(page)


def _three_jumps(page, built: Path) -> list[dict]:
    """Click-to-zoom, then a row click, then an address search. Returns the view before each and the last."""
    eras = [e["era"] for e in _load(built / "eras.json")["eras"]]
    lot, pt = _clickable_lot(built)
    lot_zoom = page.evaluate("window.lotByLot.map.LOT_ZOOM")
    # at city zoom, with the lot off the map's center; moving by hand is not a jump
    page.evaluate("([c, z]) => window.lotByLot.map.moveTo({center: [c[0] + 0.002, c[1] - 0.001], zoom: z})",
                  [pt, lot_zoom - 2])
    views = [_view(page)]
    assert views[0]["zoom"] < lot_zoom and views[0]["era"] == "today", (SEED, views[0])

    # 1. a click-to-zoom
    d = _depth(page)
    xy = page.evaluate("(p) => { const q = window.lotByLot.map.map().project(p); return [q.x, q.y]; }", pt)
    page.mouse.click(xy[0], xy[1])
    _wait_jump(page, d)
    views.append(_view(page))
    assert views[1]["zoom"] >= lot_zoom and views[1]["card"] and views[1]["card"]["lot"] == lot, (SEED, views[1])

    # 2. an owner card row click, to an era other than the one on show
    era = RNG.choice([e for e in eras if e != views[1]["era"]])
    d = _depth(page)
    page.click(f"#owner-card .card-row[data-era='{era}'] .card-era")
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=era)
    _wait_jump(page, d)
    views.append(_view(page))
    assert views[2]["era"] == era, (SEED, views[2])

    # 3. a one-match address search, for another lot than the one clicked
    index = _load(built / "search.json")
    others = [a for a in index["addresses"] if a["lot"] != lot]
    RNG.shuffle(others)
    a = _single_address(page, others)
    assert a, "the fixture has an address, on another lot, that is the only match for itself"
    d = _depth(page)
    page.fill("#search", a["address"])
    page.press("#search", "Enter")
    _wait_jump(page, d)
    views.append(_view(page))
    assert views[3]["card"] and views[3]["card"]["lot"] == a["lot"], (SEED, a, views[3])
    for before, after in zip(views, views[1:]):
        assert before != after, (SEED, "each jump changes the view", before)
    return views


def _undo_each(page, views: list[dict], press) -> None:
    for i in range(len(views) - 1, 0, -1):
        depth = _depth(page)
        press()
        page.wait_for_function("(d) => history.state && history.state.depth === d - 1", arg=depth)
        page.wait_for_function(SHOWS, arg=views[i - 1])
        _ready(page)
        assert page.evaluate(SHOWS, views[i - 1]), (SEED, i, views[i - 1])
        if views[i - 1]["card"]:
            assert page.evaluate("window.lotByLot.card.current()") == views[i - 1]["card"]
        assert page.is_enabled("#back") == (i - 1 > 0), (SEED, i)


def test_each_press_of_the_back_button_returns_to_the_view_before_each_jump(app, built):
    """Acceptance 18, by the Back button: click-to-zoom, row click and search jump undone one press each."""
    page = app
    assert page.is_disabled("#back"), "nothing to undo on first load"
    views = _three_jumps(page, built)
    assert page.is_enabled("#back")
    _undo_each(page, views, lambda: page.click("#back"))
    assert page.errors == []


def test_each_press_of_the_browser_s_back_returns_to_the_view_before_each_jump(app, built):
    """Acceptance 18, by the browser's back."""
    page = app
    views = _three_jumps(page, built)
    _undo_each(page, views, lambda: page.go_back())
    assert page.errors == []


def test_back_after_undoing_then_jumping_again_undoes_the_new_jump(app, built):
    """A jump after Back replaces what was undone: Back then returns to where that jump came from."""
    page = app
    views = _three_jumps(page, built)
    page.click("#back")
    page.wait_for_function(SHOWS, arg=views[2])
    _ready(page)
    eras = [e["era"] for e in _load(built / "eras.json")["eras"]]
    here = _view(page)
    era = RNG.choice([e for e in eras if e != here["era"]])
    d = _depth(page)
    page.click(f"#owner-card .card-row[data-era='{era}'] .card-era")
    _wait_jump(page, d)
    page.go_back()
    page.wait_for_function(SHOWS, arg=here)
    assert page.evaluate(SHOWS, here), (SEED, here)
    assert page.errors == []
