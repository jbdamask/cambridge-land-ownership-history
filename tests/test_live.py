"""make live (landmap/live.py) on a fixture repo: a new commit on origin/main is built once and swapped in
whole, the server follows the swap, and a failing build keeps the last good one on show.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from landmap import serve
from landmap.live import Live

# A stand-in for the build: fails when the commit holds a file FAIL, else writes eras.json naming the
# commit's marker.txt
BUILD_PY = """import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
if pathlib.Path("FAIL").exists():
    sys.exit("the build failed on purpose")
out.mkdir(parents=True, exist_ok=True)
(out / "eras.json").write_text(json.dumps({"eras": [], "marker": pathlib.Path("marker.txt").read_text()}))
"""

ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "fixture", "GIT_COMMITTER_NAME": "fixture",
       "GIT_AUTHOR_EMAIL": "", "GIT_COMMITTER_EMAIL": ""}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True, capture_output=True, text=True).stdout.strip()


def commit(work: Path, message: str, files: dict[str, str | None]) -> str:
    for name, text in files.items():
        if text is None:
            (work / name).unlink()
        else:
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            (work / name).write_text(text, encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", message)
    git(work, "push", "-q", "origin", "HEAD:main")
    return git(work, "rev-parse", "HEAD")


def fixture(tmp_path: Path):
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    work = tmp_path / "work"
    git(tmp_path, "clone", "-q", str(origin), str(work))
    first = commit(work, "First build", {"build.py": BUILD_PY, "marker.txt": "one", "web/index.html": "<p>one</p>"})
    repo = tmp_path / "repo"  # the shared checkout make live is started from
    git(tmp_path, "clone", "-q", str(origin), str(repo))
    logs: list[str] = []
    live = Live(repo, tmp_path / "home", build_cmd=[sys.executable, "build.py", "{out}"], log=logs.append)
    return work, repo, live, logs, first


def get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode("utf-8")


def test_a_new_commit_is_built_once_and_swapped_in_and_a_failed_build_keeps_the_old_one(tmp_path):
    work, repo, live, logs, first = fixture(tmp_path)

    assert live.check() == "built"
    v = live.version()
    assert v["commit"] == first and v["subject"] == "First build" and v["built_at"]
    assert json.loads((live.current / "build" / "eras.json").read_text())["marker"] == "one"
    assert (live.current / "web" / "index.html").read_text() == "<p>one</p>"
    # its own checkout: the shared one is not moved or written to
    assert live.checkout.is_dir() and git(repo, "status", "--porcelain") == ""
    assert live.check() == "unchanged"
    assert len(list(live.builds.iterdir())) == 1

    server = serve.make_server(0, live.current / "web", live.current / "build", tmp_path)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        assert json.loads(get(base + "build/version.json"))["commit"] == first
        assert get(base) == "<p>one</p>"

        second = commit(work, "Second build", {"marker.txt": "two", "web/index.html": "<p>two</p>"})
        assert live.check() == "built"
        assert live.check() == "unchanged"  # one rebuild per commit
        assert live.version()["commit"] == second and live.version()["subject"] == "Second build"
        # the running server follows the swap, page and build together
        assert json.loads(get(base + "build/version.json"))["commit"] == second
        assert json.loads(get(base + "build/eras.json"))["marker"] == "two"
        assert get(base) == "<p>two</p>"

        commit(work, "Break the build", {"FAIL": "x", "marker.txt": "three"})
        assert live.check() == "failed"
        assert live.version()["commit"] == second
        assert json.loads(get(base + "build/eras.json"))["marker"] == "two"
        assert "failed on purpose" in logs[-1] and "still serving" in logs[-1]
        assert "failed on purpose" in (live.home / "last-failed.log").read_text()
        assert live.check() == "unchanged"  # the failed commit is not tried again
        assert not list(live.builds.glob("*.part"))

        fixed = commit(work, "Fix the build", {"FAIL": None})
        assert live.check() == "built"
        assert json.loads(get(base + "build/eras.json"))["marker"] == "three"
        assert live.version()["commit"] == fixed
        assert len(list(live.builds.iterdir())) == 2  # the one on show and the one before
    finally:
        server.shutdown()
        server.server_close()


def test_a_crop_committed_after_live_started_is_served_under_data(tmp_path):
    # the owner card loads a built source's crop at "/" + its repo path (web/js/sources.js crop())
    work, repo, live, logs, first = fixture(tmp_path)
    old = "data/transcription/1873/crops/a.png"
    commit(work, "A crop", {old: "crop a"})
    assert live.check() == "built"

    server = live.server(0, tmp_path)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        assert get(base + old) == "crop a"
        new = "data/deeds/crops/b.png"
        assert not (repo / new).exists()  # not in the tree make live was started from
        commit(work, "A crop after live started", {new: "crop b"})
        assert live.check() == "built"
        assert get(base + new) == "crop b"
        assert get(base + old) == "crop a"
        assert get(base) == "<p>one</p>"  # the page still comes from the build on show
    finally:
        server.shutdown()
        server.server_close()
