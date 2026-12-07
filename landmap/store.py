"""The source store: every raw file is fetched once, kept in an S3 bucket, and listed in a manifest.

The bucket (config/paths.json source_bucket) is the store of record. Each saved copy's object key is
its store_path. This machine keeps one local cache of the bucket at config source_store, outside
the repo and shared by every worktree, so agents can read the bytes from disk. The cache's layout
is the store_path layout, the same as before the bucket existed.

Manifests are the committed files data/manifest/<group>.jsonl (docs/DATA.md "Manifest"). The cache
also keeps its own ledger, <cache>/ledger.jsonl, with the same rows: worktrees share one cache but
each has its own data/, so a copy saved by an agent whose manifest has not landed yet is still
found, and its row is copied into this tree's manifest instead of fetching again.

fetch() looks the URL up in every manifest and in the ledger first, and returns the saved copy with
no request to the site when one exists (from the cache, else downloaded from the bucket). Otherwise
it waits until at least PACE_SECONDS have passed since the last request made by anyone using this
cache (a lock file in the cache holds that time, so agents running side by side share the pace),
fetches, saves into the cache, records the row and uploads the bytes to the bucket. A fetch is done
only once the bucket holds the bytes and their sha256 matches the row; S3 checks the sha256 on
upload. If the upload fails the row is still recorded (the bytes are safe in the cache and the site
is never asked twice) and fetch() raises; `upload` sends it later.

Registry copies (docs/DATA.md "Source store") are saved through Chrome under session URLs, so they are named
and looked up by what they hold: a page image by its deed (or plan sheet) id and image page, a search page
by the search form's fields as submitted. Their rows carry `deed`, `image_page` and `query`, and go in
data/manifest/registry-<today's lot id>.jsonl. A document the registry serves as one multi-page file (a TIFF
in its TIF download) is saved whole, as served (`add --document`); the tools read one image per page, so one
TIFF per page is derived from it, pixel for pixel. A derived page is not a saved copy: its row names the
document's store path in `derived_from`, and the document's row gives its number of `pages`.

CLI:
  .venv/bin/python -m landmap.store add <file> <url> <group> --dataset <id> --title <title> [--sheet <id>]
  .venv/bin/python -m landmap.store add <file> <url> registry-<lot> --dataset <id> --title <title>
                                        (--deed <deed or plan sheet id> (--image-page <n> | --document)
                                         | --query '<json>')
  .venv/bin/python -m landmap.store get <url>
  .venv/bin/python -m landmap.store where [<url>]
  .venv/bin/python -m landmap.store where (--deed <id> (--image-page <n> | --document) | --query '<json>')
  .venv/bin/python -m landmap.store upload
  .venv/bin/python -m landmap.store verify [--download | --local]
  .venv/bin/python -m landmap.store evict (--older-than DAYS | --all | --to-cap [--cap-gb GB])
"""
from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import unquote, urlparse

from landmap import paths

PACE_SECONDS = 5.0
LOCK_NAME = ".fetch.lock"
LEDGER_NAME = "ledger.jsonl"
USER_AGENT = "cambridge-land-ownership-history harvest (one request every 5 s; each URL fetched once)"
ROW_FIELDS = ("url", "fetched_at", "sha256", "bytes", "store_path", "dataset", "sheet", "title", "via")
REGISTRY_FIELDS = ("deed", "image_page", "query")  # registry copies only (docs/DATA.md "Manifest")
DOCUMENT_FIELDS = ("pages", "derived_from")  # a registry document saved whole, and the pages derived from it
DOCUMENT_STEM = "document"  # registry/<dataset>/<deed id>/document.<extension as served>
REGISTRY_GROUP = "registry-"  # registry-<today's lot id>: the copies saved while walking that lot's chain
SEARCH_DATASET = "registry-search"
# The dataset a page image belongs in, by the prefix of its deed id (or plan sheet id): docs/DATA.md "Ids".
REGISTRY_DATASET = {"rec": "registry-recorded", "reg": "registry-registered", "cert": "registry-registered",
                    "plan": "registry-plans"}
REGISTRY_ID = re.compile(r"^(?:(?:rec|reg|plan)-[^-/\s]+-[^-/\s]+|cert-[^-/\s]+)$")

# A fetcher takes a URL and returns (body bytes, response headers).
Fetcher = Callable[[str], "tuple[bytes, dict[str, str]]"]


class StoreError(Exception):
    pass


class Bucket(Protocol):
    """The store of record. Keys are store paths."""

    def head(self, key: str) -> dict | None:
        """{"bytes": int, "sha256": hex or None} for the object, or None when there is none."""

    def put(self, key: str, path: Path, sha256: str) -> None:
        """Upload the file; raise unless the bucket confirms the sha256."""

    def download(self, key: str, dest: Path) -> None:
        """Write the object's bytes to dest."""


class S3Bucket:
    """The S3 bucket named in config/paths.json, reached with the configured AWS profile."""

    def __init__(self, bucket: str, region: str | None = None, profile: str | None = None):
        self.bucket, self.region, self.profile = bucket, region, profile
        self._client = None

    @property
    def client(self):
        if self._client is None:
            import boto3

            self._client = boto3.Session(profile_name=self.profile, region_name=self.region).client("s3")
        return self._client

    def head(self, key: str) -> dict | None:
        from botocore.exceptions import ClientError

        try:
            r = self.client.head_object(Bucket=self.bucket, Key=key, ChecksumMode="ENABLED")
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise
        sha = (r.get("Metadata") or {}).get("sha256")
        if not sha and r.get("ChecksumSHA256") and "-" not in r["ChecksumSHA256"]:
            sha = base64.b64decode(r["ChecksumSHA256"]).hex()
        return {"bytes": r["ContentLength"], "sha256": sha}

    def put(self, key: str, path: Path, sha256: str) -> None:
        # S3 recomputes the SHA-256 of the bytes it receives and refuses the upload if it differs.
        with open(path, "rb") as f:
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=f,
                ChecksumSHA256=base64.b64encode(bytes.fromhex(sha256)).decode(),
                Metadata={"sha256": sha256},
            )

    def download(self, key: str, dest: Path) -> None:
        self.client.download_file(self.bucket, key, str(dest))


def default_bucket() -> Bucket:
    return S3Bucket(**paths.source_bucket())


@dataclass
class Result:
    path: Path  # absolute path of the saved copy in the local cache
    row: dict
    requested: bool  # True when this call made a request to the site


class Store:
    def __init__(
        self,
        root: Path | None = None,
        data_dir: Path | None = None,
        fetcher: Fetcher | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        pace: float = PACE_SECONDS,
        bucket: Bucket | None = None,
    ):
        self.root = Path(root) if root else paths.source_store()  # the local cache
        self.data_dir = Path(data_dir) if data_dir else paths.DATA_DIR
        self.fetcher = fetcher or http_fetch
        self.clock = clock
        self.sleep = sleep
        self.pace = pace
        self._bucket = bucket
        self.requests = 0  # requests to the site made through this Store object

    @property
    def bucket(self) -> Bucket:
        if self._bucket is None:  # made only when needed, so cache hits never touch AWS
            self._bucket = default_bucket()
        return self._bucket

    # ---- manifests -------------------------------------------------------
    @property
    def manifest_dir(self) -> Path:
        return self.data_dir / "manifest"

    def manifest_path(self, group: str) -> Path:
        return self.manifest_dir / f"{group}.jsonl"

    def rows(self) -> list[dict]:
        """Every row of every committed manifest, in file order."""
        out = []
        if self.manifest_dir.is_dir():
            for f in sorted(self.manifest_dir.glob("*.jsonl")):
                out.extend(_read_jsonl(f))
        return out

    def ledger_rows(self) -> list[dict]:
        return _read_jsonl(self.root / LEDGER_NAME)

    def all_rows(self) -> list[dict]:
        """Manifest rows, then ledger rows, one per (store_path, sha256)."""
        return _unique(self.rows() + self.ledger_rows())

    def lookup(self, url: str) -> dict | None:
        """The newest manifest row for this URL, else the newest ledger row, else None."""
        for source in (self.rows(), self.ledger_rows()):
            hits = [r for r in source if r.get("url") == url]
            if hits:
                return hits[-1]
        return None

    def lookup_registry(self, deed: str | None = None, image_page: int | None = None,
                        query: dict | None = None) -> dict | None:
        """A registry copy by what it holds, as the site's session URLs cannot find it: a page image by deed
        (or plan sheet) id and image page, a document saved whole by its deed id with no image page, a search
        page by its query. Newest manifest row, else ledger row."""
        if (query is None) == (deed is None):
            raise ValueError("look a registry copy up by deed and image page, or by query")

        def hit(r: dict) -> bool:
            if query is not None:
                return r.get("dataset") == SEARCH_DATASET and r.get("query") == query
            return r.get("deed") == deed and r.get("image_page") == image_page

        for source in (self.rows(), self.ledger_rows()):
            hits = [r for r in source if hit(r)]
            if hits:
                return hits[-1]
        return None

    def registry_path(self, group: str, dataset: str, name: str, deed: str | None, image_page: int | None,
                      query: dict | None) -> str:
        """Where a registry copy goes in the store (docs/DATA.md "Source store"): a page image at
        registry/<dataset>/<deed id>/p<nn>.<extension as served>, a search page at
        registry/registry-search/<today's lot id>-s<nn>.html."""
        if not group.startswith(REGISTRY_GROUP) or group == REGISTRY_GROUP:
            raise ValueError(f"registry copies go in the group registry-<today's lot id>, not {group!r}")
        lot = group[len(REGISTRY_GROUP):]
        if query is not None:
            if deed is not None or image_page is not None:
                raise ValueError("a search page has --query only, no --deed or --image-page")
            if dataset != SEARCH_DATASET:
                raise ValueError(f"a search page's dataset is {SEARCH_DATASET}, not {dataset!r}")
            if not isinstance(query, dict) or not query:
                raise ValueError("--query is the search form's fields as submitted: a JSON object keyed by label")
            pat = re.compile(rf"^registry/{SEARCH_DATASET}/{re.escape(lot)}-s(\d+)\.html$")
            used = [int(m.group(1)) for r in self.all_rows() if (m := pat.match(r.get("store_path", "")))]
            d = self.root / "registry" / SEARCH_DATASET
            used += [int(m.group(1)) for p in (d.glob(f"{lot}-s*.html") if d.is_dir() else [])
                     if (m := pat.match(f"registry/{SEARCH_DATASET}/{p.name}"))]
            return f"registry/{SEARCH_DATASET}/{lot}-s{max(used, default=0) + 1:02d}.html"
        if deed is None or image_page is None:
            raise ValueError("a page image needs --deed and --image-page; a search page needs --query")
        if not REGISTRY_ID.match(deed):
            raise ValueError(f"{deed!r} is not a deed id (rec-<book>-<page>, reg-<book>-<page>, cert-<number>) "
                             f"or a plan sheet id (plan-<book>-<number>); write any / as _")
        want = REGISTRY_DATASET[deed.split("-", 1)[0]]
        if dataset != want:
            raise ValueError(f"{deed}'s page images belong in dataset {want}, not {dataset!r}")
        if int(image_page) < 1:
            raise ValueError("--image-page counts from 1")
        ext = Path(name).suffix
        if not ext:
            raise ValueError(f"{name} has no extension; save the image under the extension the site served")
        return f"registry/{dataset}/{deed}/p{int(image_page):02d}{ext}"

    def _record(self, group: str, row: dict, ledger: bool = True) -> None:
        mp = self.manifest_path(group)
        if not any(r == row for r in _read_jsonl(mp)):
            _append_jsonl(mp, row)
        if ledger:
            led = self.root / LEDGER_NAME
            if not any(r == row for r in _read_jsonl(led)):
                _append_jsonl(led, row)

    # ---- fetching --------------------------------------------------------
    def fetch(
        self,
        url: str,
        group: str,
        dataset: str,
        title: str,
        filename: str | None = None,
        sheet: str | None = None,
    ) -> Result:
        """Return the saved copy of url, fetching it once (paced) only when no copy is listed."""
        hit = self._saved(url, group)
        if hit is not None:
            return hit

        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.root / LOCK_NAME, "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                hit = self._saved(url, group)  # another agent may have saved it while we waited
                if hit is not None:
                    return hit
                lock.seek(0)
                last = _float(lock.read())
                now = self.clock()
                if last is not None and now - last < self.pace:
                    self.sleep(self.pace - (now - last))
                started = self.clock()
                lock.seek(0)
                lock.truncate()
                lock.write(f"{started}\n")
                lock.flush()
                self.requests += 1
                body, headers = self.fetcher(url)
                name = filename or _served_name(url, headers)
                rel = self._free_path(group, dataset, name, body)
                dest = self.root / rel
                if not dest.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dest.with_name(dest.name + ".part")
                    tmp.write_bytes(body)
                    tmp.rename(dest)
                row = _row(url, _utc(started), body, rel, dataset, sheet, title, "curl")
                self._record(group, row)
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
        self._send(row)
        return Result(dest, row, requested=True)

    def _saved(self, url: str, group: str) -> Result | None:
        """The saved copy of url with no request to the site, or None. A row found only in the
        cache's ledger (saved from another tree) is copied into this tree's manifest for the group."""
        hit = self.lookup(url)
        if hit is None:
            return None
        if not any(r == hit for r in self.rows()):
            self._record(group, hit, ledger=False)
        return Result(self.path(hit), hit, requested=False)

    def add(
        self,
        path: Path,
        url: str,
        group: str,
        dataset: str,
        title: str,
        sheet: str | None = None,
        fetched_at: str | None = None,
        deed: str | None = None,
        image_page: int | None = None,
        query: dict | None = None,
    ) -> Result:
        """Register a file saved through the Claude in Chrome extension (via: chrome).

        The file is copied into the cache at <group>/<dataset>/<its name> unless it is already
        there, then uploaded to the bucket. A registry copy (deed and image_page, or query, given) is
        looked up by those instead of its session URL, and copied to its registry store path.
        """
        path = Path(path).resolve()
        registry = deed is not None or image_page is not None or query is not None
        if registry:
            if image_page is not None:
                image_page = int(image_page)
            rel_want = self.registry_path(group, dataset, path.name, deed, image_page, query)
            if image_page is not None and _frames(path) > 1:
                raise ValueError(f"{path.name} holds {_frames(path)} pages: save the document whole with --document, "
                                 f"and its pages are derived from it")
            hit = self.lookup_registry(deed=deed, image_page=image_page, query=query)
            if hit is not None:
                what = f"{deed} image page {image_page}" if query is None else f"the search {json.dumps(query)}"
                raise ValueError(f"already saved: {what} -> {hit['store_path']}")
        else:
            hit = self.lookup(url)
            if hit is not None:
                raise ValueError(f"already listed: {url} -> {hit['store_path']}")
        body = path.read_bytes()
        root = self.root.resolve()
        if registry:
            rel = rel_want
            dest = self.root / rel
            if dest.exists() and _sha256(dest.read_bytes()) != _sha256(body):
                raise ValueError(f"{dest} already holds other bytes that no row lists; the store is never "
                                 f"overwritten, so look at that file first")
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
        elif path.is_relative_to(root):
            rel = path.relative_to(root).as_posix()
        else:
            rel = self._free_path(group, dataset, path.name, body)
            dest = self.root / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
        when = fetched_at or _utc(datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).timestamp())
        row = _row(url, when, body, rel, dataset, sheet, title, "chrome")
        if registry:
            row |= {"deed": deed, "image_page": image_page, "query": query}
        self._record(group, row)
        self._send(row)
        return Result(self.root / rel, row, requested=False)

    def add_document(self, path: Path, url: str, group: str, dataset: str, title: str, deed: str,
                     fetched_at: str | None = None) -> list[dict]:
        """Register a document the registry served as one multi-page file (a TIFF from its TIF download), saved
        through the Claude in Chrome extension: the saved copy is that file whole, as served, at
        registry/<dataset>/<deed id>/document.<extension>, its row carrying `pages`. The tools read one image
        per page, so page n is derived from frame n at p<nn>.tif (LZW TIFF, the frame's mode and dpi), reloaded
        and compared pixel for pixel, its row carrying `derived_from`, the document's store path. A page
        already listed for the deed (split before this rule) keeps its file when its pixels are frame n's, and
        its row is rewritten as derived in place. Refused, with nothing written, when the document is already
        saved or a listed page's pixels differ. Returns the document's row, then the page rows in page order."""
        from PIL import Image

        path = Path(path).resolve()
        page_one = self.registry_path(group, dataset, path.name, deed, 1, None)  # checks group, deed, dataset
        rel = f"{page_one.rsplit('/', 1)[0]}/{DOCUMENT_STEM}{Path(path.name).suffix}"
        hit = self.lookup_registry(deed=deed, image_page=None)
        if hit is not None:
            raise ValueError(f"already saved: {deed}'s document -> {hit['store_path']}")
        body = path.read_bytes()
        frames = []
        with Image.open(path) as im:
            for i in range(getattr(im, "n_frames", 1)):
                im.seek(i)
                frames.append((im.copy(), im.info.get("dpi")))
        pages = len(frames)
        listed = {int(r["image_page"]): r for r in self.all_rows()
                  if r.get("deed") == deed and r.get("image_page") is not None}
        extra = sorted(n for n in listed if n > pages)
        if extra:
            raise ValueError(f"{deed} has listed image pages {extra}, but the document has {pages} pages")
        for n, row in listed.items():
            if row.get("derived_from") not in (None, rel):
                raise ValueError(f"{row['store_path']} is derived from {row['derived_from']}, not {rel}")
            with Image.open(self.path(row)) as old:
                old.load()
                if not _same_pixels(old, frames[n - 1][0]):
                    raise ValueError(f"{row['store_path']} does not hold the pixels of frame {n} of {path.name}; "
                                     f"nothing written")
        dest = self.root / rel
        if dest.exists() and _sha256_file(dest) != _sha256(body):
            raise ValueError(f"{dest} already holds other bytes that no row lists; the store is never "
                             f"overwritten, so look at that file first")
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".part")
            shutil.copyfile(path, tmp)
            tmp.rename(dest)
        when = fetched_at or _utc(path.stat().st_mtime)
        doc = _row(url, when, body, rel, dataset, None, title, "chrome") | {
            "deed": deed, "image_page": None, "query": None, "pages": pages, "derived_from": None}
        self._record(group, doc)
        self._send(doc)
        out = [doc]
        for n, (frame, dpi) in enumerate(frames, start=1):
            page_title = f"{title}: image page {n} of {pages}, derived from frame {n} of {rel} (not a saved copy)"
            old = listed.get(n)
            if old is not None:
                new = old | {"fetched_at": when, "title": page_title, "pages": None, "derived_from": rel}
                if new != old:
                    self._rewrite(old, new)
                out.append(new)
                continue
            prel = self.registry_path(group, dataset, "p.tif", deed, n, None)
            pdest = self.root / prel
            if pdest.exists():
                raise ValueError(f"{pdest} already exists and no row lists it; the store is never overwritten")
            tmp = pdest.with_name(pdest.name + ".part")
            frame.save(tmp, format="TIFF", compression="tiff_lzw", **({"dpi": dpi} if dpi else {}))
            with Image.open(tmp) as back:
                back.load()
                if not _same_pixels(back, frame):
                    tmp.unlink()
                    raise StoreError(f"{prel}: the derived page's pixels differ from frame {n}")
            tmp.rename(pdest)
            row = _row(url, when, pdest.read_bytes(), prel, dataset, None, page_title, "chrome") | {
                "deed": deed, "image_page": n, "query": None, "pages": None, "derived_from": rel}
            self._record(group, row)
            self._send(row)
            out.append(row)
        return out

    def _rewrite(self, old: dict, new: dict) -> None:
        """Replace a row, wherever it is listed (every manifest and the ledger), by its new form."""
        files = sorted(self.manifest_dir.glob("*.jsonl")) if self.manifest_dir.is_dir() else []
        for p in files + [self.root / LEDGER_NAME]:
            rows = _read_jsonl(p)
            if any(r == old for r in rows):
                tmp = p.with_name(p.name + ".part")
                tmp.write_text("".join(_jsonl_line(new if r == old else r) for r in rows), encoding="utf-8")
                tmp.rename(p)

    def _free_path(self, group: str, dataset: str, name: str, body: bytes) -> str:
        """<group>/<dataset>/<name>; a different file already at that path keeps it, and this one
        gets its sha256 prefix before the extension. The store is never overwritten."""
        rel = f"{group}/{dataset}/{name}"
        dest = self.root / rel
        if not dest.exists() or _sha256(dest.read_bytes()) == _sha256(body):
            return rel
        stem, dot, ext = name.rpartition(".")
        alt = f"{stem}.{_sha256(body)[:12]}.{ext}" if dot else f"{name}.{_sha256(body)[:12]}"
        return f"{group}/{dataset}/{alt}"

    # ---- the bucket --------------------------------------------------------
    def in_bucket(self, row: dict) -> bool:
        """True when the bucket holds the row's object with its size and sha256."""
        h = self.bucket.head(row["store_path"])
        return h is not None and h["bytes"] == row["bytes"] and h["sha256"] == row["sha256"]

    def _send(self, row: dict) -> None:
        """Upload the row's cached copy unless the bucket already holds it."""
        try:
            if self.in_bucket(row):
                return
            self.bucket.put(row["store_path"], self.root / row["store_path"], row["sha256"])
            ok = self.in_bucket(row)
        except Exception as e:  # the bytes stay in the cache and the row stays recorded
            raise StoreError(
                f"saved {row['store_path']} in the local cache but not in the bucket ({e}); "
                "run: python -m landmap.store upload"
            ) from e
        if not ok:
            raise StoreError(f"bucket copy of {row['store_path']} does not match sha256 {row['sha256']}")

    def path(self, row: dict) -> Path:
        """The row's copy on disk: from the cache, else downloaded from the bucket into the cache.
        Never a request to the original site. A cached file is served as it is (files enter the
        cache whole, through a rename); `verify --local` is what re-hashes them."""
        p = self.root / row["store_path"]
        if p.is_file():
            st = p.stat()
            try:
                os.utime(p, (self.clock(), st.st_mtime))  # last used, for evict --older-than
            except OSError:
                pass  # a read-only cache (a test fixture) still serves the copy
            return p
        if self.bucket.head(row["store_path"]) is None:
            raise StoreError(f"{row['store_path']} is neither in the local cache nor in the bucket")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{os.getpid()}.part")
        self.bucket.download(row["store_path"], tmp)
        if _sha256_file(tmp) != row["sha256"]:
            tmp.unlink(missing_ok=True)
            raise StoreError(f"bucket copy of {row['store_path']} does not match sha256 {row['sha256']}")
        os.replace(tmp, p)
        return p

    def get(self, url: str) -> Path:
        """The saved copy of url on disk, restored from the bucket when the cache lacks it."""
        hit = self.lookup(url)
        if hit is None:
            raise StoreError(f"not saved: {url}")
        return self.path(hit)

    def upload(self) -> dict:
        """Send every listed copy the bucket lacks. A cached copy whose sha256 differs from its row
        is not sent."""
        sent, already, bad, missing, moved = [], 0, [], [], 0
        for row in self.all_rows():
            if self.in_bucket(row):
                already += 1
                continue
            p = self.root / row["store_path"]
            if not p.is_file():
                missing.append(row["store_path"])
                continue
            if p.stat().st_size != row["bytes"] or _sha256_file(p) != row["sha256"]:
                bad.append(row["store_path"])
                continue
            self._send(row)
            sent.append(row["store_path"])
            moved += row["bytes"]
        return {"sent": sent, "already": already, "mismatches": bad, "missing": missing, "bytes": moved}

    # ---- checking --------------------------------------------------------
    def verify(self, local: bool = False, download: bool = False, ledger: bool = True) -> dict:
        """Check every listed copy (manifest rows, and ledger rows unless ledger=False). By default against the bucket by
        size and sha256 (HEAD only); download=True also downloads each object and re-hashes it;
        local=True re-hashes the copies in the local cache instead; a copy evicted from the cache is
        listed under not_cached, not as missing. Returns counts and the store paths that failed."""
        checked, mismatched, missing, not_cached = 0, [], [], []
        for row in (self.all_rows() if ledger else _unique(self.rows())):
            rel = row["store_path"]
            if local:
                p = self.root / rel
                if not p.is_file():
                    not_cached.append(rel)
                    continue
                checked += 1
                if _sha256_file(p) != row["sha256"] or p.stat().st_size != row["bytes"]:
                    mismatched.append(rel)
                continue
            checked += 1
            h = self.bucket.head(rel)
            if h is None:
                missing.append(rel)
            elif h["bytes"] != row["bytes"] or h["sha256"] != row["sha256"]:
                mismatched.append(rel)
            elif download:
                tmp = self.root / f".verify.{os.getpid()}.part"
                try:
                    self.bucket.download(rel, tmp)
                    if _sha256_file(tmp) != row["sha256"]:
                        mismatched.append(rel)
                finally:
                    tmp.unlink(missing_ok=True)
        out = {"checked": checked, "mismatches": mismatched, "missing": missing}
        if local:
            out["not_cached"] = not_cached
        return out

    def evict(self, older_than_days: float | None = None) -> dict:
        """Delete cached copies the bucket holds with a matching sha256. older_than_days=None
        evicts every such copy; otherwise only copies not used (read or written) in that many
        days. A copy the bucket lacks, the ledger and any file no row lists are kept."""
        cutoff = None if older_than_days is None else self.clock() - older_than_days * 86400
        evicted, kept, freed = 0, [], 0
        for row in self.all_rows():
            p = self.root / row["store_path"]
            if not p.is_file():
                continue
            st = p.stat()
            if cutoff is not None and max(st.st_atime, st.st_mtime) > cutoff:
                continue
            if not self.in_bucket(row):
                kept.append(row["store_path"])
                continue
            p.unlink()
            evicted += 1
            freed += st.st_size
        return {"evicted": evicted, "bytes": freed, "kept_not_in_bucket": kept}

    def cache_bytes(self) -> int:
        """Bytes of every file in the local cache: saved copies, the ledger, the lock and any .part file."""
        total = 0
        if self.root.is_dir():
            for p in self.root.rglob("*"):
                try:
                    if p.is_file():
                        total += p.stat().st_size
                except OSError:
                    pass  # removed while counting
        return total

    def evict_to_cap(self, cap_bytes: int, keep: dict[str, str] | set[str]) -> dict:
        """Delete the least recently used cached copies (by access or write time, the later) until the cache
        holds at most cap_bytes. Never evicts a store path in keep (copies in use: in_use()), a copy the
        bucket lacks or holds with other bytes, or a path two rows list with different sha256. When what is
        kept alone is over the cap, everything else the bucket holds is evicted and `over_cap` is True."""
        before = self.cache_bytes()
        shas: dict[str, set[str]] = {}
        rows: dict[str, dict] = {}
        for row in self.all_rows():
            shas.setdefault(row["store_path"], set()).add(row["sha256"])
            rows.setdefault(row["store_path"], row)
        cached, in_use, in_use_bytes = [], [], 0
        for rel, row in rows.items():
            p = self.root / rel
            try:
                st = p.stat()
            except OSError:
                continue  # evicted already
            if rel in keep:
                in_use.append(rel)
                in_use_bytes += st.st_size
            elif len(shas[rel]) == 1:
                cached.append((max(st.st_atime, st.st_mtime), rel, row, st.st_size))
        cached.sort(key=lambda c: (c[0], c[1]))  # least recently used first
        size, evicted, freed, kept = before, 0, 0, []
        for _, rel, row, n in cached:
            if size <= cap_bytes:
                break
            if not self.in_bucket(row):
                kept.append(rel)
                continue
            (self.root / rel).unlink(missing_ok=True)
            evicted += 1
            freed += n
            size -= n
        after = self.cache_bytes()
        return {"before": before, "after": after, "cap": cap_bytes, "evicted": evicted, "bytes": freed,
                "in_use": sorted(in_use), "in_use_bytes": in_use_bytes, "kept_not_in_bucket": kept,
                "over_cap": after > cap_bytes}

    def where(self, url: str) -> Path | None:
        hit = self.lookup(url)
        return self.root / hit["store_path"] if hit else None


# ---- copies in use, which evict --to-cap keeps -------------------------------
def in_use(rows: list[dict], data_dir: Path, beads: list[dict]) -> dict[str, str]:
    """The store paths evict --to-cap never evicts, each with why (docs/DATA.md "Source store"):
    - the city's copies (store paths under city/), which every build reads;
    - every saved copy of a sheet whose placement (data/sheets/<era>/<sheet>.json) overlaps an area in
      data/areas/areas.geojson, or that a traced lot or name point is on or was read from as a key page
      (data/transcription/<era>/lots.geojson), as every build cuts its web copy from it;
    - for each in-progress bead (beads: bd's JSON rows, with title and description), the copies of every sheet
      id its title or description names, or, when it names none, every copy of each atlas edition whose year
      its title names (store paths under atlas-<year>/)."""
    keep: dict[str, str] = {}

    def pin(store_paths, why: str) -> None:
        for p in store_paths:
            keep.setdefault(p, why)

    by_sheet: dict[str, list[str]] = {}
    for r in rows:
        if r.get("sheet"):
            by_sheet.setdefault(r["sheet"], []).append(r["store_path"])
    pin((r["store_path"] for r in rows if r["store_path"].startswith("city/")), "city data, read by every build")
    for sid in sorted(_area_sheets(Path(data_dir))):
        pin(by_sheet.get(sid, []), f"sheet {sid}: on a transcribed area")
    for sid in sorted(_traced_sheets(Path(data_dir))):
        pin(by_sheet.get(sid, []), f"sheet {sid}: traced lots on it")
    for b in beads:
        title = b.get("title") or ""
        text = f"{title}\n{b.get('description') or ''}"
        named = [s for s in by_sheet if re.search(rf"(?<![\w-]){re.escape(s)}(?![A-Za-z0-9])", text)]
        for s in sorted(named):
            pin(by_sheet[s], f"sheet {s}: named by in-progress bead {b.get('id')}")
        if not named:
            for year in sorted(set(re.findall(r"(?<!\d)(1[6-9]\d\d)(?!\d)", title))):
                pin((r["store_path"] for r in rows if r["store_path"].startswith(f"atlas-{year}/")),
                    f"edition {year}: in-progress bead {b.get('id')}")
    return keep


def _area_sheets(data_dir: Path) -> set[str]:
    """Ids of the placed sheets whose footprint overlaps an area in data/areas/areas.geojson."""
    f = data_dir / "areas" / "areas.geojson"
    if not f.is_file():
        return set()
    from shapely.geometry import shape

    areas = [shape(a["geometry"]) for a in json.loads(f.read_text(encoding="utf-8")).get("features", [])]
    out = set()
    for p in sorted((data_dir / "sheets").glob("*/*.json")):  # placement files only, never points/
        try:
            placed = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        fp = placed.get("footprint")
        if fp and placed.get("sheet") and any(shape(fp).intersects(a) for a in areas):
            out.add(placed["sheet"])
    return out


def _traced_sheets(data_dir: Path) -> set[str]:
    """Ids of the sheets a traced lot or name point is on, and of the key pages names were read from."""
    out = set()
    for f in sorted((data_dir / "transcription").glob("*/lots.geojson")):
        for feat in json.loads(f.read_text(encoding="utf-8")).get("features", []):
            props = feat.get("properties") or {}
            if props.get("sheet"):
                out.add(props["sheet"])
            if (props.get("key") or {}).get("sheet"):
                out.add(props["key"]["sheet"])
    return out


def in_progress_beads() -> list[dict]:
    """Every in-progress bead, from `bd list --status in_progress --json`. Raises StoreError when bd cannot
    list them, so evict --to-cap never runs without knowing which copies are in use."""
    try:
        out = subprocess.run(["bd", "list", "--status", "in_progress", "--json", "--limit", "0"],
                             cwd=paths.ROOT, capture_output=True, text=True, timeout=120)
        if out.returncode != 0:
            raise StoreError(f"bd list failed: {out.stderr.strip()[:300]}")
        return json.loads(out.stdout or "[]") or []
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as e:
        raise StoreError(f"cannot list the in-progress beads ({e}); nothing evicted") from e


# ---- helpers ---------------------------------------------------------------
def http_fetch(url: str) -> tuple[bytes, dict[str, str]]:
    import requests

    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=300)
    r.raise_for_status()
    return r.content, dict(r.headers)


def _row(url, fetched_at, body, rel, dataset, sheet, title, via) -> dict:
    return {
        "url": url,
        "fetched_at": fetched_at,
        "sha256": _sha256(body),
        "bytes": len(body),
        "store_path": rel,
        "dataset": dataset,
        "sheet": sheet,
        "title": title,
        "via": via,
    }


def _served_name(url: str, headers: dict[str, str]) -> str:
    cd = {k.lower(): v for k, v in headers.items()}.get("content-disposition", "")
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", cd)
    name = unquote(m.group(1)) if m else unquote(Path(urlparse(url).path).name)
    name = name.strip().replace("/", "_") or "index"
    return name


def _unique(rows: list[dict]) -> list[dict]:
    """One row per (store_path, sha256), in first-seen order."""
    seen, out = set(), []
    for r in rows:
        k = (r["store_path"], r["sha256"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def _sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _float(s: str) -> float | None:
    try:
        return float(s.strip())
    except ValueError:
        return None


def _read_jsonl(p: Path) -> list[dict]:
    if not p.is_file():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def _append_jsonl(p: Path, row: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        # a registry row carries deed, image_page and query too, and a registry document and its derived pages
        # pages and derived_from; other rows keep the fields they always had
        keys = ROW_FIELDS + (REGISTRY_FIELDS if any(k in row for k in REGISTRY_FIELDS) else ())
        keys += DOCUMENT_FIELDS if any(k in row for k in DOCUMENT_FIELDS) else ()
        f.write(_jsonl_line({k: row.get(k) for k in keys}))


def _jsonl_line(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False) + "\n"


def _frames(path: Path) -> int:
    """The number of images in a file (a multi-page TIFF's pages); 1 for anything PIL cannot open."""
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(path) as im:
            return getattr(im, "n_frames", 1)
    except (UnidentifiedImageError, OSError):
        return 1


def _same_pixels(a, b) -> bool:
    """Two PIL images with the same size, mode and pixels."""
    return a.size == b.size and a.mode == b.mode and a.tobytes() == b.tobytes()


def _query(text: str) -> dict:
    try:
        q = json.loads(text)
    except json.JSONDecodeError as e:
        raise argparse.ArgumentTypeError(f"--query is not JSON: {e}")
    if not isinstance(q, dict) or not q:
        raise argparse.ArgumentTypeError("--query is a JSON object of the search form's fields, keyed by label")
    return q


def _gb(n: int) -> str:
    return f"{n / 1e9:.2f} GB"


# ---- CLI -------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.store", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="register a file saved through the Claude in Chrome extension")
    a.add_argument("file")
    a.add_argument("url")
    a.add_argument("group", help="manifest group, such as city or atlas-1873")
    a.add_argument("--dataset", required=True)
    a.add_argument("--title", required=True)
    a.add_argument("--sheet")

    def registry_args(p):
        p.add_argument("--deed", help="registry page image: the deed id (or plan sheet id) it is a page of")
        p.add_argument("--image-page", dest="image_page", type=int, help="registry page image: its page, from 1")
        p.add_argument("--query", type=_query, help="registry search page: the form's fields as submitted, "
                                                    "a JSON object keyed by their labels on the page")
        p.add_argument("--document", action="store_true",
                       help="with --deed: the whole document as the registry served it (a multi-page TIFF), "
                            "from which one TIFF per page is derived")

    registry_args(a)
    g = sub.add_parser("get", help="print the saved copy of a URL on disk, restoring it from the bucket if needed")
    g.add_argument("url")
    w = sub.add_parser("where", help="print the cache root, or where the saved copy of a URL (or of a registry "
                                     "page or search) is in it")
    w.add_argument("url", nargs="?")
    registry_args(w)
    sub.add_parser("upload", help="send every listed copy the bucket lacks")
    v = sub.add_parser("verify", help="check every listed copy against the bucket (size and sha256)")
    how = v.add_mutually_exclusive_group()
    how.add_argument("--download", action="store_true", help="also download each object and re-hash it")
    how.add_argument("--local", action="store_true", help="re-hash the local cache's copies instead")
    e = sub.add_parser("evict", help="free the local cache of copies the bucket holds")
    which = e.add_mutually_exclusive_group(required=True)
    which.add_argument("--older-than", type=float, metavar="DAYS", help="only copies not used in DAYS days")
    which.add_argument("--all", action="store_true")
    which.add_argument("--to-cap", action="store_true",
                       help="least recently used copies first, until the cache is at most the cap "
                            "(config source_cache_cap_gb), keeping the copies in-progress beads and builds use")
    e.add_argument("--cap-gb", type=float, help="with --to-cap: the cap in GB instead of the config's")
    args = ap.parse_args(argv)
    store = Store()

    try:
        if args.cmd == "add" and args.document:
            if args.deed is None or args.image_page is not None or args.query is not None or args.sheet:
                print("--document goes with --deed only: the whole document, whose pages are derived from it",
                      file=sys.stderr)
                return 2
            try:
                rows = store.add_document(Path(args.file), args.url, args.group, args.dataset, args.title, args.deed)
            except ValueError as err:
                print(str(err), file=sys.stderr)
                return 1
            n = rows[0]["pages"]
            print(f"added {rows[0]['store_path']} sha256 {rows[0]['sha256']} ({n} {'page' if n == 1 else 'pages'})")
            for r in rows[1:]:
                print(f"  page {r['image_page']}: {r['store_path']} sha256 {r['sha256']}, derived")
            return 0
        if args.cmd == "add":
            try:
                res = store.add(Path(args.file), args.url, args.group, args.dataset, args.title, args.sheet,
                                deed=args.deed, image_page=args.image_page, query=args.query)
            except ValueError as err:
                print(str(err), file=sys.stderr)
                return 1
            print(f"added {res.row['store_path']} sha256 {res.row['sha256']}")
            return 0
        if args.cmd == "get":
            print(store.get(args.url))
            return 0
        if args.cmd == "upload":
            r = store.upload()
            for p in r["mismatches"]:
                print(f"MISMATCH (not sent) {p}")
            for p in r["missing"]:
                print(f"MISSING (not sent) {p}")
            print(f"{len(r['sent'])} copies sent ({r['bytes']} bytes, {_gb(r['bytes'])}), "
                  f"{r['already']} already in the bucket")
            return 1 if (r["mismatches"] or r["missing"]) else 0
        if args.cmd == "verify":
            r = store.verify(local=args.local, download=args.download)
            for p in r["mismatches"]:
                print(f"MISMATCH {p}")
            for p in r["missing"]:
                print(f"MISSING {p}")
            if args.local:
                print(f"{r['checked']} copies checked in the local cache, {len(r['mismatches'])} mismatches, "
                      f"{len(r['not_cached'])} not cached (in the bucket only)")
            else:
                print(f"{r['checked']} copies checked in the bucket, {len(r['mismatches'])} mismatches, "
                      f"{len(r['missing'])} missing")
            return 1 if (r["mismatches"] or r["missing"]) else 0
        if args.cmd == "evict" and args.to_cap:
            cap = int(args.cap_gb * 1e9) if args.cap_gb is not None else paths.source_cache_cap_bytes()
            keep = in_use(store.all_rows(), store.data_dir, in_progress_beads())
            r = store.evict_to_cap(cap, keep)
            for p in r["kept_not_in_bucket"]:
                print(f"KEPT (not in the bucket) {p}")
            whys: dict[str, int] = {}
            for p in r["in_use"]:
                whys[keep[p]] = whys.get(keep[p], 0) + 1
            for why, n in sorted(whys.items()):
                print(f"KEPT (in use) {n} {'copy' if n == 1 else 'copies'}: {why}")
            print(f"cache {store.root}: {_gb(r['before'])} before, {_gb(r['after'])} after, cap {_gb(r['cap'])}; "
                  f"{r['evicted']} copies evicted ({_gb(r['bytes'])}), {len(r['in_use'])} in use kept "
                  f"({_gb(r['in_use_bytes'])})")
            if r["over_cap"]:
                print("still over the cap: the copies in use, the copies the bucket lacks and the files no row "
                      "lists come to more than the cap", file=sys.stderr)
                return 1
            return 0
        if args.cmd == "evict":
            if args.cap_gb is not None:
                print("--cap-gb goes with --to-cap", file=sys.stderr)
                return 2
            r = store.evict(None if args.all else args.older_than)
            for p in r["kept_not_in_bucket"]:
                print(f"KEPT (not in the bucket) {p}")
            print(f"{r['evicted']} copies evicted, {r['bytes']} bytes freed ({_gb(r['bytes'])})")
            return 0
    except StoreError as err:
        print(str(err), file=sys.stderr)
        return 1
    if args.cmd == "where":
        if args.deed is not None or args.image_page is not None or args.query is not None or args.document:
            if args.url:
                print("give a URL, or --deed and --image-page, or --query; not both", file=sys.stderr)
                return 2
            if args.document and (args.deed is None or args.image_page is not None or args.query is not None):
                print("a registry document is looked up by --deed and --document together", file=sys.stderr)
                return 2
            if args.query is None and not args.document and (args.deed is None or args.image_page is None):
                print("a registry page image is looked up by --deed and --image-page together", file=sys.stderr)
                return 2
            try:
                hit = store.lookup_registry(deed=args.deed, image_page=args.image_page, query=args.query)
            except ValueError as err:
                print(str(err), file=sys.stderr)
                return 2
            if hit is None:
                print("not saved", file=sys.stderr)
                return 1
            print(store.root / hit["store_path"])
            return 0
        if not args.url:
            print(store.root)
            return 0
        p = store.where(args.url)
        if p is None:
            print(f"not saved: {args.url}", file=sys.stderr)
            return 1
        print(p)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
