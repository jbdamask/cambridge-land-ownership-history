"""It still plays (check 6; bead cambridge-land-ownership-history-3kx; spec "Animated history", acceptance 10).

In headless Chromium on the fixture, at city zoom and again at lot zoom: a search, a click on a lot, a step
through every era from today back to the first era and forward again, then Animated history from the first
era to today, paused midway and resumed. The era list is read from the built eras.json, never named here.
Animated history must draw every era once, in order, without changing the zoom, stop on the era on show when
paused, go on from there when pressed again, and end on today and stay there.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from .conftest import settle
from .test_card import _clickable_lot, _ready, _single_address

SEED = random.randrange(1 << 30)
RNG = random.Random(SEED)
DWELL = 150  # ms each era stays on show while it plays; the page's own default is longer

# Records each era drawn (body data-era-shown) and each zoom seen (body data-zoom) from now on
RECORD = """() => {
  window.played = []; window.zooms = [document.body.dataset.zoom];
  new MutationObserver(() => {
    const e = document.body.dataset.eraShown, z = document.body.dataset.zoom;
    if (window.played[window.played.length - 1] !== e) window.played.push(e);
    if (window.zooms[window.zooms.length - 1] !== z) window.zooms.push(z);
  }).observe(document.body, {attributes: true, attributeFilter: ['data-era-shown', 'data-zoom']});
}"""

STATE = "document.getElementById('animated-history').dataset.state"
MARKED = "[...document.querySelectorAll('#owner-card .card-row[aria-current=\"true\"]')].map(r => r.dataset.era)"


def _eras(built: Path) -> list[dict]:
    return json.loads((built / "eras.json").read_text(encoding="utf-8"))["eras"]


def _wait_shown(page, era: str) -> None:
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=era)


def _search_then_back(page, built: Path) -> None:
    index = json.loads((built / "search.json").read_text(encoding="utf-8"))
    addresses = list(index["addresses"])
    RNG.shuffle(addresses)
    a = _single_address(page, addresses)
    assert a, "the fixture has an address that is the only match for itself"
    zoom_before = page.evaluate("window.lotByLot.map.view().zoom")
    page.fill("#search", a["address"])
    page.press("#search", "Enter")
    page.wait_for_function("history.state && history.state.depth === 1")
    _ready(page)
    assert page.evaluate("document.body.dataset.zoom") == "lot", (SEED, a)
    assert page.text_content("#owner-card .card-title") == a["address"], (SEED, a)
    page.click("#back")
    page.wait_for_function("(z) => Math.abs(window.lotByLot.map.view().zoom - z) < 1e-6", arg=zoom_before)
    page.wait_for_function("document.getElementById('owner-card').hidden")
    settle(page)


def _click_a_lot(page, built: Path) -> list[float]:
    lot, pt = _clickable_lot(built)
    lot_zoom = page.evaluate("window.lotByLot.map.LOT_ZOOM")
    page.evaluate("([c, z]) => window.lotByLot.map.moveTo({center: [c[0] + 0.002, c[1] - 0.001], zoom: z})",
                  [pt, lot_zoom - 2])
    settle(page)
    assert page.evaluate("document.body.dataset.zoom") == "city"
    xy = page.evaluate("(p) => { const q = window.lotByLot.map.map().project(p); return [q.x, q.y]; }", pt)
    page.mouse.click(xy[0], xy[1])
    page.wait_for_function("!document.getElementById('owner-card').hidden")
    _ready(page)
    assert page.evaluate("document.body.dataset.zoom") == "lot"
    assert page.evaluate("window.lotByLot.card.current().lot") == lot, (SEED, lot)
    return pt


def _step_through_every_era(page, eras: list[dict]) -> None:
    ids = [e["era"] for e in eras]
    assert page.evaluate("window.lotByLot.state.get().era") == ids[-1] == "today"
    order = list(reversed(ids))[1:] + ids[1:]  # back to the first era, then forward to today
    for era in order:
        i = ids.index(page.evaluate("window.lotByLot.state.get().era"))
        page.click("#era-previous" if ids.index(era) < i else "#era-next")
        _wait_shown(page, era)
        e = eras[ids.index(era)]
        assert page.text_content("#era-banner-label") == e["label"]
        assert page.evaluate(MARKED) == [era], (SEED, era)
        assert page.is_disabled("#era-previous") == (era == ids[0])
        assert page.is_disabled("#era-next") == (era == ids[-1])


def _animated_history(page, eras: list[dict], zoom: str) -> None:
    ids = [e["era"] for e in eras]
    assert len(ids) >= 3, "the fixture has an era between the first and today to pause on"
    page.evaluate("(ms) => { window.lotByLot.history.options.dwell = ms; }", DWELL)
    assert page.is_visible("#animated-history")
    assert page.evaluate(STATE) == "idle"
    assert page.text_content("#animated-history").strip() == "Animated history"
    page.evaluate(RECORD)
    depth = page.evaluate("history.state.depth")

    page.click("#animated-history")
    assert page.evaluate(STATE) == "playing"
    assert page.text_content("#animated-history").strip() == "Pause"
    mid = ids[len(ids) // 2]
    _wait_shown(page, mid)
    page.click("#animated-history")  # Pause
    assert page.evaluate(STATE) == "paused"
    stopped = page.evaluate("window.lotByLot.state.get().era")
    assert stopped != ids[-1], (SEED, "paused before today")
    _wait_shown(page, stopped)
    page.wait_for_timeout(DWELL * 5)
    assert page.evaluate("document.body.dataset.eraShown") == stopped, "Pause stops on the era on show"
    assert page.evaluate("window.lotByLot.state.get().era") == stopped
    assert page.evaluate(MARKED) == [stopped], "the card marks the row of the era on show"
    assert page.text_content("#animated-history").strip() == "Animated history"

    page.click("#animated-history")  # resumes
    page.wait_for_function(f"{STATE} === 'idle'", timeout=60000)
    _wait_shown(page, ids[-1])
    page.wait_for_timeout(DWELL * 5)
    assert page.evaluate("document.body.dataset.eraShown") == ids[-1], "it ends on today and stays there"
    assert page.evaluate(STATE) == "idle"
    played = page.evaluate("window.played")
    assert played == ids, (SEED, "every era once, in order, from the first to today", played)
    assert page.evaluate("window.zooms") == [zoom], (SEED, "at the current zoom")
    assert page.evaluate("document.body.dataset.zoom") == zoom
    assert page.evaluate(MARKED) == [ids[-1]]
    assert page.evaluate("history.state.depth") == depth, "playing is not a jump"


@pytest.mark.parametrize("zoom", ["city", "lot"])
def test_it_plays(app, built, zoom):
    """Check 6 and acceptance 10: search, click a lot, step every era, then Animated history at one zoom."""
    page = app
    eras = _eras(built)
    _search_then_back(page, built)
    pt = _click_a_lot(page, built)
    _step_through_every_era(page, eras)
    if zoom == "city":
        lot_zoom = page.evaluate("window.lotByLot.map.LOT_ZOOM")
        page.evaluate("([c, z]) => window.lotByLot.map.moveTo({center: c, zoom: z})", [pt, lot_zoom - 2])
        settle(page)
    assert page.evaluate("document.body.dataset.zoom") == zoom
    _animated_history(page, eras, zoom)
    assert page.errors == []


def test_play_resolves_with_the_eras_played_and_a_step_by_hand_pauses_it(app, built):
    """play() and pause(), as the assistant's play_history and pause_history will call them."""
    page = app
    ids = [e["era"] for e in _eras(built)]
    page.evaluate("(ms) => { window.lotByLot.history.options.dwell = ms; }", DWELL)
    result = page.evaluate("window.lotByLot.history.play()")
    assert result == {"played": ids, "stopped": ids[-1]}, (SEED, result)
    assert page.evaluate(STATE) == "idle"

    # a step by hand while it plays pauses it on the era stepped to; pressing again plays on from there
    page.evaluate("window.lotByLot.history.options.dwell = 2000")
    page.click("#animated-history")
    _wait_shown(page, ids[0])
    page.click("#era-next")
    _wait_shown(page, ids[1])
    assert page.evaluate(STATE) == "paused"
    page.evaluate("(ms) => { window.lotByLot.history.options.dwell = ms; }", DWELL)
    result = page.evaluate("window.lotByLot.history.play()")
    assert result == {"played": ids[2:], "stopped": ids[-1]}, (SEED, result)
    assert page.errors == []
