"""A lot click fetches only what the owner card needs, at most 2 MB of built data before the card lists every
era (spec "What the user does" item 7, acceptance 34; bead arm.40: the card fetched every era's lots, owners,
sources and notes, 165 MB on the build of 2026-12-07).

The page's network log is read from the click to the card being drawn: no era's whole lots, owners, sources,
notes or details file, no overlap.json or chains.json, and at most 2 MB in all. The same holds for an address
search, and opening a source or stepping the era with the card open fetches no era's sources, notes or
details.
"""
from __future__ import annotations

import re

from .conftest import settle
from .test_card import RNG, SEED, _clickable_lot, _click_at_city_zoom, _load, _ready, _search, _single_address

BUDGET = 2_000_000
WHOLE = re.compile(r"/build/(eras/[^/]+/(lots\.geojson|owners\.json|sources\.json|notes\.json|details\.json)"
                   r"|overlap\.json|chains\.json)$")
CARD_ONLY = re.compile(r"/build/eras/[^/]+/(sources\.json|notes\.json|details\.json)$")


class _Log:
    def __init__(self, page):
        self.responses = []
        page.on("response", lambda r: self.responses.append(r) if "/build/" in r.url else None)

    def take(self) -> list[tuple[str, int]]:
        got = [(r.url, len(r.body()) if r.ok else 0) for r in self.responses]
        self.responses = []
        return got


def _fetched_by_the_click(page, log: _Log, act) -> list[tuple[str, int]]:
    settle(page)
    log.take()
    act()
    _ready(page)
    return log.take()


def test_a_lot_click_fetches_one_small_cell_file_never_an_eras_whole_files(app, built):
    page = app
    log = _Log(page)
    lot, pt = _clickable_lot(built)
    got = _fetched_by_the_click(page, log, lambda: _click_at_city_zoom(page, pt))
    assert page.evaluate("window.lotByLot.card.current().lot") == lot, SEED
    assert not [u for u, _ in got if WHOLE.search(u)], (SEED, got)
    assert [u for u, _ in got if "/build/card/" in u], (SEED, got)
    assert sum(n for _, n in got) <= BUDGET, (SEED, got)

    # at lot zoom a second click elsewhere opens the card at once, from its own cell
    feats = _load(built / "eras" / "today" / "lots.geojson")["features"]
    other = RNG.choice([f for f in feats if f["properties"]["kind"] == "lot" and f["properties"]["lot"] != lot])
    from shapely.geometry import shape
    q = shape(other["geometry"]).representative_point()
    page.evaluate("([c, z]) => window.lotByLot.map.moveTo({center: c, zoom: z})",
                  [[q.x, q.y], page.evaluate("window.lotByLot.map.LOT_ZOOM") + 1])
    settle(page)

    def click():
        xy = page.evaluate("(p) => { const r = window.lotByLot.map.map().project(p); return [r.x, r.y]; }", [q.x, q.y])
        page.mouse.click(xy[0], xy[1])
        page.wait_for_function("(lot) => (window.lotByLot.card.current() || {}).lot === lot",
                               arg=other["properties"]["lot"])

    got = _fetched_by_the_click(page, log, click)
    assert not [u for u, _ in got if WHOLE.search(u)], (SEED, got)
    assert sum(n for _, n in got) <= BUDGET, (SEED, got)

    # stepping the era and opening a source with the card open fetch no era's sources, notes or details
    page.locator("#owner-card .card-row[data-era='today'] .card-source").first.click()
    page.wait_for_function("!document.getElementById('source-panel').hidden")
    assert page.evaluate("window.lotByLot.state.get().era") == "today"
    for _ in range(3):
        page.click("#era-previous")
        page.wait_for_function("document.querySelector('#owner-card .card-lot-section').dataset.ready === 'true'")
    settle(page)
    assert not [u for u, _ in log.take() if CARD_ONLY.search(u)], SEED
    assert page.errors == []


def test_an_address_search_fetches_one_small_cell_file(app, built):
    page = app
    log = _Log(page)
    index = _load(built / "search.json")
    overlap = _load(built / "overlap.json")
    a = _single_address(page, sorted([x for x in index["addresses"] if x["lot"] in overlap],
                                     key=lambda x: x["address"]))
    assert a, "the fixture has an address that is the only match for itself, on a lot rule 8 lists lots for"
    got = _fetched_by_the_click(page, log, lambda: _search(page, a["address"]))
    assert page.evaluate("window.lotByLot.card.current().via") == "search"
    assert not [u for u, _ in got if WHOLE.search(u)], got
    # the search reads its own index (search.json, spec item 7: at most 20 MB); the card reads its cell
    assert sum(n for u, n in got if not u.endswith("/search.json")) <= BUDGET, got
    assert page.errors == []
