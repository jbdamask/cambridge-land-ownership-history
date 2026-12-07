import base64
import hashlib
import json
import os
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


class FakeBucket:
    """The S3 bucket, in memory. Records every call; puts can be made to fail."""

    def __init__(self):
        self.objects = {}
        self.calls = []
        self.fail_puts = False

    def head(self, key):
        self.calls.append(("head", key))
        if key not in self.objects:
            return None
        body = self.objects[key]
        return {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}

    def put(self, key, path, sha256):
        self.calls.append(("put", key))
        if self.fail_puts:
            raise ConnectionError("network down")
        body = path.read_bytes()
        assert hashlib.sha256(body).hexdigest() == sha256  # S3 refuses a wrong checksum
        self.objects[key] = body

    def download(self, key, dest):
        self.calls.append(("download", key))
        dest.write_bytes(self.objects[key])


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
    s = Store(tmp_path / "store", tmp_path / "data", fetcher=fetcher, clock=clock.time, sleep=clock.sleep,
              bucket=FakeBucket())
    return s, fetcher, clock, pages, tmp_path


def _twin(s, data_dir, fetcher, clock):
    """Another Store on the same cache and bucket: a later run, or an agent in another tree."""
    return Store(s.root, data_dir, fetcher=fetcher, clock=clock.time, sleep=clock.sleep, bucket=s.bucket)


def test_second_fetch_of_a_saved_url_makes_no_request(env):
    s, fetcher, clock, pages, _ = env
    url = "https://example.org/a/parcels.geojson"
    first = s.fetch(url, "city", "city-parcels-fy2026", "Parcels")
    second = s.fetch(url, "city", "city-parcels-fy2026", "Parcels")
    assert first.requested and not second.requested
    assert len(fetcher.calls) == 1
    assert second.path.read_bytes() == pages[url]
    # A fresh Store object (a later run) also finds it in the manifest.
    again = _twin(s, s.data_dir, fetcher, clock)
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
    other = _twin(s, tmp / "data2", fetcher, clock)
    urls = list(pages)
    s.fetch(urls[0], "city", "city-x", "x")
    other.fetch(urls[1], "city", "city-x", "x")
    (_, t0), (_, t1) = fetcher.calls
    assert t1 - t0 >= 5.0


def test_copy_saved_from_another_tree_is_found_through_the_ledger(env):
    s, fetcher, clock, _, tmp = env
    url = "https://example.org/b/rows.csv"
    s.fetch(url, "city", "city-property-fy2026", "Property")
    other_tree = _twin(s, tmp / "other-data", fetcher, clock)
    res = other_tree.fetch(url, "city", "city-property-fy2026", "Property")
    assert not res.requested and len(fetcher.calls) == 1
    assert (tmp / "other-data" / "manifest" / "city.jsonl").read_text().count(url) == 1


def test_verify_local_finds_a_changed_cached_copy(env):
    s, _, _, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    assert s.verify(local=True) == {"checked": 3, "mismatches": [], "missing": [], "not_cached": []}
    (s.root / "city/city-x/rows.csv").write_bytes(b"changed")
    r = s.verify(local=True)
    assert r["mismatches"] == ["city/city-x/rows.csv"]


def test_verify_local_lists_an_evicted_copy_as_not_cached(env):
    s, _, _, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    (s.root / "city/city-x/rows.csv").unlink()
    r = s.verify(local=True)
    assert r["checked"] == 2 and r["missing"] == [] and r["not_cached"] == ["city/city-x/rows.csv"]


def test_verify_without_the_ledger_checks_this_trees_manifest_only(env):
    s, fetcher, clock, pages, tmp = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    other_tree = _twin(s, tmp / "other-data", fetcher, clock)
    assert other_tree.verify(local=True, ledger=False)["checked"] == 0
    assert other_tree.verify(local=True)["checked"] == 3


def test_a_cached_copy_is_served_as_it_is_without_the_bucket(env):
    s, _, _, _, _ = env
    s.fetch("https://example.org/b/rows.csv", "city", "city-x", "x")
    (s.root / "city/city-x/rows.csv").write_bytes(b"edited by a test")
    s.bucket.calls.clear()
    assert s.get("https://example.org/b/rows.csv").read_bytes() == b"edited by a test"
    assert s.bucket.calls == []


# ---- the bucket ---------------------------------------------------------------
def test_a_fetch_is_uploaded_with_its_sha256(env):
    s, _, _, pages, _ = env
    url = "https://example.org/a/parcels.geojson"
    res = s.fetch(url, "city", "city-parcels-fy2026", "Parcels")
    assert s.bucket.objects[res.row["store_path"]] == pages[url]
    assert s.verify() == {"checked": 1, "mismatches": [], "missing": []}


def test_verify_checks_the_bucket_and_finds_missing_and_changed_objects(env):
    s, _, _, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    del s.bucket.objects["city/city-x/boundary.geojson"]
    s.bucket.objects["city/city-x/rows.csv"] = b"changed"
    r = s.verify()
    assert r["missing"] == ["city/city-x/boundary.geojson"]
    assert r["mismatches"] == ["city/city-x/rows.csv"]
    assert not any(c[0] == "download" for c in s.bucket.calls)  # HEAD only unless asked


def test_verify_download_rehashes_the_bucket_bytes(env, monkeypatch):
    s, _, _, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    assert s.verify(download=True)["mismatches"] == []
    assert sum(c[0] == "download" for c in s.bucket.calls) == 3
    # An object whose stored sha256 claim is right but whose bytes are not is caught only by download.
    real_head = s.bucket.head
    monkeypatch.setattr(s.bucket, "head", lambda k: {**real_head(k), "sha256": hashlib.sha256(pages["https://example.org/b/rows.csv"]).hexdigest()} if k.endswith("rows.csv") else real_head(k))
    s.bucket.objects["city/city-x/rows.csv"] = b"X" * len(pages["https://example.org/b/rows.csv"])
    assert s.verify()["mismatches"] == []
    assert s.verify(download=True)["mismatches"] == ["city/city-x/rows.csv"]


def test_evict_all_then_get_restores_from_the_bucket_with_no_request_to_the_site(env):
    s, fetcher, clock, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    r = s.evict()
    assert r["evicted"] == 3 and r["bytes"] == sum(len(b) for b in pages.values())
    assert r["kept_not_in_bucket"] == []
    assert not (s.root / "city/city-x/rows.csv").exists()
    assert (s.root / store_mod.LEDGER_NAME).is_file()  # the ledger is never evicted
    p = s.get("https://example.org/b/rows.csv")
    assert p.read_bytes() == pages["https://example.org/b/rows.csv"]
    assert hashlib.sha256(p.read_bytes()).hexdigest() == s.lookup("https://example.org/b/rows.csv")["sha256"]
    # fetch() of an evicted copy also restores it from the bucket, never from the site.
    res = _twin(s, s.data_dir, fetcher, clock).fetch("https://example.org/a/parcels.geojson", "city", "city-x", "x")
    assert not res.requested and res.path.read_bytes() == pages["https://example.org/a/parcels.geojson"]
    assert len(fetcher.calls) == 3


def test_evict_keeps_a_copy_the_bucket_lacks(env):
    s, _, _, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    del s.bucket.objects["city/city-x/rows.csv"]
    s.bucket.objects["city/city-x/boundary.geojson"] = b"other bytes"
    r = s.evict()
    assert r["evicted"] == 1
    assert sorted(r["kept_not_in_bucket"]) == ["city/city-x/boundary.geojson", "city/city-x/rows.csv"]
    assert (s.root / "city/city-x/rows.csv").is_file()


def test_evict_older_than_keeps_recently_used_copies(env):
    s, _, clock, pages, _ = env
    for url in pages:
        s.fetch(url, "city", "city-x", "x")
    for p in (s.root / "city/city-x").iterdir():
        os.utime(p, (clock.now - 30 * 86400, clock.now - 30 * 86400))
    s.get("https://example.org/b/rows.csv")  # used now
    r = s.evict(older_than_days=7)
    assert r["evicted"] == 2
    assert (s.root / "city/city-x/rows.csv").is_file()


def test_a_failed_upload_keeps_the_row_raises_and_upload_sends_it_later(env):
    s, fetcher, _, pages, _ = env
    url = "https://example.org/b/rows.csv"
    s.bucket.fail_puts = True
    with pytest.raises(store_mod.StoreError, match="landmap.store upload"):
        s.fetch(url, "city", "city-x", "x")
    assert s.lookup(url) is not None  # recorded, so the site is never asked again
    assert s.verify()["missing"] == ["city/city-x/rows.csv"]
    assert s.evict()["kept_not_in_bucket"] == ["city/city-x/rows.csv"]
    assert not s.fetch(url, "city", "city-x", "x").requested and len(fetcher.calls) == 1
    s.bucket.fail_puts = False
    r = s.upload()
    assert r["sent"] == ["city/city-x/rows.csv"] and r["bytes"] == len(pages[url])
    assert s.verify() == {"checked": 1, "mismatches": [], "missing": []}
    assert s.upload()["sent"] == [] and s.upload()["already"] == 1


def test_upload_sends_ledger_rows_and_skips_a_changed_cached_copy(env):
    """Copies saved by an older store (cache only, listed in the ledger) are sent; a copy whose
    bytes no longer match its row is not."""
    s, fetcher, clock, pages, tmp = env
    s.bucket.fail_puts = True
    for url in pages:
        with pytest.raises(store_mod.StoreError):
            s.fetch(url, "city", "city-x", "x")
    s.bucket.fail_puts = False
    (s.root / "city/city-x/boundary.geojson").write_bytes(b"{ }")
    other_tree = _twin(s, tmp / "other-data", fetcher, clock)  # sees them only through the ledger
    r = other_tree.upload()
    assert sorted(r["sent"]) == ["city/city-x/parcels.geojson", "city/city-x/rows.csv"]
    assert r["mismatches"] == ["city/city-x/boundary.geojson"]


def test_get_of_a_copy_in_neither_place_fails_without_asking_the_site(env):
    s, fetcher, _, _, _ = env
    url = "https://example.org/b/rows.csv"
    s.fetch(url, "city", "city-x", "x")
    (s.root / "city/city-x/rows.csv").unlink()
    del s.bucket.objects["city/city-x/rows.csv"]
    with pytest.raises(store_mod.StoreError, match="neither"):
        s.get(url)
    assert len(fetcher.calls) == 1


def test_s3_bucket_sends_the_sha256_for_s3_to_check_and_reads_it_back(tmp_path):
    calls = {}

    class Client:
        def put_object(self, **kw):
            calls["put"] = {k: v for k, v in kw.items() if k != "Body"}

        def head_object(self, **kw):
            return {"ContentLength": 3, "ChecksumSHA256": calls["put"]["ChecksumSHA256"]}

    f = tmp_path / "x.csv"
    f.write_bytes(b"abc")
    sha = hashlib.sha256(b"abc").hexdigest()
    b = store_mod.S3Bucket("bucket-name", "us-east-1", "sandbox")
    b._client = Client()
    b.put("city/x.csv", f, sha)
    assert calls["put"]["ChecksumSHA256"] == base64.b64encode(bytes.fromhex(sha)).decode()
    assert calls["put"]["Metadata"] == {"sha256": sha}
    assert calls["put"]["Key"] == "city/x.csv" and calls["put"]["Bucket"] == "bucket-name"
    assert b.head("city/x.csv") == {"bytes": 3, "sha256": sha}


def test_store_reads_the_bucket_from_config():
    cfg = store_mod.paths.source_bucket()
    assert cfg["bucket"] and cfg["region"] and cfg["profile"]


def test_a_different_file_with_the_same_name_is_not_overwritten(tmp_path):
    clock = FakeClock()
    pages = {"https://a.org/x/data.csv": b"one", "https://b.org/y/data.csv": b"two"}
    f = FakeFetcher(clock, pages)
    s = Store(tmp_path / "store", tmp_path / "data", fetcher=f, clock=clock.time, sleep=clock.sleep,
              bucket=FakeBucket())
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
