"""Owner records of consecutive city eras linked by the deed the city cites (spec "Yearly city eras" items 4
and 5, acceptance 12 and 33), and one color for a linked owner (colors).

The fixture's today copy is copied and changed in a temp store so it holds every case acceptance 33 names:
a linked pair, a renaming on one deed, the same name on a new deed, and a row whose book and page names no deed.
"""
import csv
import json
import shutil
from pathlib import Path

import pytest

from landmap.build import city_eras, city_links, colors, today

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
TODAY = "city/city-property-fy2027/ASSESSING_PropertyDatabase_FY2027.csv"
FY2021 = "city/city-property-fy2021/Cambridge_Property_Database_FY2021.csv"


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _rows(p: Path) -> tuple[list[str], list[dict]]:
    with open(p, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        return list(rd.fieldnames), list(rd)


def _edit(p: Path, changes: dict[str, dict]) -> None:
    """Change cells of the rows whose PID is a key of `changes`."""
    head, rows = _rows(p)
    for r in rows:
        r.update(changes.get(r["PID"], {}))
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=head)
        w.writeheader()
        w.writerows(rows)


def _row(p: Path, pid: str) -> dict:
    return next(r for r in _rows(p)[1] if r["PID"] == pid)


# Fixture rows (PID: lot) used below, all on both the FY2021 and the FY2027 copies.
SAME = "13186"       # 168-58: same name, same deed in both years
UNIT = "13170"       # 168-38 unit 2: same name, same deed, a condominium unit
RENAMED = "13187"    # 168-59: renamed here on the same deed
NEW_DEED = "13189"   # 168-64: same name, new deed here
SPACED = "13177"     # 168-47: same deed, written with spaces here
NO_DEED = "13154"    # 168-20: same name, book and page "/" in both


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    store = tmp_path_factory.mktemp("store")
    shutil.copytree(STORE, store, dirs_exist_ok=True)
    p = store / TODAY
    old = {pid: _row(p, pid) for pid in (RENAMED, NEW_DEED, SPACED)}
    book, page = old[SPACED]["BookPage"].split("/")
    _edit(p, {RENAMED: {"Owner_Name": old[RENAMED]["Owner_Name"] + " TRUST"},
              NEW_DEED: {"BookPage": "99999/1"},
              SPACED: {"BookPage": f"{book}/  {page}"}})
    out = tmp_path_factory.mktemp("build")
    today.build(DATA, store, out)
    city_eras.build(DATA, store, out)
    eras = [{"era": e["era"], "kind": "city"} for e in _load(DATA / "city" / "eras.json")["eras"]]
    today._write_json(out / "eras.json", {"eras": eras + [{"era": "today", "kind": "city"}]})
    city_links.build(DATA, store, out)
    return {"out": out, "store": store,
            "links": [x for x in _load(out / "links.json")["links"] if x["id"].startswith("city:")],
            "sources": {e: _load(out / "eras" / e / "sources.json") for e in ("2014", "2020", "today")},
            "owners": {e: _load(out / "eras" / e / "owners.json") for e in ("2014", "2020", "today")}}


def _linked_pids(built) -> set[str]:
    return {r["pid"] for x in built["links"] for r in x["source"]["rows"]}


def test_a_row_naming_the_same_owner_by_the_same_deed_links_the_two_years(built):
    pids = _linked_pids(built)
    assert {SAME, UNIT, SPACED} <= pids
    for x in built["links"]:
        a, b = x["owners"]
        assert x["source"]["eras"] == ["2020", "today"]
        assert built["owners"]["2020"][a]["name"] == built["owners"]["today"][b]["name"]


def test_a_renaming_a_new_deed_and_a_row_naming_no_deed_link_nothing(built):
    pids = _linked_pids(built)
    assert not {RENAMED, NEW_DEED, NO_DEED} & pids
    for pid in (NEW_DEED, NO_DEED):  # the same spelling in both years, unlinked
        name = _row(built["store"] / FY2021, pid)["Owner_Name"]
        assert name == _row(built["store"] / TODAY, pid)["Owner_Name"]
        assert f"2020:{name}" in built["owners"]["2020"] and f"today:{name}" in built["owners"]["today"]


def test_the_2014_copy_cites_no_deed_so_2014_links_to_nothing(built):
    assert not [x for x in built["links"] if "2014" in x["source"]["eras"]]
    assert not [s for s in built["sources"]["2014"].values() if s.get("links")]


def test_each_link_names_both_city_rows_and_the_deed_they_cite(built):
    assert built["links"]
    for x in built["links"]:
        assert x["source"]["kind"] == "city" and x["note"]
        for r in x["source"]["rows"]:
            sa, sb = (built["sources"][e][sid] for e, sid in zip(x["source"]["eras"], r["sources"]))
            assert sa["name"] == built["owners"]["2020"][x["owners"][0]]["name"]
            assert sb["name"] == built["owners"]["today"][x["owners"][1]]["name"]
            row_a, row_b = _row(built["store"] / FY2021, r["pid"]), _row(built["store"] / TODAY, r["pid"])
            assert "".join(row_a["Book/Page"].split()) == "".join(row_b["BookPage"].split())
            assert r["book_page"] == row_b["BookPage"].strip()  # as the newer list writes it
            # the owner card reads the link from each row's source record
            assert {"era": "today", "source": r["sources"][1], "pid": r["pid"], "book_page": r["book_page"]} \
                in sa["links"]
            assert {"era": "2020", "source": r["sources"][0], "pid": r["pid"], "book_page": r["book_page"]} \
                in sb["links"]


def test_no_two_eras_share_an_owner_without_a_link(built):
    """Acceptance 12: records are joined across eras only by a link with its source, never by spelling."""
    recs = [o for e in built["owners"].values() for o in e]
    group = colors.groups(recs, built["links"])
    joined = {}
    for o in recs:
        joined.setdefault(group[o], []).append(o)
    linked = {frozenset(x["owners"]) for x in built["links"] if x["source"]["rows"]}
    for members in joined.values():
        if len(members) > 1:
            assert len(members) == 2 and frozenset(members) in linked, members


def test_a_linked_owner_keeps_one_color_and_the_biggest_owners_have_their_own():
    owners = {"a": {}, "b": {}, "c": {}, "d": {}}
    near = {"c": {"d"}, "d": {"c"}}
    got = colors.assign(owners, near, 6, {"a": 9.0, "b": 5.0, "c": 1.0, "d": 1.0}, {}, distinct=2)
    assert got["a"] == 0 and got["b"] == 1
    assert {got["c"], got["d"]}.isdisjoint({0, 1}) and got["c"] != got["d"]
    # records joined by a link are one owner: one color
    g = colors.groups(["2020:X", "today:X", "today:Y"], [{"owners": ["2020:X", "today:X"]}])
    assert g["2020:X"] == g["today:X"] != g["today:Y"]
    # a record keeps its linked owner's index only where its neighbors allow
    mine = {"today:X": 3, "today:Z": 3}
    assert colors.repair(mine, {"today:X": {"today:Z"}, "today:Z": {"today:X"}}, 6) == ["today:X"]
    assert mine["today:X"] != mine["today:Z"]
