"""Fixtures shared by more than one test file.

`_no_aws` (every test): the S3 bucket is replaced by a stand-in that fails the test if it is reached,
so no test touches AWS; a test that needs a bucket passes a fake one to Store, or takes `memory_bucket`, which
every Store made without a bucket then uses (a build module's, say).

`deeds_built`: the deed eras built from the fixture (tests/fixtures/make_deeds_fixture.py says what it holds),
after the modules that run before `deeds` in the one build command. A deed era borrows a line from the 2014
era's parcels as the city_eras module builds them. Until that module exists, the 2014 era is stood in for by
the today fixture's parcels under the same lot ids, so the lines can be tested; once it exists, the real 2014
fixture era is used.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from landmap import store as store_mod
from landmap.build import deeds, eras, today

FIX = Path(__file__).parent / "fixtures"
DATA = FIX / "data"
STORE = FIX / "store"


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "needs_store: reads the real source store; GitHub Actions deselects it (-m 'not needs_store') "
        "and make test-land runs it only when data/manifest/ or landmap/store* changed")


class _NoAWS:
    """Stands in for the S3 bucket in every test: no test touches AWS."""

    def _refuse(self, *a, **k):
        raise AssertionError("a test reached the real S3 bucket; pass a fake bucket to Store")

    head = put = download = _refuse


@pytest.fixture(autouse=True)
def _no_aws(monkeypatch):
    monkeypatch.setattr(store_mod, "default_bucket", lambda: _NoAWS())


class MemoryBucket:
    """The S3 bucket, in memory: object key -> bytes. Records each download."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.downloads: list[str] = []

    def head(self, key):
        body = self.objects.get(key)
        return None if body is None else {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}

    def put(self, key, path, sha256):
        body = Path(path).read_bytes()
        assert hashlib.sha256(body).hexdigest() == sha256  # S3 refuses a wrong checksum
        self.objects[key] = body

    def download(self, key, dest):
        self.downloads.append(key)
        Path(dest).write_bytes(self.objects[key])


@pytest.fixture
def memory_bucket(monkeypatch) -> MemoryBucket:
    """An empty in-memory bucket that every Store made without a bucket uses, in place of _no_aws's."""
    b = MemoryBucket()
    monkeypatch.setattr(store_mod, "default_bucket", lambda: b)
    return b


def _stand_in_2014(out: Path) -> None:
    feats = json.loads((out / "eras" / "today" / "lots.geojson").read_text(encoding="utf-8"))["features"]
    lots = [{"type": "Feature", "geometry": f["geometry"],
             "properties": {"kind": "lot", "lot": f["properties"]["lot"], "shade": "fog"}}
            for f in feats if f["properties"]["kind"] == "lot"]
    d = out / "eras" / deeds.LINE_2014
    d.mkdir(parents=True, exist_ok=True)
    (d / "lots.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": lots}), encoding="utf-8")


def build_deeds(data: Path, out: Path) -> Path:
    """Build today, the past city eras (or the 2014 stand-in), the atlas eras and the deed eras into out."""
    today.build(data, STORE, out)
    if importlib.util.find_spec("landmap.build.city_eras") is not None:
        importlib.import_module("landmap.build.city_eras").build(data, STORE, out)
    eras.build(data, STORE, out)
    if not (out / "eras" / deeds.LINE_2014 / "lots.geojson").is_file():
        _stand_in_2014(out)
    deeds.build(data, STORE, out)
    return out


@pytest.fixture(scope="session")
def deeds_built(tmp_path_factory) -> Path:
    return build_deeds(DATA, tmp_path_factory.mktemp("deeds-build"))


@pytest.fixture
def deeds_data_copy(tmp_path) -> Path:
    """A copy of the fixture data a test may change."""
    shutil.copytree(DATA, tmp_path / "data")
    return tmp_path / "data"
