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


def test_registry_copies_are_named_and_looked_up_by_what_they_hold(env):
    """docs/DATA.md "Source store": a registry page image at registry/<dataset>/<deed id>/p<nn>.<ext>, a search
    page at registry/registry-search/<lot>-s<nn>.html, both found by deed and page or by query, never by the
    site's session URL."""
    s, fetcher, _, _, tmp = env
    img, page = tmp / "ViewImage.png", tmp / "results.html"
    img.write_bytes(b"\x89PNG page one")
    page.write_bytes(b"<html>one</html>")
    session = "https://registry.example.org/session/ViewImage"  # the same session URL for every page
    r = s.add(img, session, "registry-14-1038", "registry-recorded", "Book 70029 Page 124",
              deed="rec-70029-124", image_page=1)
    assert r.row["store_path"] == "registry/registry-recorded/rec-70029-124/p01.png"
    assert (r.row["deed"], r.row["image_page"], r.row["query"]) == ("rec-70029-124", 1, None)
    q = {"Search Type": "Name Search", "Last Name": "Example", "Party Type": "Grantee"}
    r2 = s.add(page, session, "registry-14-1038", "registry-search", "Name Search", query=q)
    assert r2.row["store_path"] == "registry/registry-search/14-1038-s01.html"
    page.write_bytes(b"<html>two</html>")
    r3 = s.add(page, session, "registry-14-1038", "registry-search", "Name Search", query=q | {"Last Name": "Other"})
    assert r3.row["store_path"] == "registry/registry-search/14-1038-s02.html"
    with pytest.raises(ValueError, match="already saved: rec-70029-124 image page 1"):
        s.add(img, session + "?2", "registry-14-1038", "registry-recorded", "again", deed="rec-70029-124",
              image_page=1)
    with pytest.raises(ValueError, match="already saved: the search"):
        s.add(page, session, "registry-14-1038", "registry-search", "again", query=q)
    with pytest.raises(ValueError, match="belong in dataset registry-registered"):
        s.add(img, session, "registry-14-1038", "registry-recorded", "cert", deed="cert-123", image_page=1)
    with pytest.raises(ValueError, match="group registry-<today's lot id>"):
        s.add(img, session, "city", "registry-recorded", "x", deed="rec-1-2", image_page=1)
    assert s.lookup_registry(deed="rec-70029-124", image_page=1)["store_path"] == r.row["store_path"]
    assert s.lookup_registry(deed="rec-70029-124", image_page=2) is None
    assert s.lookup_registry(query=q)["store_path"] == r2.row["store_path"]
    lines = (s.data_dir / "manifest" / "registry-14-1038.jsonl").read_text().splitlines()
    assert [json.loads(x)["deed"] for x in lines] == ["rec-70029-124", None, None]
    assert fetcher.calls == []


def test_rows_other_than_registry_rows_keep_their_fields(env):
    s, _, _, _, _ = env
    s.fetch("https://example.org/b/rows.csv", "city", "city-x", "rows")
    row = json.loads((s.data_dir / "manifest" / "city.jsonl").read_text().splitlines()[0])
    assert tuple(row) == store_mod.ROW_FIELDS


def test_where_finds_a_registry_copy_by_deed_and_page(env, monkeypatch, capsys):
    s, _, _, _, tmp = env
    img = tmp / "p.png"
    img.write_bytes(b"page")
    s.add(img, "https://registry.example.org/s", "registry-1-2", "registry-registered", "cert", deed="cert-9",
          image_page=1)
    monkeypatch.setattr(store_mod.paths, "source_store", lambda: s.root)
    monkeypatch.setattr(store_mod.paths, "DATA_DIR", s.data_dir)
    assert store_mod.main(["where", "--deed", "cert-9", "--image-page", "1"]) == 0
    assert capsys.readouterr().out.strip() == str(s.root / "registry/registry-registered/cert-9/p01.png")
    assert store_mod.main(["where", "--deed", "cert-9", "--image-page", "2"]) == 1


def _tiff(path, pages, size=(40, 30)):
    """A bilevel multi-page TIFF like the registry's TIF download: page i has a black bar i pixels wide."""
    from PIL import Image

    ims = []
    for i in range(1, pages + 1):
        im = Image.new("1", size, 1)
        for x in range(i):
            for y in range(size[1]):
                im.putpixel((x, y), 0)
        ims.append(im)
    ims[0].save(path, format="TIFF", compression="tiff_lzw", dpi=(200, 200), save_all=True, append_images=ims[1:])
    return ims


def test_a_multi_page_document_is_saved_whole_and_its_pages_derived(env, monkeypatch, capsys):
    """docs/DATA.md "Source store": the saved copy is the TIFF as served, at registry/<dataset>/<deed id>/document.tif,
    its row giving its pages; each page p<nn>.tif is derived from its frame, pixel for pixel, its row naming the
    document in derived_from. A multi-page file is never saved as one page image."""
    from PIL import Image

    s, fetcher, _, _, tmp = env
    served = tmp / "26340685.tif"
    ims = _tiff(served, 3)
    url = "https://registry.example.org/D/DownloadWizard.aspx"
    with pytest.raises(ValueError, match="holds 3 pages: save the document whole with --document"):
        s.add(served, url, "registry-14-1038", "registry-recorded", "x", deed="rec-1-2", image_page=1)
    rows = s.add_document(served, url, "registry-14-1038", "registry-recorded", "Book 1 Page 2", "rec-1-2")
    doc, pages = rows[0], rows[1:]
    assert doc["store_path"] == "registry/registry-recorded/rec-1-2/document.tif"
    assert (s.root / doc["store_path"]).read_bytes() == served.read_bytes()
    assert (doc["deed"], doc["image_page"], doc["pages"], doc["derived_from"]) == ("rec-1-2", None, 3, None)
    assert [p["store_path"] for p in pages] == [f"registry/registry-recorded/rec-1-2/p0{n}.tif" for n in (1, 2, 3)]
    for n, p in enumerate(pages, start=1):
        assert (p["image_page"], p["derived_from"], p["pages"]) == (n, doc["store_path"], None)
        assert "derived from frame" in p["title"] and "not a saved copy" in p["title"]
        with Image.open(s.root / p["store_path"]) as im:
            assert im.mode == "1" and im.tobytes() == ims[n - 1].tobytes()
        assert s.in_bucket(p)
    assert s.in_bucket(doc)
    assert s.lookup_registry(deed="rec-1-2", image_page=None) == doc
    assert s.lookup_registry(deed="rec-1-2", image_page=2) == pages[1]
    lines = [json.loads(x) for x in (s.data_dir / "manifest" / "registry-14-1038.jsonl").read_text().splitlines()]
    assert lines == rows
    assert tuple(lines[0]) == store_mod.ROW_FIELDS + store_mod.REGISTRY_FIELDS + store_mod.DOCUMENT_FIELDS
    with pytest.raises(ValueError, match="already saved: rec-1-2's document"):
        s.add_document(served, url, "registry-14-1038", "registry-recorded", "again", "rec-1-2")
    with pytest.raises(ValueError, match="already saved: rec-1-2 image page 1"):
        one = tmp / "one.png"
        Image.new("1", (4, 4)).save(one)
        s.add(one, url, "registry-14-1038", "registry-recorded", "x", deed="rec-1-2", image_page=1)
    monkeypatch.setattr(store_mod.paths, "source_store", lambda: s.root)
    monkeypatch.setattr(store_mod.paths, "DATA_DIR", s.data_dir)
    assert store_mod.main(["where", "--deed", "rec-1-2", "--document"]) == 0
    assert capsys.readouterr().out.strip() == str(s.root / doc["store_path"])
    assert fetcher.calls == []


def test_pages_split_before_the_document_was_saved_become_derived_from_it(env):
    """Pages split by hand and saved one by one (before the rule) keep their files and sha256; saving the
    document rewrites their rows, in the manifest and the ledger, as derived. A page whose pixels are not its
    frame's stops the save before anything is written."""
    from PIL import Image

    s, _, _, _, tmp = env
    served = tmp / "served.tif"
    ims = _tiff(served, 2)
    url = "https://registry.example.org/D/DownloadWizard.aspx"
    old = []
    for n, im in enumerate(ims, start=1):
        f = tmp / f"p{n:02d}.tif"
        im.save(f, format="TIFF")  # no compression: other bytes, the same pixels
        old.append(s.add(f, url, "registry-14-1038", "registry-recorded", f"frame {n}", deed="rec-1-2",
                         image_page=n).row)
    bad = tmp / "bad.tif"
    _tiff(bad, 2, size=(41, 30))
    with pytest.raises(ValueError, match="does not hold the pixels of frame 1"):
        s.add_document(bad, url, "registry-14-1038", "registry-recorded", "Book 1 Page 2", "rec-1-2")
    assert not (s.root / "registry/registry-recorded/rec-1-2/document.tif").exists()
    rows = s.add_document(served, url, "registry-14-1038", "registry-recorded", "Book 1 Page 2", "rec-1-2")
    for o, p in zip(old, rows[1:]):
        assert (p["store_path"], p["sha256"]) == (o["store_path"], o["sha256"])
        assert p["derived_from"] == rows[0]["store_path"]
    manifest = [json.loads(x) for x in (s.data_dir / "manifest" / "registry-14-1038.jsonl").read_text().splitlines()]
    assert manifest == rows[1:] + rows[:1]
    ledger = [json.loads(x) for x in (s.root / store_mod.LEDGER_NAME).read_text().splitlines()]
    assert ledger == manifest
    with Image.open(s.root / old[0]["store_path"]) as im:
        assert im.tobytes() == ims[0].tobytes()


def _sheets_env(env):
    """Four atlas sheets of 100 bytes each, used one day apart (1873-pA longest ago), and a city file."""
    s, _, clock, _, tmp = env
    for i, sid in enumerate(["1873-pA", "1873-pB", "1886-p01", "1886-p02"]):
        f = tmp / f"{sid}.jpg"
        f.write_bytes(bytes([i]) * 100)
        res = s.add(f, f"https://maps.example.org/{sid}", f"atlas-{sid[:4]}", f"atlas-{sid[:4]}-x", sid, sheet=sid)
        t = clock.now - (10 - i) * 86400
        os.utime(res.path, (t, t))
    f = tmp / "parcels.geojson"
    f.write_bytes(b"c" * 100)
    res = s.add(f, "https://city.example.org/parcels", "city", "city-parcels", "Parcels")
    os.utime(res.path, (clock.now, clock.now))  # used now
    return s


def test_evict_to_cap_evicts_least_recently_used_first_and_stops_at_the_cap(env):
    s = _sheets_env(env)
    size = s.cache_bytes()
    r = s.evict_to_cap(size - 150, keep=set())
    assert r["before"] == size and r["evicted"] == 2 and r["bytes"] == 200
    assert r["after"] == size - 200 and not r["over_cap"]
    gone = [sid for sid in ["1873-pA", "1873-pB", "1886-p01", "1886-p02"]
            if not (s.root / f"atlas-{sid[:4]}/atlas-{sid[:4]}-x/{sid}.jpg").exists()]
    assert gone == ["1873-pA", "1873-pB"]
    assert (s.root / store_mod.LEDGER_NAME).is_file()
    # An evicted copy comes back from the bucket.
    assert s.get("https://maps.example.org/1873-pA").read_bytes() == bytes([0]) * 100


def test_evict_to_cap_never_evicts_a_copy_in_use_or_one_the_bucket_lacks(env):
    s = _sheets_env(env)
    del s.bucket.objects["atlas-1873/atlas-1873-x/1873-pB.jpg"]
    keep = {"atlas-1873/atlas-1873-x/1873-pA.jpg": "sheet 1873-pA: named by in-progress bead b1"}
    r = s.evict_to_cap(0, keep)
    assert r["in_use"] == ["atlas-1873/atlas-1873-x/1873-pA.jpg"] and r["in_use_bytes"] == 100
    assert r["kept_not_in_bucket"] == ["atlas-1873/atlas-1873-x/1873-pB.jpg"]
    assert r["evicted"] == 3 and r["over_cap"]  # the kept copies and the ledger stay over a cap of 0
    assert (s.root / "atlas-1873/atlas-1873-x/1873-pA.jpg").is_file()
    assert (s.root / "atlas-1873/atlas-1873-x/1873-pB.jpg").is_file()
    assert not (s.root / "atlas-1886/atlas-1886-x/1886-p02.jpg").exists()


def _write(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj), encoding="utf-8")


def test_in_use_keeps_city_area_sheets_traced_sheets_and_what_in_progress_beads_name(env):
    s = _sheets_env(env)
    for sid, x in [("1930-p01", 0), ("1930-p02", 10)]:
        f = env[4] / f"{sid}.jpg"
        f.write_bytes(b"x")
        s.add(f, f"https://maps.example.org/{sid}", "atlas-1930", "atlas-1930-x", sid, sheet=sid)
    d = s.data_dir
    square = lambda x: {"type": "Polygon", "coordinates": [[[x, 0], [x + 1, 0], [x + 1, 1], [x, 1], [x, 0]]]}
    _write(d / "areas/areas.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"id": "area-1"}, "geometry": square(0.5)}]})
    _write(d / "sheets/1886/1886-p01.json", {"sheet": "1886-p01", "footprint": square(0)})  # overlaps area-1
    _write(d / "sheets/1886/1886-p02.json", {"sheet": "1886-p02", "footprint": square(5)})  # does not
    _write(d / "sheets/1886/points/1886-p02.json", {"sheet": "1886-p02", "footprint": square(0)})  # not a placement
    _write(d / "transcription/1873/lots.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"kind": "lot", "lot": "1873-pB-0001", "sheet": "1873-pB"}}]})
    beads = [
        {"id": "b1", "title": "Re-read 1930-p02-0005 and 0006", "description": "see data/checks/1930.json"},
        {"id": "b2", "title": "Check area-1 for 1873", "description": "every lot"},
    ]
    keep = store_mod.in_use(s.all_rows(), d, beads)
    assert keep["city/city-parcels/parcels.geojson"] == "city data, read by every build"
    assert keep["atlas-1886/atlas-1886-x/1886-p01.jpg"] == "sheet 1886-p01: on a transcribed area"
    assert "atlas-1886/atlas-1886-x/1886-p02.jpg" not in keep
    assert keep["atlas-1873/atlas-1873-x/1873-pB.jpg"] == "sheet 1873-pB: traced lots on it"
    # b1 names a sheet: only that sheet, not the rest of its edition.
    assert keep["atlas-1930/atlas-1930-x/1930-p02.jpg"] == "sheet 1930-p02: named by in-progress bead b1"
    assert "atlas-1930/atlas-1930-x/1930-p01.jpg" not in keep
    # b2 names no sheet: every copy of the edition its title names.
    assert keep["atlas-1873/atlas-1873-x/1873-pA.jpg"] == "edition 1873: in-progress bead b2"


def test_evict_to_cap_command_keeps_what_in_progress_beads_use(env, monkeypatch, capsys):
    s = _sheets_env(env)
    monkeypatch.setattr(store_mod.paths, "source_store", lambda: s.root)
    monkeypatch.setattr(store_mod.paths, "DATA_DIR", s.data_dir)
    monkeypatch.setattr(store_mod, "default_bucket", lambda: s.bucket)
    monkeypatch.setattr(store_mod, "in_progress_beads",
                        lambda: [{"id": "b1", "title": "Trace 1873-pA", "description": ""}])
    ledger = (s.root / store_mod.LEDGER_NAME).stat().st_size
    assert store_mod.main(["evict", "--to-cap", "--cap-gb", f"{(ledger + 250) / 1e9}"]) == 0
    out = capsys.readouterr().out
    assert "KEPT (in use) 1 copy: sheet 1873-pA: named by in-progress bead b1" in out
    assert "KEPT (in use) 1 copy: city data, read by every build" in out
    assert (s.root / "atlas-1873/atlas-1873-x/1873-pA.jpg").is_file()  # used longest ago, but in use
    assert s.cache_bytes() <= ledger + 250
    assert store_mod.main(["evict", "--to-cap", "--cap-gb", "0"]) == 1  # what is in use is over a cap of 0

    def no_bd():
        raise store_mod.StoreError("cannot list the in-progress beads")

    monkeypatch.setattr(store_mod, "in_progress_beads", no_bd)
    before = s.cache_bytes()
    assert store_mod.main(["evict", "--to-cap"]) == 1
    assert s.cache_bytes() == before  # nothing evicted without knowing what is in use


def test_served_name_prefers_content_disposition():
    assert store_mod._served_name("https://x.org/api/rows.csv?a=1", {}) == "rows.csv"
    h = {"Content-Disposition": 'attachment; filename="Property_DB.csv"'}
    assert store_mod._served_name("https://x.org/api/rows.csv", h) == "Property_DB.csv"
