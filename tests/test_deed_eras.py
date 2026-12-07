"""Acceptance 23: in each deed era, each of today's lots inside the transcribed areas shows the grantee of the
latest checked deed in its chain recorded on or before 1 January of the era's year, linked to that deed's
book, page and name crop, or fog with a note listing every deed opened and every index searched; outside the
transcribed areas, "not yet transcribed", never fog, naming the registry and the lot's last deed book and page.

Built from the fixture (tests/fixtures/make_deeds_fixture.py says what each chain holds).
"""
import csv
import json
from pathlib import Path

from conftest import DATA, FIX, STORE, build_deeds
from landmap.build import deeds, sources


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _era_ids(data: Path = DATA) -> list[dict]:
    return deeds.deed_eras(data)


def _by_chain(out: Path, era: str) -> dict[str, list[dict]]:
    feats = _load(out / "eras" / era / "lots.geojson")["features"]
    got: dict[str, list[dict]] = {}
    for f in feats:
        got.setdefault(f["properties"]["chain"], []).append(f["properties"])
    return got


def _today_lots(out: Path) -> dict[str, str | None]:
    return {f["properties"]["lot"]: f["properties"]["area"]
            for f in _load(out / "eras" / "today" / "lots.geojson")["features"] if f["properties"]["kind"] == "lot"}


def _book_pages() -> dict[str, str | None]:
    """Each lot's first BookPage on a row that is not a unit, read from the fixture CSV here, not by the module."""
    row = next(json.loads(l) for l in (DATA / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines()
               if l and json.loads(l)["store_path"].endswith(".csv"))
    out: dict[str, str | None] = {}
    with open(STORE / row["store_path"], encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            out.setdefault(r["GISID"], None)
            if not r["Unit"].strip() and out[r["GISID"]] is None and r["BookPage"] not in ("NULL", "/", ""):
                out[r["GISID"]] = r["BookPage"]
    return out


def _counted(deed_id: str, data: Path = DATA) -> bool:
    d = _load(data / "deeds" / f"{deed_id}.json")
    v = [x for x in _load(data / "checks" / "deeds" / f"{deed_id}.json")["verdicts"] if x["reading"] == d["reading"]]
    return bool(v) and all(v[-1][f] == "pass" for f in deeds.CHECKED_FIELDS)


def test_each_deed_era_writes_its_files_and_every_one_of_todays_lots(deeds_built):
    assert len(_era_ids()) == 2
    for name in ("chains.json", "links.json"):
        assert (deeds_built / name).is_file()
    today = _today_lots(deeds_built)
    for e in _era_ids():
        d = deeds_built / "eras" / e["era"]
        for name in ("lots.geojson", "owners.json", "sources.json", "notes.json"):
            assert (d / name).is_file(), (e["era"], name)
        got = _by_chain(deeds_built, e["era"])
        assert set(got) == set(today), e["era"]
        for lot, props in got.items():  # one lot, one shade, however many polygons
            assert len({(p["shade"], p["owner"], p["source"], p["note"]) for p in props}) == 1, (e["era"], lot)


def test_inside_the_area_each_owner_is_the_grantee_of_the_latest_counted_deed_with_its_crop(deeds_built):
    shown = 0
    for e in _era_ids():
        srcs = _load(deeds_built / "eras" / e["era"] / "sources.json")
        owners = _load(deeds_built / "eras" / e["era"] / "owners.json")
        for lot, props in _by_chain(deeds_built, e["era"]).items():
            p = props[0]
            if p["shade"] != "owner":
                continue
            assert p["area"] and p["kind"] == "lot" and p["lot"] == lot
            chain = _load(DATA / "chains" / f"{lot}.json")
            dated = [(_load(DATA / "deeds" / f"{x['deed']}.json")["recorded"], x["deed"]) for x in chain["links"]]
            latest = max((r, did) for r, did in dated if r <= e["as_of"])[1]
            deed = _load(DATA / "deeds" / f"{latest}.json")
            assert _counted(latest)
            src = srcs[p["source"]]
            assert src["kind"] == "deed" and src["deed"] == latest and src["chain"] == lot
            assert (src["book"], src["page"], src["certificate"]) == (deed["book"], deed["page"], deed["certificate"])
            assert p["owner"] == f"{e['era']}:{deed['grantees'][0]}" == p["owners"][0]
            assert owners[p["owner"]]["name"] == deed["grantees"][0] and p["source"] in owners[p["owner"]]["sources"]
            assert src["crops"]["grantees"] and all((FIX / c).is_file() for c in src["crops"]["grantees"])
            shown += 1
    assert shown >= 4


def test_the_fixture_chains_show_these_deeds(deeds_built):
    """What the fixture was made to show (tests/fixtures/make_deeds_fixture.py)."""
    want = {("1940", "168-47"): "rec-4800-50", ("1960", "168-47"): "rec-24000-100",
            ("1940", "168-48"): "rec-6100-12", ("1960", "168-48"): "rec-6100-12", ("1960", "168-51"): "rec-9800-77"}
    got = {}
    for e in _era_ids():
        srcs = _load(deeds_built / "eras" / e["era"] / "sources.json")
        for lot, props in _by_chain(deeds_built, e["era"]).items():
            if props[0]["shade"] == "owner":
                got[(e["era"], lot)] = srcs[props[0]["source"]]["deed"]
    assert got == want
    owners = {era: _by_chain(deeds_built, era)["168-47"][0]["owner"] for era in ("1940", "1960")}
    assert owners["1940"].split(":", 1)[1] != owners["1960"].split(":", 1)[1], "the owner changes between eras"


def test_fog_lists_every_deed_opened_and_every_search_page(deeds_built):
    fog = 0
    rows = {r["store_path"]: r for r in sources.manifest_rows(DATA)}
    for e in _era_ids():
        notes = _load(deeds_built / "eras" / e["era"] / "notes.json")
        assert set(notes) == {p[0]["note"] for p in _by_chain(deeds_built, e["era"]).values() if p[0]["note"]}
        for lot, props in _by_chain(deeds_built, e["era"]).items():
            p = props[0]
            if p["shade"] != "fog":
                continue
            fog += 1
            assert p["kind"] == "ground" and p["area"] and p["note"] == f"{e['era']}:{lot}"
            chain = _load(DATA / "chains" / f"{lot}.json")
            assert chain["end"]["reason"] == "no_online_link"
            note = notes[p["note"]]
            assert note["reason"] == "chain_stops" and note["text"].strip()
            assert [s["deed"] for s in note["searched"] if s["deed"]] == [x["deed"] for x in chain["links"]]
            pages = [s for x in chain["links"] for s in x["searched"]] + chain["end"]["searched"]
            assert [s["store_path"] for s in note["searched"] if s["query"]] == pages
            for s in note["searched"]:
                assert s["dataset"] and s["url"] and s["title"] and s["result"].strip(), s
                assert rows[s["store_path"]]["url"] == s["url"]
                if s["query"]:
                    assert s["query"] == rows[s["store_path"]]["query"] and s["deed"] is None
                else:
                    d = _load(DATA / "deeds" / f"{s['deed']}.json")
                    assert (s["book"], s["page"]) == (d["book"], d["page"])
    assert fog == 1


def test_outside_the_area_every_deed_era_is_not_yet_transcribed_naming_the_last_deed(deeds_built):
    bps = _book_pages()
    outside = 0
    for e in _era_ids():
        for lot, props in _by_chain(deeds_built, e["era"]).items():
            p = props[0]
            if p["area"] is not None:
                continue
            outside += 1
            assert p["kind"] == "ground" and p["shade"] == "not_yet_transcribed" and p["note"] is None
            assert p["registry"]["dataset"].startswith("registry-") and p["registry"]["deed"] is None
            assert p["registry"]["book_page"] == bps.get(lot), lot
    assert outside >= 10


def test_inside_the_area_a_lot_waits_on_the_deed_it_needs(deeds_built):
    waits = {(e["era"], lot): props[0]["registry"]["deed"]
             for e in _era_ids() for lot, props in _by_chain(deeds_built, e["era"]).items()
             if props[0]["area"] and props[0]["shade"] == "not_yet_transcribed"}
    # the 1945 certificate does not count yet; in 1940 the 2014 line runs through it
    assert waits[("1960", "168-52")] == "cert-98765" and not _counted("cert-98765")
    assert waits[("1940", "168-52")] == "cert-41200" and _counted("cert-41200")
    # lots with no chain file name no deed
    for lot in ("168-50", "168-53", "168-54", "168-38"):
        assert waits[("1940", lot)] is None and waits[("1960", lot)] is None
    assert not any(props[0]["shade"] == "fog" and not props[0]["area"]
                   for e in _era_ids() for props in _by_chain(deeds_built, e["era"]).values())


def _chain_verdict(data: Path, lot: str, **fields) -> None:
    """Append a chain verdict for lot (verdicts are appended, never edited), copying the last one's fields."""
    p = data / "checks" / "chains" / f"{lot}.json"
    c = _load(p)
    c["verdicts"].append({**c["verdicts"][-1], **fields, "checker": "test-checker", "note": "test verdict"})
    p.write_text(json.dumps(c, indent=2), encoding="utf-8")


def test_a_name_search_link_shows_its_grantee_only_after_the_chain_check_passes_it(deeds_built,
                                                                                 deeds_data_copy, tmp_path):
    # passing verdict (the fixture): 1960 shows the 1958 grantee reached by name search
    chain = _load(DATA / "chains" / "168-51.json")
    assert [x["found_by"] for x in chain["links"]] == ["city_book_page", "name_search"]
    assert _by_chain(deeds_built, "1960")["168-51"][0]["shade"] == "owner"
    # the chain's last verdict fails the links: the same lot waits, naming the deed
    _chain_verdict(deeds_data_copy, "168-51", links="fail")
    out = build_deeds(deeds_data_copy, tmp_path / "out")
    p = _by_chain(out, "1960")["168-51"][0]
    assert p["shade"] == "not_yet_transcribed" and p["owner"] is None and p["kind"] == "ground"
    assert p["registry"]["deed"] == "rec-9800-77" and _counted("rec-9800-77", deeds_data_copy)
    assert not any(o["name"] in _load(DATA / "deeds" / "rec-9800-77.json")["grantees"]
                   for o in _load(out / "eras" / "1960" / "owners.json").values())


def test_a_verdict_that_has_not_checked_the_links_holds_a_name_search_owner(deeds_data_copy, tmp_path):
    _chain_verdict(deeds_data_copy, "168-51", links=None)  # the line still passes; only the links wait
    out = build_deeds(deeds_data_copy, tmp_path / "out")
    p = _by_chain(out, "1960")["168-51"][0]
    assert p["shade"] == "not_yet_transcribed" and p["registry"]["deed"] == "rec-9800-77"


def test_city_book_page_and_cited_links_need_no_links_verdict(deeds_data_copy, tmp_path):
    # 168-47 is reached by city_book_page and cited links only; 168-48's grantor index link is older than the
    # deed in force, so it holds nothing back
    assert [x["found_by"] for x in _load(DATA / "chains" / "168-48.json")["links"]][2] == "grantor_index"
    for lot in ("168-47", "168-48"):
        _chain_verdict(deeds_data_copy, lot, links="fail")
    out = build_deeds(deeds_data_copy, tmp_path / "out")
    srcs = {era: _load(out / "eras" / era / "sources.json") for era in ("1940", "1960")}
    for (era, lot), deed in {("1940", "168-47"): "rec-4800-50", ("1960", "168-47"): "rec-24000-100",
                             ("1940", "168-48"): "rec-6100-12", ("1960", "168-48"): "rec-6100-12"}.items():
        p = _by_chain(out, era)[lot][0]
        assert p["shade"] == "owner" and srcs[era][p["source"]]["deed"] == deed, (era, lot)


def test_chains_json_lists_a_deed_reached_by_an_unchecked_search_link_as_pending(deeds_data_copy, tmp_path):
    # docs/DATA.md "chains.json": the first link a search found that the chain's last verdict has not passed,
    # and every link older than it, leave `deeds` for `pending` and the chain shows no end
    _chain_verdict(deeds_data_copy, "168-51", links="fail")
    _chain_verdict(deeds_data_copy, "168-48", links=None)  # not yet checked waits the same as failed
    _chain_verdict(deeds_data_copy, "168-47", links="fail")  # city_book_page and cited links only
    out = build_deeds(deeds_data_copy, tmp_path / "out")
    built = _load(out / "chains.json")
    for lot, cut in (("168-51", 1), ("168-48", 2), ("168-47", None)):
        links = _load(DATA / "chains" / f"{lot}.json")["links"]
        cut = len(links) if cut is None else cut
        assert cut == len(links) or links[cut]["found_by"] in ("name_search", "grantor_index", "certificate")
        counted = [x for x in links if _counted(x["deed"], deeds_data_copy)]
        c = built[lot]
        assert [d["deed"] for d in c["deeds"]] == [x["deed"] for x in counted if links.index(x) < cut], lot
        assert [(d["deed"], d["found_by"], d["from"]) for d in c["pending"]] == \
            [(x["deed"], x["found_by"], x["from"]) for x in counted if links.index(x) >= cut], lot
        for d in c["pending"]:
            assert d["source"] is None and d["images"] and all((out / i).is_file() for i in d["images"])
    assert [d["deed"] for d in built["168-51"]["pending"]] == ["rec-9800-77"]
    assert [d["found_by"] for d in built["168-48"]["pending"]] == ["grantor_index"]
    assert built["168-51"]["end"]["reason"] is None and built["168-48"]["end"]["reason"] is None
    assert built["168-47"]["pending"] == [] and built["168-47"]["end"]["reason"] == "before_1930"
    # once the verdict passes the links, the deeds return to the chain
    _chain_verdict(deeds_data_copy, "168-51", links="pass")
    again = _load(build_deeds(deeds_data_copy, tmp_path / "again") / "chains.json")["168-51"]
    assert again["pending"] == [] and "rec-9800-77" in [d["deed"] for d in again["deeds"]]
    assert again["end"]["reason"] == "no_online_link"


def test_a_link_not_yet_read_holds_every_era_it_might_be_in_force_in(deeds_data_copy, tmp_path):
    (deeds_data_copy / "deeds" / "rec-24000-100.json").unlink()
    out = build_deeds(deeds_data_copy, tmp_path / "out")
    for era in ("1940", "1960"):
        p = _by_chain(out, era)["168-47"][0]
        assert p["shade"] == "not_yet_transcribed" and p["registry"]["deed"] == "rec-24000-100", era


def test_a_deed_whose_pages_are_derived_names_the_served_document_as_its_saved_copy(tmp_path):
    """docs/DATA.md "Source store": a page derived from a multi-page document is not a saved copy, so a deed's
    source names the document the registry served; its page images stay the derived pages."""
    doc = {"url": "https://registry.example.org/D/DownloadWizard.aspx", "fetched_at": "2026-12-07T16:35:00Z",
           "sha256": "d" * 64, "bytes": 9, "store_path": "registry/registry-recorded/rec-1-2/document.tif",
           "dataset": "registry-recorded", "sheet": None, "title": "Book 1 Page 2", "via": "chrome",
           "deed": "rec-1-2", "image_page": None, "query": None, "pages": 1, "derived_from": None}
    page = doc | {"sha256": "e" * 64, "store_path": "registry/registry-recorded/rec-1-2/p01.tif", "image_page": 1,
                  "title": "Book 1 Page 2: image page 1 of 1, derived", "pages": None,
                  "derived_from": doc["store_path"]}
    (tmp_path / "manifest").mkdir()
    (tmp_path / "manifest" / "registry-1-1.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in (doc, page)), encoding="utf-8")
    reg = deeds._Registry(tmp_path)
    deed = {"deed": "rec-1-2", "images": [{"store_path": page["store_path"], "sha256": page["sha256"],
                                           "image_page": 1}]}
    assert reg.first_row(deed) == doc
    assert reg.image_row("rec-1-2", deed["images"][0]) == page
