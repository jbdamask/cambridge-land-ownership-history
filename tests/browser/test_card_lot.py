"""The lot section at the top of the owner card (bead cambridge-land-ownership-history-arm.39).

Clicking a lot shows, for the era on show, the lot's own details: in a city era (today and 2014 here) the
map-lot, address, property class, land area as the city gives it, the drawn area and the last deed's date
and book and page, each as the era's built details.json gives them; in an atlas era the atlas, sheet and
plate of the lot's source. The section follows each era step, its Source button opens the city row and
parcels in the source panel, and no sale price or mailing address appears on the card or the panel.

The lot is drawn from the fixture build, never named here.
"""
from __future__ import annotations

import json
from pathlib import Path

from .conftest import show_era
from .test_card import RNG, SEED, _click_at_city_zoom, _clickable_lot, _eras, _files, _under

SQ_FT_PER_M2 = 10.7639


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _whole(n: float) -> str:
    return f"{int(n + 0.5):,}"


def _section(page, era: str) -> dict:
    page.wait_for_function("""(era) => { const s = document.querySelector('#owner-card .card-lot-section');
      return s && s.dataset.era === era && s.dataset.ready === 'true'; }""", arg=era)
    return page.evaluate("""() => { const s = document.querySelector('#owner-card .card-lot-section');
      const facts = {}; for (const dd of s.querySelectorAll('dd[data-fact]')) facts[dd.dataset.fact] = dd.textContent;
      return {lot: s.dataset.lot, title: s.querySelector('.card-lot-title').textContent, facts, text: s.textContent,
              source: s.querySelectorAll('.card-lot-source').length}; }""")


def _city_want(built: Path, era: str, f: dict) -> dict:
    rec = _load(built / "eras" / era / "details.json")["lots"][f["lot"]]
    want = {"lot": f["lot"]}
    address = "; ".join(rec["addresses"] or ([f["address"]] if f.get("address") else []))
    if address:
        want["address"] = address
    if rec["classes"]:
        want["class"] = "; ".join(rec["classes"])
    if rec["land_area"]:
        want["land_area"] = "; ".join(f"{_whole(float(v))} square feet" for v in rec["land_area"])
    if rec["drawn_m2"]:
        m2 = rec["drawn_m2"]
        want["drawn"] = f"about {_whole(m2 * SQ_FT_PER_M2)} square feet ({_whole(m2)} square meters)"
    if rec["sales"]:
        want["sale"] = "; ".join(f"{s['date'] or 'no date given'}, "
                                 + (f"book and page {s['book_page']}" if s["book_page"] else "no book and page given")
                                 for s in rec["sales"])
    if f["shade"] == "condo":
        n = len(_files(built, era)["sources"][f["source"]].get("units") or [])
        want["units"] = "1 unit" if n == 1 else f"{n} units"
    return want


def test_the_lot_section_shows_the_lots_own_details_in_today_2014_and_an_atlas_era(app, built):
    page = app
    lot, pt = _clickable_lot(built)
    _click_at_city_zoom(page, pt)
    eras = {e["era"]: e for e in _eras(built)}
    atlas = [e for e in eras if eras[e]["kind"] == "atlas" and (_under(built, e, pt) or {}).get("shade") == "owner"]
    assert atlas, (SEED, lot)
    city = [e for e in eras if eras[e]["kind"] == "city" and (built / "eras" / e / "details.json").is_file()]
    assert {"today", "2014"} <= set(city), city

    got = _section(page, "today")
    f = next(x["properties"] for x in _load(built / "eras" / "today" / "lots.geojson")["features"]
             if x["properties"]["lot"] == lot)
    assert got["lot"] == lot and got["facts"] == _city_want(built, "today", f), (SEED, lot, got)
    assert got["title"] == "This lot today"
    assert got["source"] == 1

    for era in ["2014", RNG.choice(atlas)]:
        show_era(page, era)
        got = _section(page, era)
        f = _under(built, era, pt)
        assert got["title"] == f"This lot in {eras[era]['label']}", (SEED, era)
        if f is None:
            assert "Nothing is drawn on this ground in this era." in got["text"], (SEED, era)
        elif eras[era]["kind"] == "city":
            assert got["facts"] == _city_want(built, era, f), (SEED, era, got)
        else:
            s = _files(built, era)["sources"][f["source"]]
            want = {"lot": f["lot"], "atlas": eras[era]["title"], "sheet": s["sheet"]}
            if s.get("plate"):
                want["plate"] = s["plate"]
            assert got["facts"] == want, (SEED, era, got)
    assert page.errors == []


def test_the_lot_sections_source_opens_the_city_row_and_parcels_in_the_panel(app, built):
    page = app
    lot, pt = _clickable_lot(built)
    _click_at_city_zoom(page, pt)
    got = _section(page, "today")
    page.locator("#owner-card .card-lot-source").click()
    page.wait_for_function("(lot) => { const p = document.getElementById('source-panel');"
                           " return !p.hidden && p.dataset.details === lot; }", arg=got["lot"])
    d = _load(built / "eras" / "today" / "details.json")
    text = page.text_content("#source-panel")
    for k in ("title", "store_path", "url"):
        assert d["source"][k] in text
    assert d["parcels"]["title"] in text
    rec = d["lots"][got["lot"]]
    for s in rec["sales"]:
        if s["book_page"]:
            assert s["book_page"] in text
    card = page.text_content("#owner-card")
    for words in ("price", "Price", "mailing", "Mailing", "assessed value"):
        assert words not in text and words not in card, (SEED, words)
    assert page.errors == []
