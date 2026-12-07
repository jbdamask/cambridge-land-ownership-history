#!/usr/bin/env python3
"""The landing gate's tests (make test-land): the whole project suite, less two slow parts the change cannot touch.

  python3 tools/land_gate.py              run them
  python3 tools/land_gate.py --dry-run    print what changed, what is skipped and the pytest command; run nothing
  python3 tools/land_gate.py --base REF   compare with REF instead of origin/main

land.py merges origin/main into the tree and then runs `fast_tests` (infinite-source/project.json), which is
`make test-land`. The files that differ between this tree (working copy, untracked files included) and
origin/main are the files the landing changes. From them:

  tests/browser            runs only when a changed file is under web/ or tests/browser/, or is
                           landmap/serve.py or requirements.txt (which pins Playwright)
  tests marked needs_store runs only when a changed file is under data/manifest/ or starts with landmap/store

Everything else always runs. When the diff cannot be read (no origin/main, not a git tree), everything runs.
`make test` still runs the whole suite, and GitHub Actions runs it on every push to main (less needs_store,
since the real source store is not there: .github/workflows/tests.yml).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BROWSER = ("web/", "tests/browser/", "landmap/serve.py", "requirements.txt")
STORE = ("data/manifest/", "landmap/store")


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def changed(base: str) -> list[str] | None:
    """Paths that differ from base, tracked or untracked; None when git cannot say."""
    diff = _git("diff", "--name-only", base, "--")
    if diff.returncode != 0:
        return None
    extra = _git("ls-files", "--others", "--exclude-standard")
    return sorted(set(diff.stdout.split()) | set(extra.stdout.split()))


def _touches(files: list[str], prefixes: tuple[str, ...]) -> bool:
    return any(f.startswith(p) for f in files for p in prefixes)


def pytest_args(files: list[str] | None) -> tuple[list[str], list[str]]:
    """(pytest arguments, what is skipped and why) for these changed files."""
    args, skipped = ["-q", "-n", "auto"], []
    if files is not None and not _touches(files, BROWSER):
        args.append("--ignore=tests/browser")
        skipped.append("tests/browser (nothing under web/, tests/browser/, landmap/serve.py or requirements.txt changed)")
    if files is not None and not _touches(files, STORE):
        args += ["-m", "not needs_store"]
        skipped.append("needs_store tests (nothing under data/manifest/ or landmap/store* changed)")
    return args + ["tests"], skipped


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    files = changed(a.base)
    args, skipped = pytest_args(files)
    if files is None:
        print(f"test-land: cannot diff against {a.base}; running every test")
    else:
        print(f"test-land: {len(files)} file(s) differ from {a.base}")
    for s in skipped:
        print(f"test-land: skipping {s}; make test runs them")
    cmd = [sys.executable, "-m", "pytest", *args]
    print("test-land: " + " ".join(cmd[1:]))
    if a.dry_run:
        return 0
    sys.stdout.flush()
    return subprocess.run(cmd, cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())
