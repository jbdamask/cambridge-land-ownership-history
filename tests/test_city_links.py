"""Owner records of consecutive city eras linked by the deed the city cites (spec "Yearly city eras" items 4
and 5, acceptance 12 and 33), and one color for a linked owner (colors).

The fixture's today copy is copied and changed in a temp store so it holds every case acceptance 33 names:
a linked pair, a renaming on one deed, the same name on a new deed, and a row whose book and page names no deed.
Its FY2021 and GIS FY2015 copies are changed too for the 2014 cases (bead arm.43): a 2014 owner row linked to
2020 through the GIS FY2015 row for its map-lot, a renaming on that same deed, and a row whose GIS deed differs.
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
FY2015 = "city/city-property-fy2015/Cambridge_Property_Database_FY2015.csv"
GIS2015 = "city/city-property-fy2015/ASSESSING_PropertyDatabase_FY2015.csv"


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
# 2014 rows (GIS FY2015 PID: map-lot, the portal FY2015 row's Account Number), on the FY2021 copy too.
LINK14 = "20980"     # 254-100-41C: same name in 2014 and 2020, GIS 43148/ 500 and FY2021 43148/500
RENAMED14 = "20978"  # 254-100-41A: renamed in FY2021 on the GIS row's deed
DEED14 = "20979"     # 254-100-41B: same name, the GIS row cites another deed than FY2021's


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
    _edit(store / GIS2015, {DEED14: {"Book/Page": '="11111/ 1"'}})
    _edit(store / FY2021, {RENAMED14: {"Book/Page": "37646/004", "Owner_Name": "BURNS, VIRGINIA, TRUSTEE"},
                           DEED14: {"Book/Page": "22222/2"}})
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


def _pair(built, a: str, b: str) -> list[dict]:
    return [x for x in built["links"] if x["source"]["eras"] == [a, b]]


def _linked_pids(built, a: str = "2020", b: str = "today") -> set[str]:
    return {r["pid"] for x in _pair(built, a, b) for r in x["source"]["rows"]}


def test_links_join_only_consecutive_city_eras(built):
    assert {tuple(x["source"]["eras"]) for x in built["links"]} == {("2014", "2020"), ("2020", "today")}


def test_a_row_naming_the_same_owner_by_the_same_deed_links_the_two_years(built):
    pids = _linked_pids(built)
    assert {SAME, UNIT, SPACED} <= pids
    for x in _pair(built, "2020", "today"):
        a, b = x["owners"]
        assert built["owners"]["2020"][a]["name"] == built["owners"]["today"][b]["name"]


def test_a_renaming_a_new_deed_and_a_row_naming_no_deed_link_nothing(built):
    pids = _linked_pids(built)
    assert not {RENAMED, NEW_DEED, NO_DEED} & pids
    for pid in (NEW_DEED, NO_DEED):  # the same spelling in both years, unlinked
        name = _row(built["store"] / FY2021, pid)["Owner_Name"]
        assert name == _row(built["store"] / TODAY, pid)["Owner_Name"]
        assert f"2020:{name}" in built["owners"]["2020"] and f"today:{name}" in built["owners"]["today"]


def _account(store: Path, pid: str) -> dict:
    """The portal FY2015 row (whose owners the 2014 era shows) for the GIS FY2015 row `pid`, by map-lot."""
    ml = _row(store / GIS2015, pid)["Map/Lot"][2:-1]
    return next(r for r in _rows(store / FY2015)[1] if r["Account Number"] == ml)


def test_a_2014_owner_links_to_2020_by_the_deed_its_gis_row_cites(built):
    """Bead arm.43: the 2014 portal copy cites no deed; the GIS copy's row for the same map-lot does."""
    store = built["store"]
    links = _pair(built, "2014", "2020")
    assert _linked_pids(built, "2014", "2020") == {LINK14}
    (x,) = links
    (r,) = x["source"]["rows"]
    gis, later, portal = _row(store / GIS2015, LINK14), _row(store / FY2021, LINK14), _account(store, LINK14)
    name = portal["Owner Name"]
    assert x["owners"] == [f"2014:{name}", f"2020:{name}"] and later["Owner_Name"] == name
    # the link's sources: the 2014 owner row, the GIS FY2015 row and the 2020 row
    sa, sb = built["sources"]["2014"][r["sources"][0]], built["sources"]["2020"][r["sources"][1]]
    assert sa["pid"] == portal["Account Number"] and sa["name"] == name
    assert sb["pid"] == LINK14 and sb["name"] == name
    via = r["via"]
    assert via["era"] == "2014" and via["store_path"] == GIS2015 and via["pid"] == LINK14
    copy = x["source"]["deeds_copy"]
    assert copy["era"] == "2014" and copy["store_path"] == GIS2015 and copy["url"] and copy["title"]
    assert via["map_lot"] == portal["Account Number"] and via["book_page"] == gis["Book/Page"][2:-1].strip()
    assert "".join(via["book_page"].split()) == "".join(later["Book/Page"].split())
    assert r["book_page"] == later["Book/Page"]  # as the newer list writes it
    assert {"era": "2020", "source": r["sources"][1], "pid": LINK14, "book_page": r["book_page"], "via": via} \
        in sa["links"]
    assert {"era": "2014", "source": r["sources"][0], "pid": LINK14, "book_page": r["book_page"], "via": via} \
        in sb["links"]


def test_a_2014_renaming_on_the_same_deed_and_a_different_gis_deed_link_nothing(built):
    store = built["store"]
    pids = _linked_pids(built, "2014", "2020")
    assert not {RENAMED14, DEED14} & pids
    # renamed: the GIS row and the FY2021 row cite one deed, under two names
    gis, later = _row(store / GIS2015, RENAMED14), _row(store / FY2021, RENAMED14)
    assert "".join(gis["Book/Page"][2:-1].split()) == "".join(later["Book/Page"].split())
    assert _account(store, RENAMED14)["Owner Name"] != later["Owner_Name"]
    # another deed: one name in both lists, but the GIS row's deed is not the FY2021 row's
    gis, later = _row(store / GIS2015, DEED14), _row(store / FY2021, DEED14)
    name = _account(store, DEED14)["Owner Name"]
    assert name == later["Owner_Name"] and f"2014:{name}" in built["owners"]["2014"]
    assert "".join(gis["Book/Page"][2:-1].split()) != "".join(later["Book/Page"].split())
    # the only 2014 source records carrying a link are those the 2020 records link back to
    linked14 = {s["id"] for s in built["sources"]["2014"].values() if s.get("links")}
    assert linked14 == {lk["source"] for s in built["sources"]["2020"].values() for lk in s.get("links", [])
                        if lk["era"] == "2014"} and len(linked14) == 1


def test_each_link_names_both_city_rows_and_the_deed_they_cite(built):
    assert built["links"]
    for x in _pair(built, "2020", "today"):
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
