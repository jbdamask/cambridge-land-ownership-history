"""Acceptance 24 (and 12 for the deed eras): each chain of title runs from the deed at the city's book and
page back to a deed recorded before 1930 or to one whose earlier link no online record names; each link
either is the book and page the later deed cites or records how it was found. A deed era owner shown has a
deed source with a manifest entry, and one deed in force across eras links the owner records it shows.

The link check runs on the fixture's chains and on every chain committed in data/chains/.
"""
import copy
import json
from pathlib import Path

from conftest import DATA
from landmap import paths
from landmap.build import deeds, sources


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _problems(data: Path) -> tuple[int, list[str]]:
    ds = deeds.load_deeds(data)
    rows = sources.manifest_rows(data)
    chains = deeds.load_chains(data)
    return len(chains), [p for c in chains.values() for p in deeds.link_problems(c, ds, rows)]


def test_every_fixture_link_is_cited_or_records_how_it_was_found():
    n, problems = _problems(DATA)
    assert n == 4 and not problems, problems
    found = {x["found_by"] for c in deeds.load_chains(DATA).values() for x in c["links"]}
    assert {"city_book_page", "cited", "name_search", "grantor_index"} <= found


def test_every_committed_link_is_cited_or_records_how_it_was_found(capsys):
    n, problems = _problems(paths.DATA_DIR)
    with capsys.disabled():
        print(f"\nacceptance 24: checked the links of {n} committed chains of title in {paths.DATA_DIR / 'chains'}")
    assert not problems, problems


def test_the_link_check_fails_a_link_with_neither():
    ds = deeds.load_deeds(DATA)
    rows = sources.manifest_rows(DATA)
    chain = deeds.load_chains(DATA)["168-48"]
    assert deeds.link_problems(chain, ds, rows) == []

    searched_none = copy.deepcopy(chain)
    searched_none["links"][2]["searched"] = []  # found in the grantor index, but no saved page says so
    assert deeds.link_problems(searched_none, ds, rows)

    not_cited = copy.deepcopy(chain)
    not_cited["links"][2].update(found_by="cited", searched=[])  # the 1935 deed cites no earlier deed
    assert deeds.link_problems(not_cited, ds, rows)

    wrong_start = copy.deepcopy(chain)
    wrong_start["start"]["book_page"] = ["1/1"]
    assert deeds.link_problems(wrong_start, ds, rows)

    unsaved = copy.deepcopy(chain)
    unsaved["links"][2]["searched"] = ["registry/registry-search/not-saved.html"]
    assert deeds.link_problems(unsaved, ds, rows)

    early_end = copy.deepcopy(chain)
    early_end["links"] = early_end["links"][:2]  # the oldest link left is from 1935
    assert deeds.link_problems(early_end, ds, rows)

    no_pages = copy.deepcopy(deeds.load_chains(DATA)["168-51"])
    no_pages["end"]["searched"] = []
    assert deeds.link_problems(no_pages, ds, rows)


def test_chains_json_lists_the_counted_deeds_newest_first_to_the_end(deeds_built):
    out = _load(deeds_built / "chains.json")
    chains = deeds.load_chains(DATA)
    assert set(out) == set(chains)
    for lot, c in out.items():
        links = chains[lot]["links"]
        counted = [x for x in links if (deeds_built / "deeds" / x["deed"]).is_dir()]
        assert c["pending"] == []  # every fixture chain's last verdict passes its links
        assert [d["deed"] for d in c["deeds"]] == [x["deed"] for x in counted]
        assert [d["recorded"] for d in c["deeds"]] == sorted((d["recorded"] for d in c["deeds"]), reverse=True)
        assert c["start_book_page"] == chains[lot]["start"]["book_page"]
        for d, x in zip(c["deeds"], counted):
            assert (d["found_by"], d["from"]) == (x["found_by"], x["from"])
            assert d["found_by"] in ("city_book_page", "cited") or x["searched"]
        whole = len(counted) == len(links)
        assert c["end"]["reason"] == (chains[lot]["end"]["reason"] if whole else None), lot
    assert out["168-52"]["end"]["reason"] is None and len(out["168-52"]["deeds"]) == 2
    assert out["168-47"]["end"]["reason"] == "before_1930" and out["168-51"]["end"]["reason"] == "no_online_link"


def test_every_deed_era_owner_has_a_deed_source_with_a_manifest_entry(deeds_built):
    rows = sources.manifest_rows(DATA)
    shown = 0
    for e in deeds.deed_eras(DATA):
        d = deeds_built / "eras" / e["era"]
        srcs = _load(d / "sources.json")
        for f in _load(d / "lots.geojson")["features"]:
            p = f["properties"]
            if p["shade"] not in ("owner", "condo"):
                continue
            src = srcs[p["source"]]
            assert src["kind"] == "deed" and ((src["book"] and src["page"]) or src["certificate"]), p
            match = [r for r in rows if (r["url"], r["store_path"], r["dataset"], r["fetched_at"]) ==
                     (src["url"], src["store_path"], src["dataset"], src["fetched_at"])]
            assert match and match[0]["deed"] == src["deed"] and match[0]["image_page"] == 1, src["id"]
            deed = _load(DATA / "deeds" / f"{src['deed']}.json")
            assert len(src["images"]) == len(deed["images"])
            assert all((deeds_built / i).is_file() for i in src["images"])
            assert src["deed"] in [x["deed"] for x in deeds.load_chains(DATA)[p["chain"]]["links"]]
            shown += 1
    assert shown >= 4


def test_chains_json_sources_name_the_deed_they_show(deeds_built):
    for lot, c in _load(deeds_built / "chains.json").items():
        for d in c["deeds"]:
            if d["source"] is None:
                continue
            era = d["source"].split(":", 1)[0]
            assert _load(deeds_built / "eras" / era / "sources.json")[d["source"]]["deed"] == d["deed"]
    assert _load(deeds_built / "chains.json")["168-48"]["deeds"][1]["source"] == "1940:168-48"


def test_a_deed_in_force_across_eras_links_the_owner_records_it_shows(deeds_built):
    links = _load(deeds_built / "links.json")["links"]
    rows = {r["url"] for r in sources.manifest_rows(DATA)}
    by_id = {x["id"]: x for x in links}
    assert "deed:rec-6100-12" in by_id
    for link in links:
        eras_ = [o.split(":", 1)[0] for o in link["owners"]]
        assert len(eras_) == len(set(eras_)) >= 2, link["id"]
        assert link["source"]["url"] in rows and link["note"].strip()
        if link["id"].startswith("deed:"):
            assert link["source"]["kind"] == "deed" and link["id"] == f"deed:{link['source']['deed']}"
            for oid, era in zip(link["owners"], eras_):
                owner = _load(deeds_built / "eras" / era / "owners.json")[oid]
                srcs = _load(deeds_built / "eras" / era / "sources.json")
                assert any(srcs[s]["deed"] == link["source"]["deed"] for s in owner["sources"]), oid
    # the 1950 deed of 168-47 is in force in 1960 only, so it links nothing
    assert "deed:rec-24000-100" not in by_id and "deed:rec-4800-50" not in by_id


def test_no_owner_record_spans_two_deed_eras(deeds_built):
    seen: dict[str, str] = {}
    for e in deeds.deed_eras(DATA):
        for oid, rec in _load(deeds_built / "eras" / e["era"] / "owners.json").items():
            assert oid.startswith(f"{e['era']}:") and rec["era"] == e["era"]
            assert oid not in seen
            seen[oid] = e["era"]


def test_every_counted_deed_page_has_its_web_copy(deeds_built):
    for p in sorted((DATA / "deeds").glob("*-*.json")):
        d = _load(p)
        web = deeds_built / "deeds" / d["deed"]
        counted = deeds.deed_counts(d, _load(DATA / "checks" / "deeds" / p.name)["verdicts"])
        assert web.is_dir() == counted, d["deed"]
        if counted:
            assert sorted(x.name for x in web.iterdir()) == [f"p{i['image_page']:02d}.jpg" for i in d["images"]]
    assert (deeds_built / "sheets" / "plan-512-33.jpg").is_file()
