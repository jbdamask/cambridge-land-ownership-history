"""How much of each era is filled in (bead cambridge-land-ownership-history-4rh): each era of the era stepper
draws a meter of its `filled` shares (build/eras.json), and hovering or focusing the era gives the numbers,
such as "1886: 0.4% owners from the atlas, 92% not yet transcribed, 7.6% fog".
"""
from __future__ import annotations

import json
import re
from pathlib import Path

FROM = {"atlas": "from the atlas", "deed": "from deeds", "city": "from city data"}
PARTS = [("owner", "owners"), ("not_yet_transcribed", "not yet transcribed"), ("fog", "fog")]


def _eras(built: Path) -> list[dict]:
    return json.loads((built / "eras.json").read_text(encoding="utf-8"))["eras"]


def _percent(x: float) -> str:
    if x <= 0:
        return "0%"
    if x >= 1:
        return "100%"
    p = x * 100
    if p < 0.1:
        return "under 0.1%"
    if p > 99.9:
        return "over 99.9%"
    if p < 10 or p > 90:
        return re.sub(r"\.0$", "", f"{p:.1f}") + "%"
    return f"{round(p)}%"


def _text(e: dict) -> str:
    f = e["filled"]
    return f"{e['label']}: " + ", ".join(
        f"{_percent(f[k])} {words}" + (f" {FROM[e['kind']]}" if k == "owner" else "") for k, words in PARTS)


METERS = """() => [...document.querySelectorAll('#era-list button')].map((b) => {
  const m = b.querySelector('.fill-meter');
  const w = m.getBoundingClientRect().width;
  return {era: b.dataset.era, height: m.getBoundingClientRect().height, width: w,
          parts: [...m.querySelectorAll('.fill-meter-part')].map((p) => ({
            part: p.dataset.part, share: Number(p.dataset.share), frac: p.getBoundingClientRect().width / w,
            bg: getComputedStyle(p).backgroundImage}))};
})"""


def test_each_era_draws_a_meter_of_its_three_shares_in_order(app, built):
    eras = _eras(built)
    meters = app.evaluate(METERS)
    assert [m["era"] for m in meters] == [e["era"] for e in eras]
    for m, e in zip(meters, eras):
        assert m["height"] > 0, e["era"]
        want = [(k, e["filled"][k]) for k, _ in PARTS if e["filled"][k] > 0]
        assert [(p["part"], p["share"]) for p in m["parts"]] == want, e["era"]
        slack = 3 * len(m["parts"]) / m["width"]
        for p in m["parts"]:
            # widths follow the shares; each part keeps at least 2 pixels and a 1-pixel line between, so allow those
            assert abs(p["frac"] - p["share"]) <= slack, (e["era"], p, m["width"])
            if p["part"] == "not_yet_transcribed":
                assert "not-yet-transcribed.svg" in p["bg"], p
            if p["part"] == "fog":
                assert "fog.svg" in p["bg"], p
    # the fixture draws all three looks somewhere, and today is mostly owners
    assert {p["part"] for m in meters for p in m["parts"]} == {k for k, _ in PARTS}
    today = next(m for m in meters if m["era"] == "today")
    assert today["parts"][0]["part"] == "owner" and today["parts"][0]["frac"] > 0.5
    assert app.errors == []


def test_hovering_an_era_gives_its_numbers(app, built):
    page = app
    for e in _eras(built):
        page.hover(f"#era-list button[data-era='{e['era']}']")
        page.wait_for_function("(era) => document.getElementById('era-fill-note').dataset.era === era", arg=e["era"])
        note = page.evaluate("""() => { const n = document.getElementById('era-fill-note');
          return {hidden: n.hidden, numbers: n.querySelector('.era-fill-numbers').textContent,
                  bottom: n.getBoundingClientRect().bottom,
                  top: document.querySelector('#era-stepper').getBoundingClientRect().top}; }""")
        assert not note["hidden"]
        assert note["numbers"] == _text(e)
        assert note["bottom"] <= note["top"], "the numbers show above the stepper, not over it"
    page.mouse.move(640, 300)
    page.wait_for_function("document.getElementById('era-fill-note').hidden")
    assert page.errors == []


def test_focusing_an_era_by_keyboard_gives_its_numbers_and_describes_it(app, built):
    page = app
    eras = _eras(built)
    page.focus(f"#era-list button[data-era='{eras[0]['era']}']")
    page.keyboard.press("Tab")
    page.keyboard.press("Shift+Tab")
    focused = page.evaluate("document.activeElement.dataset.era")
    e = next(x for x in eras if x["era"] == focused)
    page.wait_for_function("(era) => document.getElementById('era-fill-note').dataset.era === era", arg=focused)
    assert page.evaluate("document.querySelector('#era-fill-note .era-fill-numbers').textContent") == _text(e)
    for x in eras:
        said = page.evaluate("""(era) => { const b = document.querySelector(`#era-list button[data-era='${era}']`);
          return document.getElementById(b.getAttribute('aria-describedby')).textContent; }""", x["era"])
        assert said == _text(x)
    assert page.errors == []
