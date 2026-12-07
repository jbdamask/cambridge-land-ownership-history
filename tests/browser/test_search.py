"""The search box on the fixture (bead cambridge-land-ownership-history-8xn; spec rules 1 and 2, acceptance 7,
13 and 14).

- Every address, street and owner in the fixture build finds the right lots, each read from the era's own
  built files rather than from the search index (acceptance 7); one of each, drawn at random, is also
  searched by typing it and pressing Enter.
- A search with matches of several kinds shows the headings Addresses, Streets and Owners; each owner
  spelling heads its own group, labelled "same name, not confirmed the same person" when it appears in more
  than one era, and each owner row starts with its era and today's address (acceptance 13, rule 1).
- A search with exactly one match shows no list and jumps to it; an address opens the owner card through
  card.js open(place) (acceptance 14, rule 2). The card bead's test shows the card itself.
- A street highlights its lots and fits the map to them; an owner shows its territory in its era.
- A search with no match says so and offers the three nearest spellings in the data.
"""
from __future__ import annotations

import json
import random
import re
import unicodedata
from pathlib import Path

from .conftest import settle

SAME_NAME = "same name, not confirmed the same person"
SEED = random.randrange(1 << 30)
RNG = random.Random(SEED)

# Wraps app.card so every open(place) is recorded, whatever card.js does with it
SPY_CARD = """() => {
  const app = window.lotByLot;
  const real = app.card;
  window.cardOpened = [];
  app.card = {...real, open(place) { window.cardOpened.push(place); return real.open(place); }};
}"""

BOUNDS = """() => { const b = window.lotByLot.map.map().getBounds();
  return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]; }"""


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _eras(built: Path) -> list[dict]:
    return _load(built / "eras.json")["eras"]


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", text)


def _plain(text: str) -> str:
    return " ".join(_words(text))


def _bbox_of(features) -> list[float] | None:
    xs, ys = [], []

    def walk(c):
        if isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        else:
            for x in c:
                walk(x)

    for f in features:
        walk(f["geometry"]["coordinates"])
    return [min(xs), min(ys), max(xs), max(ys)] if xs else None


def _inside(inner, outer) -> bool:
    eps = 1e-7
    return (inner[0] >= outer[0] - eps and inner[1] >= outer[1] - eps
            and inner[2] <= outer[2] + eps and inner[3] <= outer[3] + eps)


def _levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            row.append(min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = row
    return prev[-1]


def _find(page, text: str) -> dict:
    return page.evaluate("(t) => window.lotByLot.search.find(t)", text)


def _search(page, text: str) -> None:
    page.fill("#search", text)
    page.press("#search", "Enter")


def _wait_jump(page, depth_before: int) -> None:
    page.wait_for_function("(d) => history.state && history.state.depth > d", arg=depth_before)
    settle(page)


def _depth(page) -> int:
    return page.evaluate("(history.state && history.state.depth) || 0")


def _today_addresses(built: Path) -> dict[str, str]:
    """Each address today's lots carry in the today era's own lots, with its lot."""
    out = {}
    for f in _load(built / "eras" / "today" / "lots.geojson")["features"]:
        p = f["properties"]
        if p.get("address"):
            out[p["address"]] = p["lot"]
    return out


def _owner_records(built: Path) -> list[dict]:
    out = []
    for e in _eras(built):
        p = built / "eras" / e["era"] / "owners.json"
        if p.is_file():
            out.extend(_load(p).values())
    return out


def test_every_address_street_and_owner_finds_its_lots(app, built):
    """Acceptance 7, on every address, street and owner in the fixture, read from the eras' built files."""
    page = app
    addresses = _today_addresses(built)
    assert addresses, "the fixture's today era has addresses"
    for address, lot in addresses.items():
        got = _find(page, address)
        assert {a["lot"] for a in got["addresses"]} == {lot}, (address, got["addresses"])

    # a street's lots: every today's lot with an address on it (the address with its house number taken off)
    index = _load(built / "search.json")
    by_street: dict[str, set[str]] = {}
    for a in index["addresses"]:
        words = a["address"].split()
        street = " ".join(words[1:]) if words and any(c.isdigit() for c in words[0]) else a["address"]
        by_street.setdefault(_plain(street), set()).add(a["lot"])
    assert by_street
    for key, lots in by_street.items():
        street = next(s for s in index["streets"] if _plain(s["street"]) == key)
        got = _find(page, street["street"])
        assert [s["street"] for s in got["streets"]] == [street["street"]], (street, got["streets"])
        assert set(got["streets"][0]["lots"]) == lots, street["street"]
        # a street typed in full lists no address on it
        assert got["addresses"] == [], street["street"]

    records = _owner_records(built)
    assert {r["era"] for r in records} >= {"today"} and len({r["era"] for r in records}) > 1
    for r in records:
        got = _find(page, r["name"])
        rows = [row for o in got["owners"] if o["spelling"] == r["name"] for row in o["rows"]]
        mine = [row for row in rows if row["owner"] == r["id"]]
        assert len(mine) == 1, (r["id"], rows)
        assert mine[0]["era"] == r["era"]
        assert sorted(mine[0]["lots"]) == sorted(r["lots"]), r["id"]
        assert sorted(map(tuple, mine[0]["units"])) == sorted(map(tuple, r["units"])), r["id"]
    assert page.errors == []


def test_an_address_a_street_and_an_owner_drawn_at_random_are_found_by_typing_them(app, built):
    """Acceptance 7 through the box: type, press Enter, and the map shows the right lots."""
    page = app
    page.evaluate(SPY_CARD)
    address, lot = RNG.choice(sorted(_today_addresses(built).items()))
    d = _depth(page)
    _search(page, address)
    # an owner spelled with the address in it (such as "98 HANCOCK STREET LLC") also matches, so a list shows
    if _find(page, address)["count"] > 1:
        page.wait_for_selector("#search-results:not([hidden]) .search-row--address")
        page.click(f"#search-results .search-row--address[data-lot=\"{lot}\"]")
    _wait_jump(page, d)
    opened = page.evaluate("window.cardOpened")
    assert [p["lot"] for p in opened] == [lot], (SEED, address, opened)

    index = _load(built / "search.json")
    street = RNG.choice(index["streets"])
    d = _depth(page)
    _search(page, street["street"])
    if _find(page, street["street"])["count"] == 1:
        _wait_jump(page, d)
    else:
        page.wait_for_selector("#search-results:not([hidden]) .search-row--street")
        d = _depth(page)
        page.click(f"#search-results .search-row--street[data-street=\"{street['street']}\"]")
        _wait_jump(page, d)
    shown = {f["lot"] for f in page.evaluate(
        "() => window.lotByLot.map.map().queryRenderedFeatures({layers: ['lot-highlight']}).map(f => f.properties)")}
    assert shown == set(street["lots"]), (SEED, street, shown)

    records = [r for r in _owner_records(built) if r["lots"]]
    r = RNG.choice(records)
    d = _depth(page)
    _search(page, r["name"])
    if _find(page, r["name"])["count"] > 1:
        page.wait_for_selector("#search-results:not([hidden]) .search-row--owner")
        page.click(f"#search-results .search-row--owner[data-owner=\"{r['id']}\"]")
    _wait_jump(page, d)
    assert page.evaluate("document.body.dataset.eraShown") == r["era"], (SEED, r["id"])
    lots = [f for f in _load(built / "eras" / r["era"] / "lots.geojson")["features"] if f["properties"]["lot"] in r["lots"]]
    assert _inside(_bbox_of(lots), page.evaluate(BOUNDS)), (SEED, r["id"])
    assert page.evaluate("(o) => JSON.stringify(window.lotByLot.map.map().getFilter('territory-lot')).includes(o)",
                         r["id"]), (SEED, r["id"])
    assert page.errors == []


def _several_kinds_word(index: dict) -> str:
    """A word that starts a street's word and an owner spelling's word, so it matches all three kinds."""
    owner_words = {w for o in index["owners"] for w in _words(o["spelling"])}
    for s in index["streets"]:
        for w in _words(s["street"]):
            if len(w) >= 3 and not any(c.isdigit() for c in w) and any(x.startswith(w) for x in owner_words):
                return w
    raise AssertionError("the fixture has no word shared by a street and an owner")


def test_a_search_with_several_kinds_of_match_groups_them_under_addresses_streets_and_owners(app, built):
    """Acceptance 13 (rule 1)."""
    page = app
    index = _load(built / "search.json")
    word = _several_kinds_word(index)
    _search(page, word)
    page.wait_for_selector("#search-results:not([hidden])")
    headings = page.evaluate("[...document.querySelectorAll('#search-results .search-heading')].map(h => h.firstChild.textContent)")
    assert headings == ["Addresses", "Streets", "Owners"], (word, headings)
    assert _depth(page) == 0, "a list is not a jump"
    labels = {e["era"]: e["label"] for e in _eras(built)}
    found = _find(page, word)
    spellings = page.evaluate("""() => [...document.querySelectorAll('#search-results .search-spelling')].map(s => ({
      spelling: s.dataset.spelling,
      head: s.querySelector('.search-spelling-heading .search-row-main').textContent,
      label: s.querySelector('.search-same-name') ? s.querySelector('.search-same-name').textContent : null,
      rows: [...s.querySelectorAll('.search-row--owner')].map(r => r.querySelector('.search-row-main').textContent)}))""")
    assert [s["spelling"] for s in spellings] == [o["spelling"] for o in found["owners"]]
    for s, o in zip(spellings, found["owners"]):
        assert s["head"] == o["spelling"]
        assert s["label"] == (SAME_NAME if o["same_name_not_confirmed"] else None)
        assert len(s["rows"]) == len(o["rows"])
        for text, row in zip(s["rows"], o["rows"]):
            first = row["today_addresses"][0] if row["today_addresses"] else "no address today"
            assert text.startswith(f"{labels[row['era']]}, {first}"), (text, row)
    assert page.errors == []


def test_a_spelling_in_more_than_one_era_is_labelled_and_picking_it_shows_its_first_era(page, server, built):
    """Rule 1's label, on an index that holds one spelling in two eras. The fixture has none, so the test
    adds a today row to a past spelling in the index the page reads; owners.json is not changed."""
    index = _load(built / "search.json")
    past = next(o for o in index["owners"] if o["rows"][0]["era"] != "today" and o["rows"][0]["lots"])
    today = next(a for a in index["addresses"])
    extra = {"era": "today", "owner": f"today:{past['spelling']}", "lots": [today["lot"]], "units": [],
             "today_addresses": [today["address"]]}
    changed = dict(index, owners=[dict(o, same_name_not_confirmed=True, rows=[extra] + o["rows"])
                                  if o is past else o for o in index["owners"]])

    def handle(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(changed))

    page.route("**/build/search.json", handle)
    page.goto(server)
    page.wait_for_function("document.body.dataset.ready === 'true' || document.body.dataset.error", timeout=60000)
    settle(page)
    _search(page, past["spelling"])
    page.wait_for_selector("#search-results:not([hidden]) .search-spelling")
    group = page.locator(f"#search-results .search-spelling[data-spelling=\"{past['spelling']}\"]")
    assert group.locator(".search-same-name").text_content() == SAME_NAME
    eras = _eras(built)
    labels = {e["era"]: e["label"] for e in eras}
    order = {e["era"]: i for i, e in enumerate(eras)}
    rows = group.locator(".search-row--owner .search-row-main").all_text_contents()
    # rows run in era order, whatever the index's order (the today row was put first)
    want = sorted([extra] + past["rows"], key=lambda r: order[r["era"]])
    assert len(rows) == len(want)
    for text, r in zip(rows, want):
        first = r["today_addresses"][0] if r["today_addresses"] else "no address today"
        assert text.startswith(f"{labels[r['era']]}, {first}"), (text, r)
    first_era = want[0]["era"]
    d = _depth(page)
    group.locator(".search-spelling-heading").click()
    _wait_jump(page, d)
    assert page.evaluate("document.body.dataset.eraShown") == first_era
    assert page.errors == []


def test_a_one_match_address_search_shows_no_list_jumps_to_the_lot_and_opens_its_card(app, built):
    """Acceptance 14 (rule 2), then Back returns to the view before the jump (rule 6)."""
    page = app
    page.evaluate(SPY_CARD)
    index = _load(built / "search.json")
    single = [a for a in index["addresses"] if _find(page, a["address"])["count"] == 1]
    assert single, "the fixture has an address that is the only match for itself"
    a = RNG.choice(single)
    before = page.evaluate("window.lotByLot.map.view()")
    _search(page, a["address"])
    _wait_jump(page, 0)
    assert page.is_hidden("#search-results"), (SEED, a)
    opened = page.evaluate("window.cardOpened")
    assert len(opened) == 1, (SEED, opened)
    assert opened[0]["lot"] == a["lot"] and opened[0]["address"] == a["address"] and opened[0]["via"] == "search"
    assert opened[0]["point"] == a["center"]
    assert page.evaluate("document.body.dataset.zoom") == "lot"
    lots = [f for f in _load(built / "eras" / "today" / "lots.geojson")["features"] if f["properties"]["lot"] == a["lot"]]
    assert _inside(_bbox_of(lots), page.evaluate(BOUNDS)), (SEED, a)
    page.click("#back")
    page.wait_for_function("(z) => Math.abs(window.lotByLot.map.view().zoom - z) < 1e-6", arg=before["zoom"])
    assert page.evaluate("document.body.dataset.zoom") == "city"
    assert page.errors == []


def test_a_one_match_street_search_highlights_its_lots_and_fits_the_map_to_them(app, built):
    page = app
    index = _load(built / "search.json")
    single = [s for s in index["streets"] if _find(page, s["street"])["count"] == 1]
    assert single, "the fixture has a street that is the only match for itself"
    s = RNG.choice(single)
    _search(page, s["street"])
    _wait_jump(page, 0)
    assert page.is_hidden("#search-results")
    assert _inside(s["bbox"], page.evaluate(BOUNDS)), (SEED, s)
    shown = {f["lot"] for f in page.evaluate(
        "() => window.lotByLot.map.map().queryRenderedFeatures({layers: ['lot-highlight']}).map(f => f.properties)")}
    assert shown == set(s["lots"]), (SEED, s, shown)
    assert page.errors == []


def test_a_search_with_no_match_says_so_and_offers_the_three_nearest_spellings(app, built):
    page = app
    index = _load(built / "search.json")
    spellings = {}
    for item in index["addresses"] + index["streets"] + index["owners"]:
        text = item.get("address") or item.get("street") or item.get("spelling")
        spellings.setdefault(_plain(text), text)
    # a street's name with one letter changed, so it matches nothing
    street = RNG.choice(index["streets"])["street"]
    i = next(i for i, c in enumerate(street) if c.isalpha() and i > 0)
    typo = street[:i] + ("q" if street[i].lower() != "q" else "x") + street[i + 1:]
    found = _find(page, typo)
    assert found["count"] == 0, (SEED, typo)
    _search(page, typo)
    page.wait_for_selector("#search-results:not([hidden]) .search-none")
    assert page.text_content("#search-results .search-none") == f"No lot, street or owner matches “{typo}”."
    offered = page.locator("#search-results .search-row--nearest").all_text_contents()
    assert len(offered) == 3
    assert all(o in spellings.values() for o in offered)
    distances = sorted(_levenshtein(_plain(typo), k) for k in spellings)
    assert sorted(_levenshtein(_plain(typo), _plain(o)) for o in offered) == distances[:3], (SEED, typo, offered)
    assert street in offered or _levenshtein(_plain(typo), _plain(street)) > distances[2]
    # picking one searches for it
    page.locator("#search-results .search-row--nearest").first.click()
    page.wait_for_function("(t) => document.getElementById('search').value === t", arg=offered[0])
    assert page.errors == []
