"""The chain of title tool (landmap.deeds): a chain walked, read and checked on a synthetic deed page
(tests/fixtures/deeds/page.png), with the refusals that keep a checker from grading its own work (acceptance 25)
and `validate` keeping every price, mortgage and address out of the deed and chain files (acceptance 28).
"""
import json
import shutil
from pathlib import Path

import pytest
from test_store import FakeBucket

from landmap import store as store_mod
from landmap.build import deeds as D
from landmap.deeds import __main__ as tool
from landmap.store import Store

FIX = Path(__file__).parent / "fixtures"
PAGE = FIX / "deeds" / "page.png"
CITY_DATASETS = ("city-property-fy2027", "city-parcels-fy2027")
LOT = "168-47"  # the fixture property database gives it PID 13177 and BookPage 53750/198
NEWER, OLDER = "rec-53750-198", "rec-24000-100"
CROPS = {"book_page": [30, 15, 200, 35], "recorded": [30, 55, 220, 75], "grantors": [30, 105, 200, 125],
         "grantees": [30, 145, 230, 165], "cites": [30, 225, 240, 245], "premises": [30, 195, 280, 295]}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A data folder and a source store of their own: the fixture's FY2027 city copies, and the synthetic page
    saved as the first image page of two deeds, through `store add` with a fake bucket."""
    data, store, out = tmp_path / "data", tmp_path / "store", tmp_path / "out"
    rows = [json.loads(x) for x in (FIX / "data" / "manifest" / "city.jsonl").read_text().splitlines() if x.strip()]
    rows = [r for r in rows if r["dataset"] in CITY_DATASETS]
    (data / "manifest").mkdir(parents=True)
    (data / "manifest" / "city.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    for r in rows:
        dest = store / r["store_path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIX / "store" / r["store_path"], dest)
    shutil.copytree(FIX / "data" / "areas", data / "areas")
    bucket = FakeBucket()
    monkeypatch.setattr(store_mod, "default_bucket", lambda: bucket)
    s = Store(store, data, bucket=bucket)
    for deed in (NEWER, OLDER):
        s.add(PAGE, f"https://example.org/session/{deed}", f"registry-{LOT}", "registry-recorded", f"{deed} page 1",
              deed=deed, image_page=1)
    search = tmp_path / "search.html"
    search.write_text("<html>results</html>")
    s.add(search, "https://example.org/session/search", f"registry-{LOT}", "registry-search", "Name Search",
          query={"Search Type": "Name Search", "Last Name": "Fixturely", "Party Type": "Grantee"})
    return {"data": data, "store": store, "out": out, "s": s, "monkeypatch": monkeypatch}


def run(env, who: str, *args) -> int:
    env["monkeypatch"].setenv("BEADS_ACTOR", who)
    return tool.main([*args, "--data", str(env["data"]), "--store", str(env["store"]), "--out", str(env["out"])])


def crops(fields) -> list[str]:
    out = []
    for f in fields:
        out += ["--crop", f, "1", *map(str, CROPS[f])]
    return out


def read(env, who: str, deed: str, recorded: str, cites: list[str]) -> int:
    fields = ["book_page", "recorded", "grantors", "grantees", "premises"] + (["cites"] if cites else [])
    extra = [x for c in cites for x in ("--cites", c)]
    return run(env, who, "read", deed, "--instrument", "deed", "--grantor", "ALDOUS Q. FIXTURELY",
               "--grantee", "BERNICE T. SAMPLEWORTH", "--recorded", recorded, *extra, "--premises", "same",
               *crops(fields))


def walk(env) -> None:
    """The walker starts and links, a reader reads both deeds, a third agent sets the line."""
    assert run(env, "walker", "start", LOT) == 0
    assert run(env, "walker", "link", LOT, NEWER, "--found-by", "city_book_page") == 0
    assert read(env, "reader", NEWER, "2009-10-29", ["rec:24000/100"]) == 0
    assert run(env, "walker", "link", LOT, OLDER, "--found-by", "cited", "--from", NEWER) == 0
    assert read(env, "reader", OLDER, "1925-03-02", []) == 0
    assert run(env, "walker", "end", LOT, "--reason", "before_1930", "--note", "Book 24000 page 100 is 1925.") == 0
    assert run(env, "liner", "line", LOT, "--2014", LOT, "--note", "Both deeds convey the same premises.") == 0


def chain(env) -> dict:
    return json.loads((env["data"] / "chains" / f"{LOT}.json").read_text())


def test_registry_copies_are_saved_by_what_they_hold(env):
    rows = [json.loads(x) for x in (env["data"] / "manifest" / f"registry-{LOT}.jsonl").read_text().splitlines()]
    assert [r["store_path"] for r in rows] == [f"registry/registry-recorded/{NEWER}/p01.png",
                                               f"registry/registry-recorded/{OLDER}/p01.png",
                                               f"registry/registry-search/{LOT}-s01.html"]
    assert rows[0]["deed"] == NEWER and rows[0]["image_page"] == 1 and rows[0]["query"] is None
    assert rows[2]["deed"] is None and rows[2]["query"]["Last Name"] == "Fixturely"


def test_a_chain_walked_read_and_checked(env, capsys):
    walk(env)
    c = chain(env)
    assert c["start"] == {"dataset": "city-property-fy2027", "pids": ["13177"], "book_page": ["53750/198"],
                          "unit_deed": None}
    assert [x["found_by"] for x in c["links"]] == ["city_book_page", "cited"]
    assert c["walker"] == "walker" and c["lines_by"] == "liner"
    assert c["end"]["reason"] == "before_1930" and c["line_2014"]["lot"] == LOT
    d = json.loads((env["data"] / "deeds" / f"{NEWER}.json").read_text())
    assert d["reading"] == 1 and d["reader"] == "reader" and d["book"] == "53750" and d["page"] == "198"
    assert d["cites"] == [{"office": "recorded", "book": "24000", "page": "100", "certificate": None}]
    assert d["crops"]["grantors"] == [{"path": f"data/deeds/crops/{NEWER}-grantors-1-r1.png", "image_page": 1,
                                       "box_px": CROPS["grantors"]}]
    assert (env["data"] / "deeds" / "crops" / f"{NEWER}-cites-1-r1.png").is_file()
    # the build's own check of acceptance 24 finds nothing wrong with the links the tool wrote
    assert D.link_problems(c, D.load_deeds(env["data"]), D.S.manifest_rows(env["data"])) == []

    for deed in (NEWER, OLDER):
        assert run(env, "checker", "check-deed", deed, *[x for f in tool.FIELDS for x in (f"--{f.replace('_', '-')}",
                                                                                          "pass")],
                   "--note", "each field against its crop") == 0
    assert run(env, "checker", "check-chain", LOT, "--links", "pass", "--line-2014", "pass", "--note", "compared") == 0
    capsys.readouterr()
    assert run(env, "anyone", "status") == 0
    line = capsys.readouterr().out
    assert "deeds read 2, counted 2, failed 0, unchecked 0" in line and "links pass, line_2014 pass" in line
    assert run(env, "anyone", "status", "--area", "fixture-area") == 0
    out = capsys.readouterr().out
    assert f"{LOT}: 2 links, end before_1930" in out and "168-38: not started" in out

    assert run(env, "anyone", "view", NEWER, "--box", "0", "0", "300", "200") == 0
    assert (env["out"] / "deeds" / f"{NEWER}-p01_0_0_300_200.png").is_file()


def test_check_deed_refuses_its_reader(env, capsys):
    walk(env)
    args = [x for f in tool.FIELDS for x in (f"--{f.replace('_', '-')}", "pass")]
    with pytest.raises(SystemExit, match="refused: reader is rec-53750-198's reader"):
        run(env, "reader", "check-deed", NEWER, *args, "--note", "my own reading")
    assert not (env["data"] / "checks" / "deeds" / f"{NEWER}.json").exists()


def test_check_chain_refuses_its_walker_and_whoever_set_its_lines(env):
    walk(env)
    for who, role in (("walker", "walker"), ("liner", "setter of the lines")):
        with pytest.raises(SystemExit, match=f"refused: {who} is {LOT}'s {role}"):
            run(env, who, "check-chain", LOT, "--links", "pass", "--line-2014", "pass", "--note", "mine")
    assert not (env["data"] / "checks" / "chains" / f"{LOT}.json").exists()


def test_link_refuses_what_no_record_names(env):
    assert run(env, "walker", "start", LOT) == 0
    with pytest.raises(SystemExit, match="not the book and page the city gives"):
        run(env, "walker", "link", LOT, OLDER, "--found-by", "city_book_page")
    assert run(env, "walker", "link", LOT, NEWER, "--found-by", "city_book_page") == 0
    with pytest.raises(SystemExit, match="has not been read"):
        run(env, "walker", "link", LOT, OLDER, "--found-by", "cited", "--from", NEWER)
    with pytest.raises(SystemExit, match="lists with --searched"):
        run(env, "walker", "link", LOT, OLDER, "--found-by", "name_search", "--from", NEWER)
    with pytest.raises(SystemExit, match="no manifest row"):
        run(env, "walker", "link", LOT, OLDER, "--found-by", "name_search", "--from", NEWER,
            "--searched", "registry/registry-search/nowhere.html")
    with pytest.raises(SystemExit, match="refused: .*walker is walker"):
        run(env, "someone-else", "link", LOT, OLDER, "--found-by", "name_search", "--from", NEWER,
            "--searched", f"registry/registry-search/{LOT}-s01.html")
    assert run(env, "walker", "link", LOT, OLDER, "--found-by", "name_search", "--from", NEWER,
               "--searched", f"registry/registry-search/{LOT}-s01.html") == 0
    with pytest.raises(SystemExit, match="has not been read"):
        run(env, "walker", "end", LOT, "--reason", "before_1930", "--note", "too soon")


def test_validate_fails_on_a_price_key(env, capsys):
    walk(env)
    assert run(env, "anyone", "validate") == 0
    p = env["data"] / "deeds" / f"{NEWER}.json"
    d = json.loads(p.read_text())
    d["consideration"] = "$1"
    p.write_text(json.dumps(d, indent=2) + "\n")
    capsys.readouterr()
    assert run(env, "anyone", "validate") == 1
    assert "key 'consideration' is not in docs/DATA.md" in capsys.readouterr().out
    del d["consideration"]
    d["grantees_address"] = None
    p.write_text(json.dumps(d, indent=2) + "\n")
    assert run(env, "anyone", "validate") == 1
    c = chain(env)
    c["links"][0]["mortgage"] = "none"
    del d["grantees_address"]
    p.write_text(json.dumps(d, indent=2) + "\n")
    (env["data"] / "chains" / f"{LOT}.json").write_text(json.dumps(c, indent=2) + "\n")
    assert run(env, "anyone", "validate") == 1


def test_crops_check_cuts_every_crop_again(env, capsys):
    walk(env)
    assert run(env, "anyone", "crops", "--check") == 0
    crop = env["data"] / "deeds" / "crops" / f"{NEWER}-grantors-1-r1.png"
    crop.write_bytes(crop.read_bytes() + b"\0")
    assert run(env, "anyone", "crops", "--check") == 1
    assert run(env, "anyone", "crops") == 0  # writes the fresh cut
    assert run(env, "anyone", "crops", "--check") == 0
    (env["data"] / "deeds" / "crops" / "stray.png").write_bytes(b"x")
    assert run(env, "anyone", "crops", "--check") == 1
    (env["data"] / "deeds" / "crops" / "stray.png").unlink()
    shutil.rmtree(env["store"])
    capsys.readouterr()
    assert run(env, "anyone", "crops", "--check") == 0
    assert "skipped" in capsys.readouterr().out


def test_a_second_reading_replaces_the_first_reading_s_crops(env):
    walk(env)
    assert read(env, "reader2", OLDER, "1925-03-02", []) == 0
    d = json.loads((env["data"] / "deeds" / f"{OLDER}.json").read_text())
    assert d["reading"] == 2 and d["reader"] == "reader2"
    names = sorted(p.name for p in (env["data"] / "deeds" / "crops").glob(f"{OLDER}-*"))
    assert names and all(n.endswith("-r2.png") for n in names)
    assert run(env, "anyone", "crops", "--check") == 0


def test_the_committed_deed_and_chain_files_hold_only_listed_keys():
    ctx = tool.Ctx(data=tool.paths.DATA_DIR, store=Path("/nonexistent"), out=Path("/nonexistent"))
    assert tool.extra_keys(ctx) == []
    fixture = tool.Ctx(data=FIX / "data", store=Path("/nonexistent"), out=Path("/nonexistent"))
    assert tool.extra_keys(fixture) == []
