import hashlib
import json
import re

import pytest

from landmap import store as store_mod
from landmap.store import Store


class FakeFetcher:
    """Serves fixed bytes per URL and records the fake clock time of every request."""

    def __init__(self, clock, pages):
        self.clock = clock
        self.pages = pages
        self.calls = []

    def __call__(self, url):
        self.calls.append((url, self.clock.now))
        return self.pages[url], {}


class FakeClock:
    def __init__(self, start=1_800_000_000.0):
        self.now = start

    def time(self):
        return self.now

    def sleep(self, s):
        assert s >= 0
        self.now += s


@pytest.fixture
def env(tmp_path):
    clock = FakeClock()
    pages = {
        "https://example.org/a/parcels.geojson": b'{"type": "FeatureCollection", "features": []}',
        "https://example.org/b/rows.csv": b"gisid,owner_name\n1-1,X\n",
        "https://example.org/c/boundary.geojson": b"{}",
    }
    fetcher = FakeFetcher(clock, pages)
    s = Store(tmp_path / "store", tmp_path / "data", fetcher=fetcher, clock=clock.time, sleep=clock.sleep)
    return s, fetcher, clock, pages, tmp_path


def test_second_fetch_of_a_saved_url_makes_no_request(env):
    s, fetcher, clock, pages, _ = env
    url = "https://example.org/a/parcels.geojson"
    first = s.fetch(url, "city", "city-parcels-fy2026", "Parcels")
    second = s.fetch(url, "city", "city-parcels-fy2026", "Parcels")
    assert first.requested and not second.requested
    assert len(fetcher.calls) == 1
    assert second.path.read_bytes() == pages[url]
    # A fresh Store object (a later run) also finds it in the manifest.
    again = Store(s.root, s.data_dir, fetcher=fetcher, clock=clock.time, sleep=clock.sleep)
    assert not again.fetch(url, "city", "city-parcels-fy2026", "Parcels").requested
    assert again.requests == 0 and len(fetcher.calls) == 1


def test_row_records_sha256_fetch_time_and_store_path(env):
    s, _, clock, pages, _ = env
    url = "https://example.org/a/parcels.geojson"
    res = s.fetch(url, "city", "city-parcels-fy2026", "Parcels")
    rows = [json.loads(l) for l in (s.data_dir / "manifest" / "city.jsonl").read_text().splitlines()]
    assert len(rows) == 1
    row = rows[0]
    assert list(row) == list(store_mod.ROW_FIELDS)
    assert row["sha256"] == hashlib.sha256(pages[url]).hexdigest()
    assert row["bytes"] == len(pages[url])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", row["fetched_at"])
    assert row["fetched_at"] == store_mod._utc(clock.now)
    assert row["store_path"] == "city/city-parcels-fy2026/parcels.geojson"
    assert row["via"] == "curl" and row["sheet"] is None
    assert (s.root / row["store_path"]).read_bytes() == pages[url]
    assert res.row == row


def test_requests_are_at_least_five_seconds_apart(env):
    s, fetcher, _, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    times = [t for _, t in fetcher.calls]
    assert len(times) == 3
    assert all(b - a >= 5.0 for a, b in zip(times, times[1:]))


def test_pace_is_shared_through_the_store_lock(env):
    """Two Store objects on one store (two agents side by side) share one pace."""
    s, fetcher, clock, pages, tmp = env
    other = Store(s.root, tmp / "data2", fetcher=fetcher, clock=clock.time, sleep=clock.sleep)
    urls = list(pages)
    s.fetch(urls[0], "city", "city-x", "x")
    other.fetch(urls[1], "city", "city-x", "x")
    (_, t0), (_, t1) = fetcher.calls
    assert t1 - t0 >= 5.0


def test_copy_saved_from_another_tree_is_found_through_the_ledger(env):
    s, fetcher, clock, _, tmp = env
    url = "https://example.org/b/rows.csv"
    s.fetch(url, "city", "city-property-fy2026", "Property")
    other_tree = Store(s.root, tmp / "other-data", fetcher=fetcher, clock=clock.time, sleep=clock.sleep)
    res = other_tree.fetch(url, "city", "city-property-fy2026", "Property")
    assert not res.requested and len(fetcher.calls) == 1
    assert (tmp / "other-data" / "manifest" / "city.jsonl").read_text().count(url) == 1


def test_verify_finds_a_changed_copy(env):
    s, _, _, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    assert s.verify() == {"checked": 3, "mismatches": [], "missing": []}
    (s.root / "city/city-x/rows.csv").write_bytes(b"changed")
    r = s.verify()
    assert r["mismatches"] == ["city/city-x/rows.csv"]


def test_a_different_file_with_the_same_name_is_not_overwritten(tmp_path):
    clock = FakeClock()
    pages = {"https://a.org/x/data.csv": b"one", "https://b.org/y/data.csv": b"two"}
    f = FakeFetcher(clock, pages)
    s = Store(tmp_path / "store", tmp_path / "data", fetcher=f, clock=clock.time, sleep=clock.sleep)
    r1 = s.fetch("https://a.org/x/data.csv", "city", "city-x", "x")
    r2 = s.fetch("https://b.org/y/data.csv", "city", "city-x", "x")
    assert r1.path != r2.path
    assert r1.path.read_bytes() == b"one" and r2.path.read_bytes() == b"two"


def test_add_registers_a_chrome_copy(env):
    s, fetcher, _, _, tmp = env
    f = tmp / "download.jpg"
    f.write_bytes(b"\xff\xd8 sheet")
    url = "https://maps.example.org/sheet/7"
    res = s.add(f, url, "atlas-1873", "atlas-1873-hopkins", "Plate 7", sheet="1873-p07")
    assert res.row["via"] == "chrome" and res.row["sheet"] == "1873-p07"
    assert res.row["store_path"] == "atlas-1873/atlas-1873-hopkins/download.jpg"
    assert (s.root / res.row["store_path"]).read_bytes() == f.read_bytes()
    assert not s.fetch(url, "atlas-1873", "atlas-1873-hopkins", "Plate 7").requested
    assert fetcher.calls == []


def test_served_name_prefers_content_disposition():
    assert store_mod._served_name("https://x.org/api/rows.csv?a=1", {}) == "rows.csv"
    h = {"Content-Disposition": 'attachment; filename="Property_DB.csv"'}
    assert store_mod._served_name("https://x.org/api/rows.csv", h) == "Property_DB.csv"
