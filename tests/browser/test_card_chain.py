"""The owner card's deed era rows, its 2014 and 2020 rows and the chain of title below the eras, on the fixture
(bead cambridge-land-ownership-history-8k4; spec "What the user sees", Owner card; acceptance 8, 23, 24, 26, 27).

- A deed era row shows the grantee as the deed spells it, the deed's book and page and the name crop; its source
  opens the deed's page images in the panel with the original URL and names the source of the lot line and the
  deeds that make it the same premises (acceptance 23, 27).
- Below the eras, the chain of title lists every deed newest first: recording date, book and page, grantor and
  grantee, each opening its page images in the panel, and nothing beyond those (acceptance 24, 28).
- A deed era row "not yet transcribed" names the registry and today's lot's last deed book and page (acceptance 23).
- The 2014 and 2020 rows name the city dataset, its fiscal year and the date (acceptance 26).
- Deeds a search found that are not yet checked show under the chain, never in it (docs/DATA.md "chains.json").

The lots, deeds and owners are drawn from the fixture build, never named here.
"""
from __future__ import annotations

import json
import random

from shapely.geometry import shape
from shapely.ops import unary_union

from .conftest import settle
from .test_card import _eras, _features, _files, _load, _ready, _rows, _under, _watch_new_pages

SEED = random.randrange(1 << 30)
RNG = random.Random(SEED)
DEED_FACTS = {"Registry", "Book and page", "Certificate", "Recorded", "Grantor", "Grantee", "Lot line"}
CHAIN_FACTS = {"Today's lot", "Book and page", "Certificate", "Recorded", "Grantor", "Grantee", "Found by"}
SEARCH_WORDS = {"name_search": "name search", "grantor_index": "grantor index", "certificate": "certificate"}


def _place(d: dict) -> str:
    return f"Book {d['book']}, page {d['page']}" if d["book"] or d["page"] else f"Certificate {d['certificate']}"


def _today_shape(built, lot: str):
    return unary_union([shape(f["geometry"]) for f in _features(built, "today")
                        if f["properties"]["lot"] == lot and f["geometry"]])


def _inside(g):
    inner = g.buffer(-0.25 * (g.area ** 0.5) / 2)
    pt = (inner if not inner.is_empty else g).representative_point()
    return [pt.x, pt.y]


def _point_on(built, lot: str, era: str | None = None, want=None) -> list[float] | None:
    """A point well inside today's lot (and inside the `era` feature `want` accepts), whose today's lot is `lot`."""
    g = _today_shape(built, lot)
    if era:
        for f in _features(built, era):
            if f["geometry"] and want(f["properties"]):
                inter = g.intersection(shape(f["geometry"]))
                if not inter.is_empty and inter.area > 0.2 * g.area:
                    g = inter
                    break
        else:
            return None
    pt = _inside(g)
    if (_under(built, "today", pt) or {}).get("lot") != lot:
        return None
    if era and not want(_under(built, era, pt) or {}):
        return None
    return pt


def _open_at(page, pt) -> None:
    """Clicks the point at lot zoom, which opens the owner card on it."""
    lot_zoom = page.evaluate("window.lotByLot.map.LOT_ZOOM")
    page.evaluate("([c, z]) => window.lotByLot.map.moveTo({center: c, zoom: z})", [pt, lot_zoom + 1])
    settle(page)
    xy = page.evaluate("""(p) => { const m = window.lotByLot.map.map(); const q = m.project(p);
      const r = m.getCanvas().getBoundingClientRect(); return [r.left + q.x, r.top + q.y]; }""", pt)
    page.mouse.click(xy[0], xy[1])
    _ready(page)


def _panel(page) -> dict:
    return page.evaluate("""() => { const p = document.getElementById('source-panel');
      return {hidden: p.hidden, era: p.dataset.era, source: p.dataset.source, deed: p.dataset.deed || '',
        text: p.textContent,
        original: [...p.querySelectorAll('.source-original a')].map(a => a.getAttribute('href')),
        saved: [...p.querySelectorAll('.source-saved a')].map(a => a.getAttribute('href')),
        facts: Object.fromEntries([...p.querySelectorAll('.source-facts dt')].map(d =>
          [d.textContent, d.nextElementSibling.textContent])),
        pages: [...p.querySelectorAll('.source-page img')].map(i => ({src: i.getAttribute('src'),
          loaded: i.complete && i.naturalWidth > 0})),
        crops: [...p.querySelectorAll('.source-crop img')].map(i => i.complete && i.naturalWidth > 0),
        pending: !!p.querySelector('.source-pending')}; }""")


def _wait_images(page) -> None:
    page.wait_for_function("[...document.querySelectorAll('#source-panel img')].every(i => i.complete)")


def _chain_list(page, lot: str) -> dict:
    return page.evaluate("""(lot) => { const c = document.querySelector(`#owner-card .card-chain[data-lot="${lot}"]`);
      if (!c) return null;
      const deeds = (sel) => [...c.querySelectorAll(sel)].map(li => ({deed: li.dataset.deed, text: li.textContent,
        grantor: li.querySelector('.card-chain-grantor').textContent,
        grantee: li.querySelector('.card-chain-grantee').textContent}));
      return {title: c.querySelector('.card-chain-title').textContent,
        deeds: deeds(':scope > .card-chain-deeds > .card-chain-deed'),
        pending: deeds('.card-chain-pending .card-chain-deed'),
        pendingTitle: (c.querySelector('.card-chain-pending-title') || {}).textContent || null,
        end: c.querySelector('.card-chain-end').textContent}; }""", lot)


def _deed_era_owner_lots(built) -> list[tuple[dict, dict, list[float]]]:
    """(era, lot properties, point) for each deed era lot with an owner, with a point inside it and today's lot."""
    out = []
    for e in _eras(built):
        if e["kind"] != "deed":
            continue
        for f in _features(built, e["era"]):
            p = f["properties"]
            if p["kind"] != "lot" or p["shade"] != "owner":
                continue
            pt = _point_on(built, p["chain"], e["era"], lambda q, lot=p["lot"]: q.get("lot") == lot
                           and q.get("kind") == "lot")
            if pt:
                out.append((e, p, pt))
    return out


def test_a_deed_era_row_shows_the_grantee_with_book_page_and_crop_and_its_source_names_the_lot_line(app, built, server):
    """Acceptance 23 and 27: the grantee as spelled, the book and page and the name crop; the panel shows the
    deed's pages, the original URL and the source of the lot line with the deeds that make it the same premises."""
    page = app
    opened = _watch_new_pages(page)
    cases = _deed_era_owner_lots(built)
    assert cases, "the fixture has a deed era lot with an owner"
    era, p, pt = RNG.choice(cases)
    _open_at(page, pt)
    row = next(r for r in _rows(page) if r["era"] == era["era"])
    files = _files(built, era["era"])
    s = files["sources"][p["source"]]
    assert s["kind"] == "deed"
    entry = row["entries"][0]
    assert "card-entry--owner" in entry["cls"], (SEED, era["era"], entry)
    assert [n for x in row["entries"] for n in x["names"]] == [files["owners"][o]["name"] for o in p["owners"]]
    assert files["owners"][p["owner"]]["name"] == s["grantees"][0], "the first grantee, as the deed spells it"
    assert _place(s) in entry["text"] and s["recorded"] in entry["text"], (SEED, entry["text"])
    assert [c["src"] for c in entry["crops"]] == ["/" + c for c in s["crops"]["grantees"]], (SEED, entry["crops"])
    page.wait_for_function("[...document.querySelectorAll('#owner-card img.card-crop')].every(i => i.complete)")
    assert all(c["loaded"] for c in _rows(page)[[r["era"] for r in _rows(page)].index(era["era"])]
               ["entries"][0]["crops"]), "the name crop loads"

    page.locator(f"#owner-card .card-row[data-era='{era['era']}'] .card-source").first.click()
    page.wait_for_function("(id) => document.getElementById('source-panel').dataset.source === id", arg=s["id"])
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=era["era"])
    _wait_images(page)
    panel = _panel(page)
    assert set(panel["facts"]) <= DEED_FACTS, (SEED, panel["facts"])
    assert panel["facts"]["Grantee"] == "; ".join(s["grantees"])
    assert panel["facts"]["Recorded"] == s["recorded"]
    if s["book"] or s["page"]:
        assert panel["facts"]["Book and page"] == _place(s)
    line = panel["facts"]["Lot line"]
    assert p["line"]["lot"] in line, (SEED, line)
    chains = _load(built / "chains.json")
    by_id = {d["deed"]: d for c in chains.values() for d in c["deeds"] + c["pending"]}
    for d in p["line"]["deeds"]:
        assert _place(by_id[d]) in line, (SEED, d, line)
    assert s["url"] in panel["original"]
    assert len(panel["pages"]) == len(s["images"]) and all(x["loaded"] for x in panel["pages"]), panel["pages"]
    assert panel["crops"] and all(panel["crops"]), "every deed crop in the panel loads"
    for href in panel["saved"]:
        assert page.request.get(server.rstrip("/") + href).status == 200, href
    assert panel["saved"], "the deed's saved copy is linked"
    assert opened == [] and page.errors == []


def _chain_cases(built) -> list[tuple[str, list[float]]]:
    chains = _load(built / "chains.json")
    out = []
    for lot, c in sorted(chains.items()):
        if len(c["deeds"]) >= 2:
            pt = _point_on(built, lot)
            if pt:
                out.append((lot, pt))
    return out


def test_the_chain_of_title_lists_every_deed_newest_first_each_opening_its_pages_in_the_panel(app, built, server):
    """Acceptance 24: recording date, grantor, grantee and book and page; each deed opens its page images in the
    panel with the original URL beside them, and the panel shows nothing beyond the deed's parties and dates."""
    page = app
    opened = _watch_new_pages(page)
    cases = _chain_cases(built)
    assert cases, "the fixture has a today's lot whose chain lists two deeds or more"
    lot, pt = RNG.choice(cases)
    chain = _load(built / "chains.json")[lot]
    _open_at(page, pt)
    listed = _chain_list(page, lot)
    assert listed, (SEED, lot, "the card lists today's lot's chain")
    assert [d["deed"] for d in listed["deeds"]] == [d["deed"] for d in chain["deeds"]], (SEED, lot)
    dates = [d["recorded"] for d in chain["deeds"]]
    assert dates == sorted(dates, reverse=True), "newest first"
    for want, got in zip(chain["deeds"], listed["deeds"]):
        assert got["text"].startswith(want["recorded"]), (SEED, got)
        assert _place(want) in got["text"]
        assert got["grantor"] == "; ".join(want["grantors"]) and got["grantee"] == "; ".join(want["grantees"])
    assert listed["pending"] == []
    if chain["end"]["note"]:
        assert chain["end"]["note"] in listed["end"]

    buttons = page.locator(f"#owner-card .card-chain[data-lot='{lot}'] .card-deed-open")
    assert buttons.count() == len(chain["deeds"])
    era_before = page.evaluate("window.lotByLot.state.get().era")
    for i, d in enumerate(chain["deeds"]):
        buttons.nth(i).click()
        page.wait_for_function("(id) => !document.getElementById('source-panel').hidden "
                               "&& document.getElementById('source-panel').dataset.deed === id", arg=d["deed"])
        _wait_images(page)
        panel = _panel(page)
        assert set(panel["facts"]) <= CHAIN_FACTS, (SEED, d["deed"], panel["facts"])
        assert panel["facts"]["Recorded"] == d["recorded"]
        assert panel["facts"]["Grantor"] == "; ".join(d["grantors"])
        assert panel["facts"]["Grantee"] == "; ".join(d["grantees"])
        assert d["url"] in panel["original"], (SEED, d["deed"], panel["original"])
        assert [x["src"] for x in panel["pages"]] == ["/build/" + im for im in d["images"]], panel["pages"]
        assert all(x["loaded"] for x in panel["pages"]), (SEED, d["deed"])
        if d["source"]:
            assert panel["saved"], (SEED, d["deed"], "a deed an era shows links its saved copy")
        for href in panel["saved"]:
            assert page.request.get(server.rstrip("/") + href).status == 200, href
        assert not panel["pending"]
    assert page.evaluate("window.lotByLot.state.get().era") == era_before, "opening a chain deed keeps the era"
    assert opened == [] and len(page.context.pages) == 1, opened
    assert page.errors == []


def test_a_deed_era_not_yet_transcribed_row_names_the_registry_and_the_last_deed(app, built):
    """Acceptance 23: outside the transcribed areas, a deed era shows "not yet transcribed", naming the registry
    and today's lot's last deed book and page; stepping to it, the open panel follows with the same."""
    page = app
    deed_eras = [e for e in _eras(built) if e["kind"] == "deed"]
    era = deed_eras[0]
    cases = []
    for f in _features(built, era["era"]):
        p = f["properties"]
        r = p.get("registry")
        if p["shade"] == "not_yet_transcribed" and r and r["book_page"] and not r["deed"] and p["chain"]:
            pt = _point_on(built, p["chain"], era["era"], lambda q, c=p["chain"]: q.get("chain") == c
                           and q.get("shade") == "not_yet_transcribed")
            if pt and (_under(built, "today", pt) or {}).get("shade") == "owner":
                cases.append((p, pt))
    assert cases, "the fixture has a lot outside the transcribed area with a last deed book and page"
    p, pt = RNG.choice(sorted(cases, key=lambda c: c[0]["chain"]))
    _open_at(page, pt)
    row = next(r for r in _rows(page) if r["era"] == era["era"])
    entry = row["entries"][0]
    assert "card-entry--not_yet_transcribed" in entry["cls"], (SEED, entry)
    assert "Not yet transcribed" in entry["text"]
    assert era["title"] in entry["text"] and p["registry"]["book_page"] in entry["text"], (SEED, entry["text"])
    assert "fog" not in entry["cls"]

    # with today's source open, a row click moves to the deed era and the panel follows with the registry
    page.locator("#owner-card .card-row[data-era='today'] .card-source").first.click()
    page.wait_for_function("document.getElementById('source-panel').dataset.era === 'today'")
    page.click(f"#owner-card .card-row[data-era='{era['era']}'] .card-era")
    page.wait_for_function("(era) => document.getElementById('source-panel').dataset.era === era", arg=era["era"])
    panel = _panel(page)
    assert era["title"] in panel["text"]
    assert panel["facts"]["Last deed, as the city gives it"] == p["registry"]["book_page"]
    assert panel["facts"]["Today's lot"] == p["chain"]
    assert page.errors == []


def test_a_deed_era_row_waiting_on_a_deed_names_it(app, built):
    """Acceptance 27: ground no source draws shows "not yet transcribed", naming the deed it waits on."""
    page = app
    chains = _load(built / "chains.json")
    by_id = {d["deed"]: d for c in chains.values() for d in c["deeds"] + c["pending"]}
    cases = []
    for e in _eras(built):
        if e["kind"] != "deed":
            continue
        for f in _features(built, e["era"]):
            p = f["properties"]
            r = p.get("registry")
            if p["shade"] == "not_yet_transcribed" and r and r["deed"] in by_id:
                pt = _point_on(built, p["chain"], e["era"], lambda q, c=p["chain"]: q.get("chain") == c
                               and q.get("shade") == "not_yet_transcribed")
                if pt:
                    cases.append((e, p, pt))
    assert cases, "the fixture has deed era ground waiting on a deed of a chain"
    era, p, pt = RNG.choice(cases)
    _open_at(page, pt)
    row = next(r for r in _rows(page) if r["era"] == era["era"])
    assert f"waits on {_place(by_id[p['registry']['deed']])}" in row["entries"][0]["text"], (SEED, row)
    assert page.errors == []


def test_the_2014_and_2020_rows_name_the_city_dataset_fiscal_year_and_date(app, built):
    """Acceptance 26: like today's row, each names its dataset, its fiscal year and the date of its owners."""
    page = app
    city = [e for e in _eras(built) if e["kind"] == "city" and e["era"] != "today"]
    assert city, "the fixture builds the 2014 and 2020 eras"
    cases = []
    for f in _features(built, "today"):
        p = f["properties"]
        if p["kind"] == "lot" and p["shade"] == "owner":
            pt = _point_on(built, p["lot"])
            if pt and all((_under(built, e["era"], pt) or {}).get("shade") == "owner" for e in city):
                cases.append((p["lot"], pt))
    assert cases, "the fixture has a lot with an owner in the 2014 and 2020 eras"
    lot, pt = RNG.choice(sorted(cases))
    _open_at(page, pt)
    rows = {r["era"]: r for r in _rows(page)}
    for e in city + [next(x for x in _eras(built) if x["era"] == "today")]:
        text = rows[e["era"]]["entries"][0]["text"]
        assert e["title"] in text, (SEED, lot, e["era"], text)
        assert f"fiscal year {e['fiscal_year']}" in text, (SEED, e["era"], text)
        if e["as_of"]:
            assert e["as_of"] in text, (SEED, e["era"], text)
    for e in city:
        page.locator(f"#owner-card .card-row[data-era='{e['era']}'] .card-source").first.click()
        page.wait_for_function("(era) => document.getElementById('source-panel').dataset.era === era", arg=e["era"])
        facts = _panel(page)["facts"]
        assert facts["Dataset"] == e["title"] and facts["Fiscal year"] == str(e["fiscal_year"]), (SEED, facts)
    assert page.errors == []


def test_a_same_deed_link_shows_on_both_years_rows_and_opens_the_other_year_s_row(app, built):
    """Acceptance 33: the owner card shows each link's source, the two city rows and the book and page."""
    page = app
    label = {e["era"]: e["label"] for e in _eras(built)}
    srcs = _files(built, "today")["sources"]
    cases = []
    for f in _features(built, "today"):
        p = f["properties"]
        s = srcs.get(p["source"]) if p["kind"] == "lot" and p["shade"] == "owner" else None
        if s and s.get("links"):
            pt = _point_on(built, p["lot"])
            if pt:
                cases.append((p["lot"], pt, s["links"][0]))
    assert cases, "the fixture links a today owner to the era before by the same deed"
    lot, pt, link = RNG.choice(sorted(cases, key=lambda c: c[0]))
    _open_at(page, pt)
    want = (f"Same owner and same deed in the city's lists for {label[link['era']]} and {label['today']}: "
            f"book and page {link['book_page']}")
    rows = {r["era"]: r for r in _rows(page)}
    assert want in rows["today"]["entries"][0]["text"], (SEED, lot, rows["today"])
    assert any(want in e["text"] for e in rows[link["era"]]["entries"]), (SEED, lot, rows[link["era"]])
    page.locator(f"#owner-card .card-row[data-era='today'] .card-same-deed-open").first.click()
    page.wait_for_function("(era) => document.getElementById('source-panel').dataset.era === era", arg=link["era"])
    panel = _panel(page)
    assert panel["source"] == link["source"] and want in panel["text"], (SEED, panel)
    assert page.errors == []


def test_a_2014_link_names_the_saved_copy_its_deed_is_read_from(app, built):
    """Bead arm.43: the 2014 list has no book and page column, so a link from 2014 reads that row's deed from the
    City GIS repository's copy of the same database by map-lot; the source panel names that row and copy."""
    page = app
    srcs = _files(built, "2020")["sources"]
    today = [t for t in _features(built, "today") if t["properties"]["kind"] == "lot" and t["geometry"]]
    cases = []
    for f in _features(built, "2020"):
        p = f["properties"]
        s = srcs.get(p["source"]) if p["kind"] == "lot" and p["shade"] == "owner" and f["geometry"] else None
        link = next((k for k in (s or {}).get("links", []) if k.get("via")), None)
        if not link:
            continue
        g = shape(f["geometry"])
        for t in today:
            if shape(t["geometry"]).intersects(g):
                pt = _point_on(built, t["properties"]["lot"], "2020", lambda q, sid=p["source"]: q["source"] == sid)
                if pt:
                    cases.append((p["lot"], pt, p["source"], link))
                    break
    assert cases, "the fixture links a 2020 owner to 2014 through the GIS FY2015 copy"
    lot, pt, sid, link = RNG.choice(sorted(cases, key=lambda c: c[0]))
    _open_at(page, pt)
    page.locator("#owner-card .card-row[data-era='2020'] .card-source").first.click()
    page.wait_for_function("(era) => document.getElementById('source-panel').dataset.era === era", arg="2020")
    panel = _panel(page)
    via = link["via"]
    assert panel["source"] == sid, (SEED, lot, panel)
    assert f"row PID {via['pid']}, map-lot {via['map_lot']}, book and page {via['book_page']}" in panel["text"], \
        (SEED, lot, panel["text"])
    assert any(h.endswith(via["store_path"]) for h in panel["saved"]), (SEED, panel["saved"])
    assert page.errors == []


def test_deeds_a_search_found_and_not_yet_checked_show_under_the_chain_never_in_it(app, built):
    """docs/DATA.md "chains.json": until the chain's check passes its links, the deed a search found and every
    older one wait under `pending`. The fixture's chains are all checked, so the test serves chains.json with
    one chain as the build writes it before that check: in the card's cell files (build/card/), where the card
    reads chains, and in chains.json."""
    page = app
    chains = _load(built / "chains.json")
    cases = []
    for lot, c in sorted(chains.items()):
        i = next((k for k, d in enumerate(c["deeds"]) if d["found_by"] in SEARCH_WORDS), None)
        if i:
            pt = _point_on(built, lot)
            if pt:
                cases.append((lot, i, pt))
    assert cases, "the fixture has a chain with a link found by a search"
    lot, i, pt = RNG.choice(cases)
    chain = chains[lot]
    kept, waiting = chain["deeds"][:i], [dict(d, source=None) for d in chain["deeds"][i:]]
    served = dict(chains, **{lot: dict(chain, deeds=kept, pending=waiting, end={"reason": None, "note": None})})

    def handle(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(served))

    def handle_cell(route):
        if route.request.url.endswith("/index.json"):
            route.continue_()
            return
        cell = route.fetch().json()
        if lot in cell.get("chains", {}):
            cell["chains"][lot] = served[lot]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(cell))

    page.route("**/build/chains.json", handle)
    page.route("**/build/card/*.json", handle_cell)
    _open_at(page, pt)
    listed = _chain_list(page, lot)
    assert [d["deed"] for d in listed["deeds"]] == [d["deed"] for d in kept], (SEED, lot)
    assert [d["deed"] for d in listed["pending"]] == [d["deed"] for d in waiting], (SEED, lot)
    assert SEARCH_WORDS[waiting[0]["found_by"]] in listed["pendingTitle"] and "not yet checked" in listed["pendingTitle"]
    button = page.locator(f"#owner-card .card-chain[data-lot='{lot}'] .card-chain-pending .card-deed-open").first
    button.click()
    page.wait_for_function("(id) => document.getElementById('source-panel').dataset.deed === id",
                           arg=waiting[0]["deed"])
    _wait_images(page)
    panel = _panel(page)
    assert panel["pending"], "the panel says the deed is not yet checked"
    assert waiting[0]["url"] in panel["original"]
    assert panel["pages"] and all(x["loaded"] for x in panel["pages"])
    assert page.errors == []
