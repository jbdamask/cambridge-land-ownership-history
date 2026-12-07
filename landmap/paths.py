"""Where things live: the repo's data and build folders, and the source store outside the repo.

The source store path comes from config/paths.json (key source_store). The environment variable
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


if __name__ == "__main__":
    print(source_store())
