"""Check 4, as the spec words it: every owner has a source.

It builds every era on the fixture and fails if any owner shown, unit owners included, lacks a source with a
manifest entry naming an atlas sheet and plate, deed book and page, or city dataset and date. It checks
that each saved copy in the committed fixture store exists and matches its sha256. When the real source
store at the path in config/paths.json is present, it re-hashes the copies this tree's manifest lists there
the same way (it does not rebuild the real eras), and it prints which store it checked.
"""
import hashlib
import json
from pathlib import Path

import pytest

from landmap import paths
from landmap.build import eras, sources, today
from landmap.store import Store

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


def _manifest_entry(src: dict, rows: list[dict]) -> dict | None:
    for r in rows:
        if (r["url"], r["store_path"], r["dataset"], r["fetched_at"]) == \
                (src["url"], src["store_path"], src["dataset"], src["fetched_at"]):
            return r
    return None


def _shown_sources(era_dir: Path) -> list[str]:
    """Every source id behind an owner shown in the era: each lot owner's, and each condominium unit's."""
    lots = _load(era_dir / "lots.geojson")["features"]
    owners = _load(era_dir / "owners.json")
    srcs = _load(era_dir / "sources.json")
    out = []
    for f in lots:
        p = f["properties"]
        if p["shade"] == "owner":
            assert p["source"] and p["owner"] == p["owners"][0], p
            assert p["source"] in owners[p["owner"]]["sources"], p
            out.append(p["source"])
            for oid in p["owners"][1:]:  # docs/DATA.md: each other owner's source begins `<source>:`
                mine = [s for s in owners[oid]["sources"] if s.startswith(f"{p['source']}:")]
                assert mine, (oid, p["lot"])
                out.extend(mine)
        elif p["shade"] == "condo":
            out.append(p["source"])
            out.extend(u["source"] for u in srcs[p["source"]].get("units", []))
    return out


def test_every_owner_shown_has_a_source_with_a_manifest_entry(built):
    rows = sources.manifest_rows(DATA)
    era_list = _load(built / "eras.json")["eras"]
    kinds = set()
    checked = 0
    for e in era_list:
        d = built / "eras" / e["era"]
        if not d.is_dir():
            continue
        srcs = _load(d / "sources.json")
        for sid in _shown_sources(d):
            src = srcs[sid]
            row = _manifest_entry(src, rows)
            assert row is not None, f"{sid}: no manifest entry for {src['url']}"
            kinds.add(src["kind"])
            if src["kind"] == "atlas":
                assert src["sheet"] and src["plate"] and row["sheet"] == src["sheet"], sid
            elif src["kind"] == "city":
                assert isinstance(src["fiscal_year"], int) and src["fetched_at"], sid
            elif src["kind"] == "deed":
                assert src["book"] and src["page"] or src["certificate"], sid
            else:
                pytest.fail(f"{sid}: unknown source kind {src['kind']}")
            checked += 1
    assert {"atlas", "city"} <= kinds and checked > 10


def test_every_fixture_copy_exists_and_matches_its_sha256():
    rows = sources.manifest_rows(DATA)
    assert any(r.get("sheet") for r in rows) and any(not r.get("sheet") for r in rows)
    for r in rows:
        p = STORE / r["store_path"]
        assert p.is_file(), r["store_path"]
        body = p.read_bytes()
        assert hashlib.sha256(body).hexdigest() == r["sha256"] and len(body) == r["bytes"], r["store_path"]


def _real_store() -> Path:
    """The store at the path config/paths.json names (the environment override is for tests, not this)."""
    raw = _load(paths.CONFIG)["source_store"]
    p = Path(raw).expanduser()
    return p if p.is_absolute() else paths.ROOT / p


@pytest.mark.needs_store
def test_real_store_copies_match_their_sha256_when_present(capsys):
    root = _real_store()
    if not root.is_dir():
        with capsys.disabled():
            print(f"\ncheck 4: the real source store {root} is absent; checked the fixture store only")
        return
    # The local cache of the store; a copy evicted from it is in the bucket only and is not re-hashed here.
    r = Store(root=root, data_dir=paths.DATA_DIR).verify(local=True, ledger=False)
    with capsys.disabled():
        print(f"\ncheck 4: checked the real source store's local cache {root}: {r['checked']} cached copies listed in "
              f"{paths.DATA_DIR / 'manifest'}, {len(r['mismatches'])} mismatches, {len(r['not_cached'])} not cached; "
              f"and the fixture store")
    assert not r["mismatches"] and not r["missing"], r
