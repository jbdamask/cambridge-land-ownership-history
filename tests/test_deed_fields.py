"""Acceptance 28: the built data for a deed era holds no field beyond grantor, grantee, recording date, book and
page, the cited book and page and the name crops: no price, no mortgage, no party's address (spec "Owners
after 1930" step 9). It fails on any key beyond those docs/DATA.md lists for a deed era's sources.json,
lots.geojson, owners.json and notes.json, and for chains.json and links.json.
"""
import json
from pathlib import Path

from conftest import DATA
from landmap.build import deeds

SOURCE = {"id", "kind", "era", "dataset", "title", "url", "store_path", "fetched_at", "deed", "office", "book",
          "page", "certificate", "recorded", "grantors", "grantees", "cites", "crops", "images", "chain"}
CITE = {"office", "book", "page", "certificate"}
CROPS = {"grantors", "grantees", "recorded", "book_page", "cites"}
LOT = {"kind", "lot", "shade", "owner", "owners", "color_index", "source", "note", "sheets", "area", "address",
       "chain", "line", "registry"}
LINE = {"kind", "era", "sheet", "lot", "deeds"}
REGISTRY = {"dataset", "book_page", "deed"}
OWNER = {"id", "era", "name", "co_owner", "lots", "units", "sources", "color_index"}
NOTE = {"id", "era", "text", "reason", "searched"}
SEARCHED = {"dataset", "sheet", "deed", "book", "page", "query", "title", "url", "store_path", "result"}
CHAIN = {"lot", "start_book_page", "deeds", "pending", "end"}
CHAIN_DEED = {"deed", "recorded", "grantors", "grantees", "office", "book", "page", "certificate", "cites",
              "found_by", "from", "url", "images", "source"}
END = {"reason", "note"}
LINK = {"id", "owners", "source", "note"}
LINK_SOURCE = {"kind", "dataset", "deed", "book", "page", "url"}


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def extra_keys(out: Path, eras: list[str]) -> list[str]:
    """Every key in the deed eras' built files, chains.json and links.json beyond those listed above."""
    bad = []

    def over(where: str, obj: dict, allowed: set, exact: bool = False):
        keys = set(obj)
        if keys - allowed:
            bad.append(f"{where}: {sorted(keys - allowed)}")
        if exact and allowed - keys:
            bad.append(f"{where}: missing {sorted(allowed - keys)}")

    for era in eras:
        d = out / "eras" / era
        for sid, s in _load(d / "sources.json").items():
            over(f"{era} source {sid}", s, SOURCE, exact=True)
            for c in s["cites"]:
                over(f"{era} source {sid} cites", c, CITE)
            over(f"{era} source {sid} crops", s["crops"], CROPS)
        for f in _load(d / "lots.geojson")["features"]:
            p = f["properties"]
            over(f"{era} lot {p.get('chain')}", p, LOT, exact=True)
            if p["line"]:
                over(f"{era} lot {p['chain']} line", p["line"], LINE, exact=True)
            if p["registry"]:
                over(f"{era} lot {p['chain']} registry", p["registry"], REGISTRY, exact=True)
        for oid, o in _load(d / "owners.json").items():
            over(f"{era} owner {oid}", o, OWNER, exact=True)
        for nid, n in _load(d / "notes.json").items():
            over(f"{era} note {nid}", n, NOTE, exact=True)
            for s in n["searched"]:
                over(f"{era} note {nid} searched", s, SEARCHED, exact=True)
    for lot, c in _load(out / "chains.json").items():
        over(f"chain {lot}", c, CHAIN, exact=True)
        over(f"chain {lot} end", c["end"], END, exact=True)
        for x in c["deeds"] + c["pending"]:
            over(f"chain {lot} deed {x.get('deed')}", x, CHAIN_DEED, exact=True)
            for cite in x["cites"]:
                over(f"chain {lot} deed {x['deed']} cites", cite, CITE)
    for link in _load(out / "links.json")["links"]:
        over(f"link {link.get('id')}", link, LINK, exact=True)
        over(f"link {link.get('id')} source", link["source"], LINK_SOURCE, exact=True)
    return bad


def _eras() -> list[str]:
    return [e["era"] for e in deeds.deed_eras(DATA)]


def test_no_deed_era_file_holds_a_field_beyond_those_listed(deeds_built):
    assert extra_keys(deeds_built, _eras()) == []
    # the fixture's built files hold each kind of thing the lists cover
    srcs = [_load(deeds_built / "eras" / e / "sources.json") for e in _eras()]
    assert any(s["cites"] for era in srcs for s in era.values())
    assert _load(deeds_built / "links.json")["links"] and _load(deeds_built / "chains.json")


def test_every_chain_deed_opens_its_saved_pages_and_original_url(deeds_built):
    """Spec "What the user sees", owner card: every deed in the chain opens its saved image, with the original
    URL beside it, whether or not a deed era shows it (`source` null)."""
    listed = [x for c in _load(deeds_built / "chains.json").values() for x in c["deeds"]]
    assert any(x["source"] is None for x in listed)  # the fixture has a deed no shown deed era is in force in
    for x in listed:
        assert x["url"] and x["url"].startswith("http"), x["deed"]
        assert x["images"], x["deed"]
        for rel in x["images"]:
            assert rel.startswith(f"deeds/{x['deed']}/p") and (deeds_built / rel).is_file(), (x["deed"], rel)


def test_the_check_fails_on_a_price_a_mortgage_or_an_address(deeds_built, tmp_path):
    import shutil

    out = tmp_path / "out"
    shutil.copytree(deeds_built, out)
    era = _eras()[0]
    p = out / "eras" / era / "sources.json"
    srcs = _load(p)
    sid = next(iter(srcs))
    srcs[sid]["consideration"] = "1"
    p.write_text(json.dumps(srcs), encoding="utf-8")
    p = out / "chains.json"
    chains = _load(p)
    lot = next(iter(chains))
    chains[lot]["deeds"][0]["mortgage"] = "1"
    p.write_text(json.dumps(chains), encoding="utf-8")
    p = out / "eras" / era / "owners.json"
    owners = _load(p)
    oid = next(iter(owners))
    owners[oid]["address"] = "1"
    p.write_text(json.dumps(owners), encoding="utf-8")
    bad = extra_keys(out, _eras())
    assert any("consideration" in b for b in bad) and any("mortgage" in b for b in bad) \
        and any("address" in b for b in bad), bad


def test_the_deed_files_keep_no_price_mortgage_or_address():
    """The committed deed files the build reads hold only the fields docs/DATA.md "Deeds" lists."""
    allowed = {"deed", "office", "instrument", "book", "page", "document", "certificate", "images", "reading",
               "grantors", "grantees", "recorded", "cites", "premises", "plans", "crops", "reader", "note"}
    from landmap import paths

    for data in (DATA, paths.DATA_DIR):
        for d in deeds.load_deeds(data).values():
            assert set(d) <= allowed, (d["deed"], sorted(set(d) - allowed))
