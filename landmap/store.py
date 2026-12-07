"""The source store: every raw file is fetched once, saved outside the repo, and listed in a manifest.

Manifests are the committed files data/manifest/<group>.jsonl (docs/DATA.md "Manifest"). The store
also keeps its own ledger, <store>/ledger.jsonl, with the same rows: worktrees share one store but
each has its own data/, so a copy saved by an agent whose manifest has not landed yet is still
found, and its row is copied into this tree's manifest instead of fetching again.

fetch() looks the URL up in every manifest and in the ledger first, and returns the saved copy with
no request when one exists. Otherwise it waits until at least PACE_SECONDS have passed since the
last request made by anyone using this store (a lock file in the store holds that time, so agents
running side by side share the pace), fetches, saves and records the row.

CLI:
  .venv/bin/python -m landmap.store add <file> <url> <group> --dataset <id> --title <title> [--sheet <id>]
  .venv/bin/python -m landmap.store verify
  .venv/bin/python -m landmap.store where [<url>]
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urlparse

from landmap import paths

PACE_SECONDS = 5.0
LOCK_NAME = ".fetch.lock"
LEDGER_NAME = "ledger.jsonl"
USER_AGENT = "cambridge-land-ownership-history harvest (one request every 5 s; each URL fetched once)"
ROW_FIELDS = ("url", "fetched_at", "sha256", "bytes", "store_path", "dataset", "sheet", "title", "via")

# A fetcher takes a URL and returns (body bytes, response headers).
Fetcher = Callable[[str], "tuple[bytes, dict[str, str]]"]


@dataclass
class Result:
    path: Path  # absolute path of the saved copy
    row: dict
    requested: bool  # True when this call made a request


class Store:
    def __init__(
        self,
        root: Path | None = None,
        data_dir: Path | None = None,
        fetcher: Fetcher | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        pace: float = PACE_SECONDS,
    ):
        self.root = Path(root) if root else paths.source_store()
        self.data_dir = Path(data_dir) if data_dir else paths.DATA_DIR
        self.fetcher = fetcher or http_fetch
        self.clock = clock
        self.sleep = sleep
        self.pace = pace
        self.requests = 0  # requests made through this Store object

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
        return Result(dest, row, requested=True)

    def _saved(self, url: str, group: str) -> Result | None:
        """The saved copy of url with no request, or None. A row found only in the store's ledger
        (saved from another tree) is copied into this tree's manifest for the group."""
        hit = self.lookup(url)
        if hit is None:
            return None
        if not any(r == hit for r in self.rows()):
            self._record(group, hit, ledger=False)
        return Result(self.root / hit["store_path"], hit, requested=False)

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

        The file is copied into the store at <group>/<dataset>/<its name> unless it is already there.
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

    # ---- checking --------------------------------------------------------
    def verify(self) -> dict:
        """Re-hash every listed copy. Returns counts and the store paths that failed."""
        checked, mismatched, missing = 0, [], []
        for row in self.rows():
            p = self.root / row["store_path"]
            checked += 1
            if not p.is_file():
                missing.append(row["store_path"])
            elif _sha256_file(p) != row["sha256"] or p.stat().st_size != row["bytes"]:
                mismatched.append(row["store_path"])
        return {"checked": checked, "mismatches": mismatched, "missing": missing}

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
    sub.add_parser("verify", help="re-hash every listed copy")
    w = sub.add_parser("where", help="print the store root, or the saved copy of a URL")
    w.add_argument("url", nargs="?")
    args = ap.parse_args(argv)
    store = Store()

    if args.cmd == "add":
        res = store.add(Path(args.file), args.url, args.group, args.dataset, args.title, args.sheet)
        print(f"added {res.row['store_path']} sha256 {res.row['sha256']}")
        return 0
    if args.cmd == "verify":
        r = store.verify()
        for p in r["mismatches"]:
            print(f"MISMATCH {p}")
        for p in r["missing"]:
            print(f"MISSING {p}")
        print(f"{r['checked']} copies checked, {len(r['mismatches'])} mismatches, {len(r['missing'])} missing")
        return 1 if (r["mismatches"] or r["missing"]) else 0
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
