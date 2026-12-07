"""Every build module reads saved copies through Store.path, so a copy evicted from the local cache comes back
from the bucket: the fixture's copies are sent to an in-memory bucket and evicted from a copy of the fixture
cache, and the one build command then writes the same files as from the full cache.
"""
import shutil
from pathlib import Path

from landmap.build import __main__ as B
from landmap.gaps import sync
from landmap.store import Store

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"


def _files(d: Path) -> dict[str, bytes]:
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


def test_build_from_an_evicted_cache_restores_copies_from_the_bucket(tmp_path, memory_bucket):
    cache = tmp_path / "store"
    shutil.copytree(STORE, cache)
    s = Store(root=cache, data_dir=DATA)
    sent = s.upload()
    assert sent["sent"] and not sent["mismatches"]
    ev = s.evict()
    assert ev["evicted"] == len(sent["sent"]) + sent["already"] and not ev["kept_not_in_bucket"]
    assert not any((cache / k).is_file() for k in memory_bucket.objects)

    B.run(DATA, cache, tmp_path / "evicted", log=lambda *_: None)
    B.run(DATA, STORE, tmp_path / "full", log=lambda *_: None)

    assert memory_bucket.downloads, "the build read no evicted copy"
    for k in memory_bucket.downloads:
        assert (cache / k).read_bytes() == memory_bucket.objects[k]
    full, evicted = _files(tmp_path / "full"), _files(tmp_path / "evicted")
    assert full.keys() == evicted.keys()
    assert [f for f in full if full[f] != evicted[f]] == []


def test_gaps_sync_finds_an_evicted_neighborhoods_copy(tmp_path, memory_bucket):
    cache = tmp_path / "store"
    shutil.copytree(STORE, cache)
    s = Store(root=cache, data_dir=DATA)
    s.upload()
    s.evict()
    p = sync.neighborhoods_copy(DATA, cache)
    assert p is not None and p.is_file() and str(p.relative_to(cache)) in memory_bucket.downloads
