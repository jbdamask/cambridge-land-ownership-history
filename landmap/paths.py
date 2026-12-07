"""Where things live: the repo's data and build folders, and the source store outside the repo.

The source store is kept in an S3 bucket (config keys source_bucket, source_region, source_profile)
with one local cache on this machine, shared by every worktree. The cache path comes from
config/paths.json (key source_store). The environment variable
CAMBRIDGE_SOURCE_STORE overrides it, so tests can point at a fixture store. A leading ~ is expanded;
a relative path is taken from the repo root.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "paths.json"
DATA_DIR = ROOT / "data"
BUILD_DIR = ROOT / "build"
ENV_VAR = "CAMBRIDGE_SOURCE_STORE"


def _resolve(raw: str) -> Path:
    p = Path(raw).expanduser()
    return p if p.is_absolute() else (ROOT / p)


def source_store(config: Path | None = None) -> Path:
    """The source store root: CAMBRIDGE_SOURCE_STORE when set, else source_store in config/paths.json."""
    override = os.environ.get(ENV_VAR, "").strip()
    if override:
        return _resolve(override)
    cfg = json.loads((config or CONFIG).read_text(encoding="utf-8"))
    return _resolve(cfg["source_store"])


DEFAULT_CACHE_CAP_GB = 5.0


def source_cache_cap_bytes(config: Path | None = None) -> int:
    """The local cache's cap in bytes: source_cache_cap_gb in config/paths.json (GB of 10^9 bytes), else 5 GB.
    `python -m landmap.store evict --to-cap` evicts down to it."""
    cfg = json.loads((config or CONFIG).read_text(encoding="utf-8"))
    return int(float(cfg.get("source_cache_cap_gb", DEFAULT_CACHE_CAP_GB)) * 1e9)


def source_bucket(config: Path | None = None) -> dict:
    """The source store's bucket on S3: {"bucket", "region", "profile"} from config/paths.json.

    profile is the AWS profile whose credentials reach the bucket; no key is ever in the repo.
    """
    cfg = json.loads((config or CONFIG).read_text(encoding="utf-8"))
    return {
        "bucket": cfg["source_bucket"],
        "region": cfg.get("source_region"),
        "profile": cfg.get("source_profile"),
    }


if __name__ == "__main__":
    print(source_store())
