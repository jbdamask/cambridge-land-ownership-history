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

CLI:
  .venv/bin/python -m landmap.store add <file> <url> <group> --dataset <id> --title <title> [--sheet <id>]
  .venv/bin/python -m landmap.store get <url>
  .venv/bin/python -m landmap.store where [<url>]
  .venv/bin/python -m landmap.store upload
  .venv/bin/python -m landmap.store verify [--download | --local]
  .venv/bin/python -m landmap.store evict (--older-than DAYS | --all)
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
    ) -> Result:
        """Register a file saved through the Claude in Chrome extension (via: chrome).

        The file is copied into the cache at <group>/<dataset>/<its name> unless it is already
        there, then uploaded to the bucket.
        """
        path = Path(path).resolve()
        hit = self.lookup(url)
        if hit is not None:
            raise ValueError(f"already listed: {url} -> {hit['store_path']}")
        body = path.read_bytes()
        root = self.root.resolve()
        if path.is_relative_to(root):
            rel = path.relative_to(root).as_posix()
        else:
            rel = self._free_path(group, dataset, path.name, body)
            dest = self.root / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
        when = fetched_at or _utc(datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).timestamp())
        row = _row(url, when, body, rel, dataset, sheet, title, "chrome")
        self._record(group, row)
        self._send(row)
        return Result(self.root / rel, row, requested=False)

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

    def where(self, url: str) -> Path | None:
        hit = self.lookup(url)
        return self.root / hit["store_path"] if hit else None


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
        f.write(json.dumps({k: row.get(k) for k in ROW_FIELDS}, ensure_ascii=False) + "\n")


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
    g = sub.add_parser("get", help="print the saved copy of a URL on disk, restoring it from the bucket if needed")
    g.add_argument("url")
    w = sub.add_parser("where", help="print the cache root, or where the saved copy of a URL goes in it")
    w.add_argument("url", nargs="?")
    sub.add_parser("upload", help="send every listed copy the bucket lacks")
    v = sub.add_parser("verify", help="check every listed copy against the bucket (size and sha256)")
    how = v.add_mutually_exclusive_group()
    how.add_argument("--download", action="store_true", help="also download each object and re-hash it")
    how.add_argument("--local", action="store_true", help="re-hash the local cache's copies instead")
    e = sub.add_parser("evict", help="free the local cache of copies the bucket holds")
    which = e.add_mutually_exclusive_group(required=True)
    which.add_argument("--older-than", type=float, metavar="DAYS", help="only copies not used in DAYS days")
    which.add_argument("--all", action="store_true")
    args = ap.parse_args(argv)
    store = Store()

    try:
        if args.cmd == "add":
            res = store.add(Path(args.file), args.url, args.group, args.dataset, args.title, args.sheet)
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
        if args.cmd == "evict":
            r = store.evict(None if args.all else args.older_than)
            for p in r["kept_not_in_bucket"]:
                print(f"KEPT (not in the bucket) {p}")
            print(f"{r['evicted']} copies evicted, {r['bytes']} bytes freed ({_gb(r['bytes'])})")
            return 0
    except StoreError as err:
        print(str(err), file=sys.stderr)
        return 1
    if args.cmd == "where":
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
