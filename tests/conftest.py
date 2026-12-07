import pytest

from landmap import store as store_mod


class _NoAWS:
    """Stands in for the S3 bucket in every test: no test touches AWS."""

    def _refuse(self, *a, **k):
        raise AssertionError("a test reached the real S3 bucket; pass a fake bucket to Store")

    head = put = download = _refuse


@pytest.fixture(autouse=True)
def _no_aws(monkeypatch):
    monkeypatch.setattr(store_mod, "default_bucket", lambda: _NoAWS())
