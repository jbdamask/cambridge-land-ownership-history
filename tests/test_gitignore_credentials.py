"""The root .gitignore keeps credential files out of git, and nothing the
code needs (config/paths.json names the AWS profile, not a key)."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

CREDENTIAL_PATHS = [
    ".env",
    ".env.local",
    ".envrc",
    ".aws/credentials",
    "x.pem",
    "x.key",
    "credentials",
    "credentials.json",
    "infra/sandbox.tfvars",
    "landmap/.env",
]

KEPT_PATHS = [
    "config/paths.json",
    ".gitignore",
    "requirements.txt",
]


def _ignored(path):
    # --no-index: judge the path by the ignore rules alone, tracked or not.
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path],
        cwd=ROOT,
        capture_output=True,
    )
    if result.returncode not in (0, 1):
        pytest.fail(f"git check-ignore failed: {result.stderr.decode()}")
    return result.returncode == 0


@pytest.mark.parametrize("path", CREDENTIAL_PATHS)
def test_credential_file_is_ignored(path):
    assert _ignored(path), f"{path} is not git-ignored"


@pytest.mark.parametrize("path", KEPT_PATHS)
def test_needed_file_is_not_ignored(path):
    assert not _ignored(path), f"{path} is git-ignored but the code needs it"
