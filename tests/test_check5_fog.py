"""Check 5: fog is explained. Every lot and every piece of ground under fog, in every era built from the
fixture, has a note listing the sources searched for it and what each showed.

The gap log side of check 5 (an open row in data/gaps/gaps.jsonl per fog note) is checked by
`landmap.gaps check` and its own test.
"""
import json
import re
from pathlib import Path

import pytest

from landmap.build import eras, today

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    today.build(DATA, STORE, out)
    eras.build(DATA, STORE, out)
    return out


def _eras(built):
    for e in _load(built / "eras.json")["eras"]:
        d = built / "eras" / e["era"]
        if d.is_dir():
            yield e, _load(d / "lots.geojson")["features"], _load(d / "notes.json")


def test_every_fog_lot_and_fog_ground_has_a_note_listing_the_sources_searched(built):
    fog = {"lot": 0, "ground": 0}
    for e, feats, notes in _eras(built):
        for f in feats:
            p = f["properties"]
            if p["shade"] != "fog":
                continue
            fog[p["kind"]] += 1
            note = notes.get(p["note"])
            assert note is not None, (e["era"], p)
            assert note["id"] == p["note"] and note["era"] == e["era"] and note["text"].strip()
            if p["kind"] == "lot":
                assert p["note"] == f"{e['era']}:{p['lot']}"
            else:
                assert re.fullmatch(re.escape(e["era"]) + r":ground-\d{4,}", p["note"]), p["note"]
            assert note["searched"], p["note"]
            for s in note["searched"]:
                assert s["dataset"] and s["url"] and s["title"], (p["note"], s)
                if e["kind"] == "deed":
                    assert s.get("deed") or s.get("query"), (p["note"], s)
            assert note["reason"], p["note"]
            assert all(s["result"].strip() for s in note["searched"]), p["note"]
    assert fog["lot"] >= 2 and fog["ground"] >= 2, "the fixture holds fog lots and fog ground"


def test_every_note_belongs_to_fog_a_condominium_with_no_units_or_a_unit_with_no_owner_named(built):
    for e, feats, notes in _eras(built):
        used = {f["properties"]["note"] for f in feats if f["properties"]["note"]}
        srcs = _load(built / "eras" / e["era"] / "sources.json")
        used |= {u["note"] for f in feats if f["properties"]["shade"] == "condo"
                 for u in srcs[f["properties"]["source"]]["units"] if u["note"]}
        assert set(notes) == used, e["era"]


def test_a_fog_lot_on_an_atlas_sheet_names_its_sheet(built):
    trans = {}
    for p in sorted((DATA / "transcription").glob("*/lots.geojson")):
        for f in _load(p)["features"]:
            trans[(p.parent.name, f["properties"].get("lot") or f["properties"]["id"])] = f["properties"]
    named = 0
    for e, feats, notes in _eras(built):
        if e["kind"] != "atlas":
            continue
        for f in feats:
            p = f["properties"]
            if p["kind"] == "lot" and p["shade"] == "fog":
                assert [s["sheet"] for s in notes[p["note"]]["searched"]] == [trans[(e["era"], p["lot"])]["sheet"]]
                named += 1
    assert named >= 1
