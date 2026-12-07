"""The local server's /store/ route reads saved copies through Store.path: a copy evicted from the local cache
is restored from the bucket and served with the same bytes, and a store_path no manifest or ledger row lists is
not found, even when a file sits at that path in the cache.
"""
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from landmap import serve
from landmap.store import Store

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"


@pytest.fixture
def evicted(tmp_path, memory_bucket):
    """A copy of the fixture cache whose every listed copy is in memory_bucket and evicted from the cache."""
    cache = tmp_path / "store"
    shutil.copytree(STORE, cache)
    s = Store(root=cache, data_dir=DATA)
    s.upload()
    ev = s.evict()
    assert ev["evicted"] and not ev["kept_not_in_bucket"]
    return cache


def _serve(cache: Path):
    server = serve.make_server(0, serve.WEB_DIR, FIX, cache, data=DATA)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def _get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as err:
        return err.code, b""


def test_an_evicted_copy_is_served_from_the_bucket(evicted, memory_bucket):
    row = Store(root=evicted, data_dir=DATA).rows()[0]
    key = row["store_path"]
    assert not (evicted / key).is_file()
    server, base = _serve(evicted)
    try:
        status, body = _get(base + "store/" + key)
        assert status == 200
        assert body == memory_bucket.objects[key] == (STORE / key).read_bytes()
        assert memory_bucket.downloads == [key]
        assert (evicted / key).read_bytes() == body  # restored into the cache
        assert _get(base + "store/" + key) == (200, body)
        assert memory_bucket.downloads == [key]  # the second request reads the cache
    finally:
        server.shutdown()
        server.server_close()


def test_a_store_path_no_row_lists_is_not_found(evicted, memory_bucket):
    unlisted = evicted / "city" / "not-listed" / "stray.txt"
    unlisted.parent.mkdir(parents=True)
    unlisted.write_text("in the cache but in no manifest or ledger row")
    server, base = _serve(evicted)
    try:
        assert _get(base + "store/city/not-listed/stray.txt")[0] == 404
        assert _get(base + "store/city/never/saved.geojson")[0] == 404
        assert _get(base + "store/%2e%2e/%2e%2e/config/paths.json")[0] == 404
        assert memory_bucket.downloads == []
    finally:
        server.shutdown()
        server.server_close()


def test_a_ledger_row_is_served_too(tmp_path, memory_bucket):
    """A copy saved from another tree is listed only in the cache's ledger, not in this tree's manifests."""
    cache = tmp_path / "store"
    cache.mkdir()
    src = tmp_path / "page.html"
    src.write_text("<p>a saved page</p>")
    data = tmp_path / "data"
    s = Store(root=cache, data_dir=data)
    res = s.add(src, "https://example.org/page", "other", dataset="other-pages", title="A page")
    shutil.rmtree(data)  # this tree's manifest is gone; the ledger keeps the row
    (cache / res.row["store_path"]).unlink()
    server = serve.make_server(0, serve.WEB_DIR, FIX, cache, data=data)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert _get(f"http://127.0.0.1:{server.server_address[1]}/store/" + res.row["store_path"]) == (
            200, src.read_bytes())
    finally:
        server.shutdown()
        server.server_close()
