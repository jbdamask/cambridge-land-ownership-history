"""The owner card and the source panel on the fixture (bead cambridge-land-ownership-history-eia; spec rules 3,
4, 5 and 8, acceptance 3, 8, 14, 15, 16, 17 and 20).

- One click on a lot at city zoom gives lot zoom centered on that spot with the card open (acceptance 15).
- The card lists every era of build/eras.json, each row giving what that era's built files hold for the
  ground under the click (an owner as spelled, a condominium's unit owners, a fog note, or "not yet
  transcribed"); every row's source opens in the panel beside the map with its saved copy and original URL,
  and no new page or popup opens (acceptance 8, 17).
- A row click moves the map to its era; stepping marks the row of the era on show and the open panel
  follows it (acceptance 16).
- A condominium's today row lists every unit owner in its unit list (acceptance 3).
- A one-match address search opens the card itself (acceptance 14), and a past-era row lists the lots
  overlap.json lists for today's lot, never a sliver neighbor (acceptance 20).

The lots, eras and owners are drawn from the fixture build, never named here.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import shapely
from shapely.geometry import Point, shape

from landmap.build import geo

from .conftest import FIX, settle

SEED = random.randrange(1 << 30)
RNG = random.Random(SEED)
DATA = FIX / "data"
CITY_PANEL_FACTS = {"Dataset", "Fiscal year", "Owners as of", "Map-lot", "Unit", "Owner", "Co-owner"}


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _eras(built: Path) -> list[dict]:
    return _load(built / "eras.json")["eras"]


def _features(built: Path, era: str) -> list[dict]:
    return _load(built / "eras" / era / "lots.geojson")["features"]


def _files(built: Path, era: str) -> dict:
    base = built / "eras" / era
    return {n: _load(base / f"{n}.json") for n in ("sources", "notes", "owners")}


def _under(built: Path, era: str, pt) -> dict | None:
    """The lot, else the ground, under the point in an era: what card.js shows for a click."""
    ground = None
    for f in _features(built, era):
        g = f["geometry"]
        if not g or g["type"] not in ("Polygon", "MultiPolygon") or not shape(g).contains(Point(pt)):
            continue
        if f["properties"]["kind"] == "lot":
            return f["properties"]
        ground = ground or f["properties"]
    return ground


def _clickable_lot(built: Path) -> tuple[str, list[float]]:
    """A today's lot with an owner, and a point well inside it where an atlas era shows an owner too."""
    overlap = _load(built / "overlap.json")
    atlas = [e["era"] for e in _eras(built) if e["kind"] == "atlas"]
    candidates = []
    for f in _features(built, "today"):
        p = f["properties"]
        if p["kind"] == "lot" and p["shade"] == "owner" and set(atlas) & set(overlap.get(p["lot"], {})):
            g = shape(f["geometry"])
            inner = g.buffer(-0.25 * (g.area ** 0.5) / 2)  # well inside, clear of the lot line
            pt = (inner if not inner.is_empty else g).representative_point()
            pt = [pt.x, pt.y]
            if any((_under(built, era, pt) or {}).get("shade") == "owner" for era in atlas):
                candidates.append((p["lot"], pt))
    assert candidates, "the fixture has a today's lot with an owner over an atlas lot with an owner"
    return RNG.choice(sorted(candidates))


def _ready(page) -> None:
    page.evaluate("window.lotByLot.card.ready()")
    page.wait_for_function("document.getElementById('owner-card').dataset.ready === 'true'")
    settle(page)


def _click_at_city_zoom(page, pt) -> None:
    """Puts the point off the map's center at city zoom, then clicks it."""
    lot_zoom = page.evaluate("window.lotByLot.map.LOT_ZOOM")
    page.evaluate("([c, z]) => window.lotByLot.map.moveTo({center: c, zoom: z})", [pt, lot_zoom - 2])
    settle(page)
    center = page.evaluate("""() => { const m = window.lotByLot.map.map(); const c = m.getCanvas();
      const p = m.unproject([c.clientWidth / 2 + 110, c.clientHeight / 2 + 50]); return [p.lng, p.lat]; }""")
    page.evaluate("([c, z]) => window.lotByLot.map.moveTo({center: c, zoom: z})", [center, lot_zoom - 2])
    settle(page)
    assert page.evaluate("document.body.dataset.zoom") == "city"
    xy = page.evaluate("(p) => { const q = window.lotByLot.map.map().project(p); return [q.x, q.y]; }", pt)
    page.mouse.click(xy[0], xy[1])
    _ready(page)


def _rows(page) -> list[dict]:
    return page.evaluate("""() => [...document.querySelectorAll('#owner-card .card-row')].map(r => ({
      era: r.dataset.era, current: r.getAttribute('aria-current') === 'true',
      entries: [...r.querySelectorAll('.card-entry')].map(e => ({
        cls: e.className, lot: e.dataset.lot || null, text: e.textContent,
        names: [...e.querySelectorAll('.card-owner-name')].map(n => n.textContent),
        units: [...e.querySelectorAll('.card-unit')].map(u => [u.dataset.unit,
          u.querySelector('.card-unit-name').textContent]),
        crops: [...e.querySelectorAll('img.card-crop')].map(i => ({src: i.getAttribute('src'),
          loaded: i.complete && i.naturalWidth > 0})),
        sources: e.querySelectorAll('.card-source').length}))}))""")


def _watch_new_pages(page) -> list:
    opened = []
    page.on("popup", lambda p: opened.append(("popup", p.url)))
    page.context.on("page", lambda p: opened.append(("page", p.url)))
    return opened


def test_one_click_at_city_zoom_gives_lot_zoom_centered_there_with_the_card_open(app, built):
    """Acceptance 15 (rule 3)."""
    page = app
    lot, pt = _clickable_lot(built)
    _click_at_city_zoom(page, pt)
    view = page.evaluate("window.lotByLot.map.view()")
    assert page.evaluate("document.body.dataset.zoom") == "lot", (SEED, lot)
    assert view["zoom"] >= page.evaluate("window.lotByLot.map.LOT_ZOOM")
    assert abs(view["center"][0] - pt[0]) < 1e-5 and abs(view["center"][1] - pt[1]) < 1e-5, (SEED, view, pt)
    assert page.is_visible("#owner-card")
    place = page.evaluate("window.lotByLot.card.current()")
    assert place["lot"] == lot and place["via"] == "click" and place["era"] == "today", (SEED, place)
    address = next(f["properties"]["address"] for f in _features(built, "today") if f["properties"]["lot"] == lot)
    assert page.text_content("#owner-card .card-title") == address
    assert page.is_enabled("#back"), "the click-to-zoom is a jump"
    assert page.errors == []


def test_the_card_lists_every_era_and_each_source_opens_in_the_panel_with_its_original_url(app, built, server):
    """Acceptance 8 and 17 (rule 5): every era's row, as its built files give the ground under the click."""
    page = app
    opened = _watch_new_pages(page)
    lot, pt = _clickable_lot(built)
    _click_at_city_zoom(page, pt)
    rows = _rows(page)
    eras = _eras(built)
    assert [r["era"] for r in rows] == [e["era"] for e in eras], (SEED, lot)
    for e, row in zip(eras, rows):
        era = e["era"]
        f = _under(built, era, pt) if era != "today" else next(
            x["properties"] for x in _features(built, era) if x["properties"]["lot"] == lot)
        files = _files(built, era)
        if f is None:
            assert row["entries"] == [], (SEED, era)
            continue
        assert len(row["entries"]) >= 1, (SEED, era)
        entry = row["entries"][0]
        assert f"card-entry--{f['shade']}" in entry["cls"], (SEED, era, f, entry)
        if f["shade"] == "owner":
            want = [files["owners"][o]["name"] for o in f["owners"]]
            assert [n for x in row["entries"] for n in x["names"]] == want, (SEED, era)
            s = files["sources"][f["source"]]
            if s["kind"] == "atlas":
                assert [c["src"] for c in entry["crops"]] == ["/" + s["crop"]], (SEED, era)
                assert all(c["loaded"] for c in entry["crops"]), (SEED, era, entry["crops"])
        elif f["shade"] == "fog":
            note = files["notes"][f["note"]]
            assert note["text"] in entry["text"]
            for s in note["searched"]:
                assert s["result"] in entry["text"], (SEED, era)
        elif f["shade"] == "not_yet_transcribed":
            if f.get("registry"):
                assert e["title"] in entry["text"]
                if f["registry"]["book_page"]:
                    assert f["registry"]["book_page"] in entry["text"]
            else:
                for sheet in f["sheets"]:
                    assert sheet in entry["text"], (SEED, era)
        elif f["shade"] == "condo":
            units = files["sources"][f["source"]].get("units") or []
            assert entry["units"] == [[u["unit"], u["name"] or "No owner named"] for u in units]

    # every Source button opens the panel beside the map, with the saved copy and the original URL
    buttons = page.locator("#owner-card .card-source")
    count = buttons.count()
    assert count >= 3, (SEED, lot)
    seen_kinds = set()
    for i in range(count):
        button = buttons.nth(i)
        era = button.evaluate("b => b.closest('.card-row').dataset.era")
        button.click()
        page.wait_for_function("(era) => !document.getElementById('source-panel').hidden "
                               "&& document.getElementById('source-panel').dataset.era === era", arg=era)
        page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=era)
        panel = page.evaluate("""() => { const p = document.getElementById('source-panel');
          return {source: p.dataset.source, note: p.dataset.note, text: p.textContent,
            original: [...p.querySelectorAll('.source-original a')].map(a => a.getAttribute('href')),
            saved: [...p.querySelectorAll('.source-saved a')].map(a => a.getAttribute('href')),
            facts: [...p.querySelectorAll('.source-facts dt')].map(d => d.textContent),
            images: [...p.querySelectorAll('img, image')].map(i => i.tagName === 'img'
              ? (i.complete && i.naturalWidth > 0) : true)}; }""")
        files = _files(built, era)
        if panel["source"]:
            s = files["sources"][panel["source"]]
            seen_kinds.add(s["kind"])
            assert s["url"] in panel["original"], (SEED, era, panel)
            if s["kind"] == "city":
                # nothing about today's owners beyond name (and unit), dataset and date
                assert set(panel["facts"]) <= CITY_PANEL_FACTS, (SEED, era, panel["facts"])
        else:
            note = files["notes"][panel["note"]]
            seen_kinds.add("fog")
            for s in note["searched"]:
                if s["url"]:
                    assert s["url"] in panel["original"], (SEED, era)
        assert panel["saved"], (SEED, era, panel)
        for href in panel["saved"]:
            assert href.startswith("/store/")
            assert page.request.get(server.rstrip("/") + href).status == 200, href
        assert all(panel["images"]), (SEED, era, "every image in the panel loads")
    assert {"atlas", "city"} <= seen_kinds, (SEED, seen_kinds)
    assert opened == [] and len(page.context.pages) == 1, opened
    assert page.errors == []


def test_an_owner_read_from_owner_text_shows_the_city_row_that_spells_the_name(app, built):
    """docs/DATA.md "Owners read from owner text": the panel shows the owner-text copy and, beside it, the row
    that spells the name, each with its saved copy and original URL."""
    page = app
    hits = []
    for era in (e["era"] for e in _eras(built) if e["kind"] == "city"):
        srcs = _files(built, era)["sources"]
        for f in _features(built, era):
            p = f["properties"]
            if p["kind"] == "lot" and p["shade"] == "owner" and (srcs.get(p["source"]) or {}).get("name_from"):
                g = shape(f["geometry"])
                inner = g.buffer(-0.25 * (g.area ** 0.5) / 2)
                pt = (inner if not inner.is_empty else g).representative_point()
                if (_under(built, era, [pt.x, pt.y]) or {}).get("lot") == p["lot"]:
                    hits.append((era, p, srcs[p["source"]], [pt.x, pt.y]))
    assert hits, "the fixture has a city-era lot whose owner is read from owner text"
    era, p, s, pt = RNG.choice(sorted(hits, key=lambda h: (h[0], h[1]["lot"])))
    # the today fixture has no lot under these lots, and a click there opened no card: open it as a click does
    page.evaluate("([pt, era, lot]) => window.lotByLot.card.open({point: pt, era, lot, address: null, via: 'click'})",
                  [pt, era, p["lot"]])
    _ready(page)
    page.locator(f"#owner-card .card-row[data-era='{era}'] .card-source").first.click()
    page.wait_for_function("(era) => !document.getElementById('source-panel').hidden "
                           "&& document.getElementById('source-panel').dataset.era === era", arg=era)
    panel = page.evaluate("""() => { const p = document.getElementById('source-panel');
      return {source: p.dataset.source, text: p.textContent,
        original: [...p.querySelectorAll('.source-original a')].map(a => a.getAttribute('href')),
        saved: [...p.querySelectorAll('.source-saved a')].map(a => a.getAttribute('href')),
        facts: [...p.querySelectorAll('.source-facts dt')].map(d => d.textContent),
        nameFrom: !!p.querySelector('.source-name-from')}; }""")
    assert panel["source"] == p["source"] and panel["nameFrom"], (SEED, era, p["lot"])
    nf = s["name_from"]
    assert s["url"] in panel["original"] and nf["url"] in panel["original"], (SEED, panel["original"])
    assert len(panel["saved"]) == 2 and nf["title"] in panel["text"] and nf["name"] in panel["text"]
    assert set(panel["facts"]) <= CITY_PANEL_FACTS, (SEED, panel["facts"])
    if nf["co_owner"]:
        assert nf["co_owner"] in panel["text"], (SEED, era, p["lot"])
    assert page.errors == []


def test_a_co_owner_read_from_owner_text_shows_beside_the_unit_owner(app, built):
    """docs/DATA.md "Owners read from owner text" (lead's rule, bead phku): a unit whose name row's co-owner the
    owner text goes on with shows that co-owner on the card and in the source panel's unit list, as 2020 and
    today show a co-owner; a unit whose name row's co-owner is a C/O line shows none."""
    page = app
    hits = []
    for era in (e["era"] for e in _eras(built) if e["kind"] == "city"):
        srcs = _files(built, era)["sources"]
        for f in _features(built, era):
            p = f["properties"]
            units = (srcs.get(p["source"]) or {}).get("units") or []
            if p["kind"] == "lot" and p["shade"] == "condo" and any(
                    u["co_owner"] and (srcs.get(u["source"]) or {}).get("name_from") for u in units):
                g = shape(f["geometry"])
                inner = g.buffer(-0.25 * (g.area ** 0.5) / 2)
                pt = (inner if not inner.is_empty else g).representative_point()
                hits.append((era, p, units, [pt.x, pt.y]))
    assert hits, "the fixture has a condominium unit whose co-owner is read from owner text"
    era, p, units, pt = RNG.choice(sorted(hits, key=lambda h: (h[0], h[1]["lot"])))
    page.evaluate("([pt, era, lot]) => window.lotByLot.card.open({point: pt, era, lot, address: null, via: 'click'})",
                  [pt, era, p["lot"]])
    _ready(page)
    card = page.evaluate("""(era) => [...document.querySelectorAll(`#owner-card .card-row[data-era='${era}'] .card-unit`)]
      .map(u => [u.dataset.unit, (u.querySelector('.card-unit-co') || {}).textContent || null])""", era)
    want = [[u["unit"], f"; {u['co_owner']}" if u["co_owner"] else None] for u in units]
    assert card == want, (SEED, era, p["lot"])
    page.locator(f"#owner-card .card-row[data-era='{era}'] .card-source").first.click()
    page.wait_for_function("(era) => !document.getElementById('source-panel').hidden "
                           "&& document.getElementById('source-panel').dataset.era === era", arg=era)
    listed = page.evaluate("""() => [...document.querySelectorAll('#source-panel .source-unit')]
      .map(u => [u.dataset.unit, (u.querySelector('.source-unit-co') || {}).textContent || null])""")
    assert listed == [[u["unit"], f", {u['co_owner']}" if u["co_owner"] else None] for u in units], (SEED, p["lot"])
    assert page.errors == []


def test_a_row_click_moves_the_era_and_stepping_marks_the_row_and_the_panel_follows(app, built):
    """Acceptance 16 (rule 4)."""
    page = app
    lot, pt = _clickable_lot(built)
    _click_at_city_zoom(page, pt)
    eras = [e["era"] for e in _eras(built)]
    assert [r["era"] for r in _rows(page) if r["current"]] == ["today"]

    # open the panel on today's row, then click another era's row
    page.locator("#owner-card .card-row[data-era='today'] .card-source").first.click()
    page.wait_for_function("document.getElementById('source-panel').dataset.era === 'today'")
    target = eras[1]
    depth = page.evaluate("history.state.depth")
    page.click(f"#owner-card .card-row[data-era='{target}'] .card-era")
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=target)
    assert page.evaluate("history.state.depth") == depth + 1, "a row click is a jump"
    assert [r["era"] for r in _rows(page) if r["current"]] == [target]
    page.wait_for_function("(era) => document.getElementById('source-panel').dataset.era === era", arg=target)

    # stepping forward and back moves the marked row and the panel with the era
    for step, key in ((1, "#era-next"), (-1, "#era-previous"), (1, "#era-next")):
        i = eras.index(page.evaluate("window.lotByLot.state.get().era")) + step
        page.click(key)
        page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=eras[i])
        assert [r["era"] for r in _rows(page) if r["current"]] == [eras[i]]
        page.wait_for_function("(era) => document.getElementById('source-panel').dataset.era === era", arg=eras[i])
        assert page.is_visible("#source-panel")

    # Back undoes the row click: the era before it, the card still open
    page.click("#back")
    page.wait_for_function("document.body.dataset.eraShown === 'today'")
    assert page.is_visible("#owner-card")
    assert [r["era"] for r in _rows(page) if r["current"]] == ["today"]
    assert page.errors == []


def _single_address(page, addresses: list[dict]) -> dict | None:
    for a in addresses:
        if page.evaluate("(t) => window.lotByLot.search.find(t).then(r => r.count)", a["address"]) == 1:
            return a
    return None


def _search(page, text: str) -> None:
    page.fill("#search", text)
    page.press("#search", "Enter")
    page.wait_for_function("document.getElementById('owner-card').dataset.ready === 'true' "
                           "&& !document.getElementById('owner-card').hidden")
    _ready(page)


def test_a_condominium_s_today_row_lists_every_unit_owner(app, built):
    """Acceptance 3: each unit owner with the unit as the city designates it."""
    page = app
    sources = _files(built, "today")["sources"]
    condos = sorted({f["properties"]["lot"] for f in _features(built, "today")
                     if f["properties"]["shade"] == "condo" and (sources[f["properties"]["source"]].get("units"))})
    assert condos, "the fixture has a condominium with unit rows"
    index = _load(built / "search.json")
    a = _single_address(page, [x for x in index["addresses"] if x["lot"] in condos])
    assert a, "a condominium's address is the only match for itself"
    _search(page, a["address"])
    today = next(r for r in _rows(page) if r["era"] == "today")
    units = sources[f"today:{a['lot']}"]["units"]
    assert len(units) > 1
    assert today["entries"][0]["units"] == [[u["unit"], u["name"] or "No owner named"] for u in units], (SEED, a)
    # the unit list's source names the dataset; it says nothing else about the owners
    page.locator("#owner-card .card-row[data-era='today'] .card-source").first.click()
    page.wait_for_function("document.getElementById('source-panel').dataset.era === 'today'")
    listed = page.evaluate("[...document.querySelectorAll('#source-panel .source-unit')].map(u => u.dataset.unit)")
    assert listed == [u["unit"] for u in units]
    assert page.errors == []


def _slivers(built: Path, era: str) -> dict[str, set[str]]:
    """Today's lot -> the lots of an atlas era over the rule 8 share whose overlap the placement error removes."""
    frac = geo.config()["rule8_min_share"]

    def lots(e):
        out = {}
        for f in _features(built, e):
            if f["properties"]["kind"] == "lot":
                out.setdefault(f["properties"]["lot"], []).append(geo.to_map([shape(f["geometry"])])[0])
        return {k: shapely.union_all(v) for k, v in out.items()}

    sheet_of = {f["properties"]["lot"]: f["properties"]["sheet"]
                for f in _load(DATA / "transcription" / era / "lots.geojson")["features"]
                if f["properties"]["kind"] == "lot"}
    err = {s: _load(DATA / "sheets" / era / f"{s}.json")["residual_m"] for s in set(sheet_of.values())}
    found: dict[str, set[str]] = {}
    for t, tg in lots("today").items():
        for lot, pg in lots(era).items():
            inter = tg.intersection(pg)
            if inter.area >= frac * tg.area and inter.buffer(-err[sheet_of[lot]]).is_empty:
                found.setdefault(t, set()).add(lot)
    return found


def test_a_one_match_address_search_opens_the_card_and_past_rows_list_every_overlapping_lot(app, built):
    """Acceptance 14 (rule 2) and 20 (rule 8): the overlapping lot is listed, the sliver neighbor is not."""
    page = app
    overlap = _load(built / "overlap.json")
    index = _load(built / "search.json")
    cases = []
    for e in _eras(built):
        if e["kind"] != "atlas":
            continue
        for t, lots in _slivers(built, e["era"]).items():
            if overlap.get(t, {}).get(e["era"]):
                cases.append((e["era"], t, lots))
    assert cases, "the fixture has a today's lot with a sliver neighbor and a lot that overlaps it"
    chosen = None
    for era, t, sliver in cases:
        a = _single_address(page, [x for x in index["addresses"] if x["lot"] == t])
        if a:
            chosen = (era, t, sliver, a)
            break
    assert chosen, "such a lot has an address that is the only match for itself"
    era, t, sliver, a = chosen
    _search(page, a["address"])
    assert page.is_hidden("#search-results")
    assert page.text_content("#owner-card .card-title") == a["address"]
    assert page.evaluate("window.lotByLot.card.current().via") == "search"
    rows = {r["era"]: r for r in _rows(page)}
    for past, listed in overlap[t].items():
        got = list(dict.fromkeys(x["lot"] for x in rows[past]["entries"]))  # a lot with several owners has an entry each
        assert got == [r["lot"] for r in listed], (SEED, past, got, listed)
    got = {x["lot"] for x in rows[era]["entries"]}
    assert not (got & sliver), (SEED, era, got, sliver)
    # each listed lot shows its own owners, or the shade it is under
    files = _files(built, era)
    props = {f["properties"]["lot"]: f["properties"] for f in _features(built, era) if f["properties"]["kind"] == "lot"}
    for lot in got:
        p = props[lot]
        mine = [x for x in rows[era]["entries"] if x["lot"] == lot]
        assert all(f"card-entry--{p['shade']}" in x["cls"] for x in mine)
        if p["shade"] == "owner":
            assert [n for x in mine for n in x["names"]] == [files["owners"][o]["name"] for o in p["owners"]]
    assert page.errors == []
