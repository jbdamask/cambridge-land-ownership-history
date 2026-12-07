"""The map page on the fixture (bead cambridge-land-ownership-history-99r; spec acceptance 1, 4, 9 and 19).

- The page opens on today at city zoom over the whole city outline, with the cursor in the search box.
- The era stepper lists every era of build/eras.json in year order, and the era banner names each era's
  kind (atlas, deeds or city data) and its source.
- City zoom shows hex tiles and lot zoom shows lot lines, switched by the zoom level alone.
- Every transcribed area is outlined and labeled in every era from first load (rule 7).
- landmap.serve serves the source store under /store/ and nothing outside its folders.
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from landmap import paths

from .conftest import FIX, STORE, settle, show_era

KIND_WORDS = {"atlas": "atlas", "deed": "deeds", "city": "city data"}

RENDERED = """(layers) => {
  const m = window.lotByLot.map.map();
  const out = {};
  for (const id of layers) out[id] = m.queryRenderedFeatures({layers: [id]}).map((f) => f.properties);
  return out;
}"""


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _eras(built: Path) -> list[dict]:
    return _load(built / "eras.json")["eras"]


def _bbox(fc: dict) -> list[float]:
    xs, ys = [], []

    def walk(c):
        if isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        else:
            for x in c:
                walk(x)

    for f in fc["features"]:
        walk(f["geometry"]["coordinates"])
    return [min(xs), min(ys), max(xs), max(ys)]


def _center(fc: dict) -> list[float]:
    w, s, e, n = _bbox(fc)
    return [(w + e) / 2, (s + n) / 2]


def test_the_page_opens_on_today_at_city_zoom_over_the_whole_city_with_the_cursor_in_search(app, built):
    page = app
    assert page.evaluate("document.body.dataset.era") == "today"
    assert page.evaluate("document.body.dataset.zoom") == "city"
    assert page.evaluate("document.activeElement.id") == "search"
    city = _load(built / "city.geojson")
    w, s, e, n = _bbox(city)
    bounds = page.evaluate("""() => { const b = window.lotByLot.map.map().getBounds();
      return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]; }""")
    assert bounds[0] <= w and bounds[1] <= s and bounds[2] >= e and bounds[3] >= n, (bounds, [w, s, e, n])
    drawn = page.evaluate(RENDERED, ["city-outline"])["city-outline"]
    assert drawn and all(p["dataset"] == city["features"][0]["properties"]["dataset"] for p in drawn)
    assert page.evaluate("document.getElementById('era-banner-label').textContent") == \
        next(e for e in _eras(built) if e["era"] == "today")["label"]
    assert page.errors == []


def test_the_era_stepper_lists_every_era_in_year_order(app, built):
    eras = _eras(built)
    kinds = {e["kind"] for e in eras}
    assert kinds == {"atlas", "deed", "city"}, "the fixture holds atlas, deed and city eras"
    assert {"2014", "2020", "today"} <= {e["era"] for e in eras}
    listed = app.evaluate("[...document.querySelectorAll('#era-list button')].map(b => [b.dataset.era, b.textContent])")
    assert [era for era, _ in listed] == [e["era"] for e in eras]
    years = [e["year"] for e in eras]
    assert years == sorted(years)
    for (_, text), e in zip(listed, eras):
        assert text.startswith(e["label"]) and KIND_WORDS[e["kind"]] in text.lower()


def test_the_banner_names_each_eras_kind_and_source_as_the_stepper_moves(app, built):
    page = app
    eras = _eras(built)
    page.click(f"#era-list button[data-era='{eras[0]['era']}']")
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=eras[0]["era"])
    assert page.is_disabled("#era-previous")
    page.focus("#search")  # the cursor is in the empty search box, where the arrow keys step the era
    for i, e in enumerate(eras):
        page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=e["era"])
        banner = page.evaluate("""() => ({label: document.getElementById('era-banner-label').textContent,
          kind: document.getElementById('era-banner-kind').textContent,
          source: document.getElementById('era-banner-source').textContent,
          pressed: document.querySelector('#era-list button[aria-pressed="true"]').dataset.era})""")
        assert banner == {"label": e["label"], "kind": banner["kind"], "source": e["title"], "pressed": e["era"]}
        assert banner["kind"].lower() == KIND_WORDS[e["kind"]]
        if i + 1 < len(eras):
            if i % 2:
                page.keyboard.press("ArrowRight")
            else:
                page.click("#era-next")
    assert page.is_disabled("#era-next")
    page.keyboard.press("ArrowLeft")
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=eras[-2]["era"])
    page.click("#era-previous")
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=eras[-3]["era"])
    # with text in the search box the arrow keys move the cursor, not the era
    page.fill("#search", "abc")
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert page.evaluate("document.body.dataset.era") == eras[-3]["era"]
    assert page.errors == []


def test_city_zoom_shows_hex_tiles_and_lot_zoom_shows_lot_lines(app, built):
    page = app
    layers = ["hex-fill", "hex-texture", "lot-fill", "lot-texture", "lot-line"]
    area = _load(built / "areas.geojson")
    center = _center(area)
    for era in [e["era"] for e in _eras(built) if (built / "eras" / e["era"] / "lots.geojson").is_file()]:
        show_era(page, era)
        page.evaluate("(c) => window.lotByLot.map.moveTo({center: c, zoom: 14})", center)
        settle(page)
        assert page.evaluate("document.body.dataset.zoom") == "city"
        got = page.evaluate(RENDERED, layers)
        assert got["hex-fill"] or got["hex-texture"], era
        assert not (got["lot-fill"] or got["lot-texture"] or got["lot-line"]), era
        page.evaluate("(c) => window.lotByLot.map.moveTo({center: c, zoom: 18})", center)
        settle(page)
        assert page.evaluate("document.body.dataset.zoom") == "lot"
        got = page.evaluate(RENDERED, layers)
        assert got["lot-fill"] or got["lot-texture"], era
        has_lots = any(f["properties"]["kind"] == "lot"
                       for f in _load(built / "eras" / era / "lots.geojson")["features"])
        assert bool(got["lot-line"]) == has_lots, era  # an era whose sources draw no lot shows ground only
        assert all(p["kind"] == "lot" for p in got["lot-line"])
        assert not (got["hex-fill"] or got["hex-texture"]), era
        # the hex tiles drawn are the build's own, for this era
        hexes = _load(built / "eras" / era / "hex.json")
        page.evaluate("(c) => window.lotByLot.map.moveTo({center: c, zoom: 14})", center)
        settle(page)
        got = page.evaluate(RENDERED, ["hex-fill", "hex-texture"])
        for p in got["hex-fill"]:
            assert hexes[p["hex"]]["shade"] == "owner" and hexes[p["hex"]]["owner"] == p.get("owner")
        for p in got["hex-texture"]:
            assert hexes[p["hex"]]["shade"] == p["shade"] != "owner"
    assert page.errors == []


def test_every_transcribed_area_is_outlined_and_labeled_in_every_era_on_first_load(app, built):
    page = app
    areas = _load(built / "areas.geojson")["features"]
    assert areas, "the fixture has a transcribed area"
    want = {f["properties"]["id"]: f["properties"]["label"] for f in areas}
    for e in _eras(built):
        show_era(page, e["era"])
        outlined = {p["id"] for p in page.evaluate(RENDERED, ["area-outline"])["area-outline"]}
        assert outlined == set(want), e["era"]
        labels = page.evaluate("""() => [...document.querySelectorAll('.area-label')].map(el => {
          const r = el.getBoundingClientRect();
          return [el.dataset.area, el.textContent, r.width > 0 && r.height > 0 && r.top >= 0 && r.left >= 0
                  && r.bottom <= innerHeight && r.right <= innerWidth]; })""")
        assert {a: t for a, t, _ in labels} == want, e["era"]
        assert all(visible for *_, visible in labels), e["era"]
    assert page.evaluate("document.getElementById('search').value") == ""
    assert page.errors == []


def test_an_era_with_nothing_built_says_so(app, built):
    unbuilt = [e for e in _eras(built) if not (built / "eras" / e["era"] / "lots.geojson").is_file()]
    if not unbuilt:
        return
    show_era(app, unbuilt[0]["era"])
    assert app.is_visible("#map-status")
    assert unbuilt[0]["label"] in app.text_content("#map-status")
    show_era(app, "today")
    assert not app.is_visible("#map-status")


def test_the_server_takes_the_next_free_port_when_its_port_is_taken(built):
    taken = socket.socket()
    taken.bind(("127.0.0.1", 0))
    taken.listen()
    port = taken.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "landmap.serve", "--port", str(port), "--build", str(built),
                             "--store", str(STORE)], cwd=paths.ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    try:
        url = proc.stdout.readline().split()[-1]
        assert url.startswith("http://127.0.0.1:") and not url.endswith(f":{port}/")
        with urllib.request.urlopen(url + "build/eras.json") as r:
            assert json.loads(r.read())["eras"] == _eras(built)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        taken.close()


def test_the_server_serves_saved_copies_under_store_and_nothing_outside(server):
    row = json.loads((FIX / "data" / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines()[0])
    with urllib.request.urlopen(server + "store/" + row["store_path"]) as r:
        assert r.read() == (STORE / row["store_path"]).read_bytes()
    with urllib.request.urlopen(server + "vendor/maplibre/maplibre-gl.mjs") as r:
        assert r.headers["Content-Type"].startswith("text/javascript")
    for bad in ["build/../../config/paths.json", "store/%2e%2e/%2e%2e/config/paths.json", "../config/paths.json"]:
        try:
            with urllib.request.urlopen(server + bad) as r:
                body = r.read()
        except urllib.error.HTTPError as err:
            assert err.code == 404, bad
        else:
            assert b"source_store" not in body, bad
