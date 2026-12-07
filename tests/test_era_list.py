"""The era list, build/eras.json (spec "Eras", acceptance 4; docs/DATA.md "eras.json").

Built from the fixture: its atlas editions, its deed eras (tests/fixtures/data/deeds/eras.json), its past
city eras (tests/fixtures/data/city/eras.json) and the today era. Every era id, year and date the test
expects is read from those files, never written here.
"""
import json
import shutil
from pathlib import Path

import pytest

from landmap import paths
from landmap.build import eras, today

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"
KEYS = {"era", "year", "kind", "label", "dataset", "title", "as_of", "fiscal_year"}


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _editions(data: Path = DATA):
    return _load(data / "atlas" / "editions.json")["editions"]


def _deeds(data: Path = DATA):
    return _load(data / "deeds" / "eras.json")


def _city(data: Path = DATA):
    return _load(data / "city" / "eras.json")["eras"]


@pytest.fixture(scope="module")
def listed(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    today.build(DATA, STORE, out)
    eras.build(DATA, STORE, out)
    return _load(out / "eras.json")["eras"]


def test_the_fixture_lists_atlas_deed_and_city_eras_then_today_in_year_order(listed):
    want = sorted([(ed["year"], ed["era"], "atlas") for ed in _editions()]
                  + [(e["year"], e["era"], "deed") for e in _deeds()["eras"]]
                  + [(e["year"], e["era"], "city") for e in _city()])
    assert len(_deeds()["eras"]) == 2 and len(_city()) == 2 and len(_editions()) >= 2
    assert [(e["year"], e["era"], e["kind"]) for e in listed[:-1]] == want
    assert [e["year"] for e in listed] == sorted(e["year"] for e in listed)
    assert len({e["era"] for e in listed}) == len(listed)
    last = listed[-1]
    assert last["era"] == today.ERA and last["kind"] == "city" and last["label"]
    assert last["year"] > max(y for y, _, _ in want)


def test_each_era_carries_kind_label_dataset_title_as_of_and_fiscal_year(listed):
    by_era = {e["era"]: e for e in listed}
    for e in listed:
        assert set(e) == KEYS, e
        assert e["kind"] in ("atlas", "deed", "city") and e["label"] and e["dataset"] and e["title"], e
    for ed in _editions():
        e = by_era[ed["era"]]
        assert (e["kind"], e["dataset"], e["title"], e["label"]) == ("atlas", ed["dataset"], ed["title"], str(ed["year"]))
        assert e["as_of"] is None and e["fiscal_year"] is None
    for d in _deeds()["eras"]:
        e = by_era[d["era"]]
        assert (e["kind"], e["year"], e["as_of"], e["label"]) == ("deed", d["year"], d["as_of"], str(d["year"]))
        assert e["dataset"] == eras.DEED_DATASET and e["title"] == _deeds()["note"] and e["fiscal_year"] is None
    for c in _city():
        e = by_era[c["era"]]
        assert (e["kind"], e["year"], e["as_of"], e["fiscal_year"]) == ("city", c["year"], c["as_of"], c["fiscal_year"])
        assert e["dataset"] == c["property"]["dataset"]
    last = listed[-1]
    assert last["fiscal_year"] == last["year"] and last["dataset"].endswith(f"fy{last['year']}")


def test_an_absent_file_adds_no_eras(tmp_path):
    d = tmp_path / "data"
    shutil.copytree(DATA, d)
    (d / "deeds" / "eras.json").unlink()
    no_deeds = eras.era_list(d)
    assert {e["kind"] for e in no_deeds} == {"atlas", "city"}
    assert [e["era"] for e in no_deeds if e["kind"] == "city"] == [c["era"] for c in _city()] + [today.ERA]
    (d / "city" / "eras.json").unlink()
    neither = eras.era_list(d)
    assert [e["era"] for e in neither] == sorted(ed["era"] for ed in _editions()) + [today.ERA]


def test_the_list_follows_the_files_not_the_code(tmp_path):
    """An era added to a data file appears in the list in its year's place, with that file's values."""
    d = tmp_path / "data"
    shutil.copytree(DATA, d)
    deeds = _deeds(d)
    first = min(e["year"] for e in deeds["eras"])
    added = {"era": str(first + 5), "year": first + 5, "as_of": f"{first + 5}-01-01"}
    deeds["eras"].append(added)
    (d / "deeds" / "eras.json").write_text(json.dumps(deeds), encoding="utf-8")
    listed = eras.era_list(d)
    years = [e["year"] for e in listed]
    assert years == sorted(years)
    e = next(e for e in listed if e["era"] == added["era"])
    assert e["kind"] == "deed" and e["as_of"] == added["as_of"]


def test_the_deed_eras_in_data_are_each_dated_1_january_of_their_year():
    deeds = _deeds(paths.DATA_DIR)
    assert deeds["note"]
    for e in deeds["eras"]:
        assert e["era"] == str(e["year"]) and e["as_of"] == f"{e['year']}-01-01", e
    years = [e["year"] for e in deeds["eras"]]
    assert years == sorted(years) and len(set(years)) == len(years)
    atlas = [ed["year"] for ed in _editions(paths.DATA_DIR)]
    assert min(years) > max(atlas), "the deed eras follow the last atlas edition"
