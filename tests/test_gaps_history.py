"""A gap is closed, never deleted, and what it said stays readable (docs/DATA.md "Gap log"; acceptance 29).

Reads every committed version of data/gaps/gaps.jsonl in git and fails if a gap id from an earlier commit
is gone from the log now, or if a row's history now is not its earlier history with events added at the end.
"""
import copy
import json
import shutil
import subprocess

import pytest

from landmap import gaps as G
from landmap import paths

LOG = "data/gaps/gaps.jsonl"


def _git(*args):
    return subprocess.run(["git", "-C", str(paths.ROOT), *args], capture_output=True, text=True, timeout=60)


def _parse(text):
    rows = []
    for line in text.splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def test_no_gap_id_is_gone_and_no_history_was_rewritten():
    if shutil.which("git") is None or _git("rev-parse", "--git-dir").returncode != 0:
        pytest.skip("no git history to read")
    log = _git("log", "--format=%H", "--", LOG)
    assert log.returncode == 0, log.stderr
    now, problems = G.read_rows(paths.ROOT / LOG)
    assert not problems
    found = []
    for sha in log.stdout.split():
        shown = _git("show", f"{sha}:{LOG}")
        if shown.returncode != 0:  # the commit removed the file: every id it held before is checked at its parent
            continue
        found.extend(G.history_problems(_parse(shown.stdout), now, f"commit {sha[:10]}"))
    assert not found, "\n".join(found)


def _row(rid, *events):
    return {"type": "Feature", "geometry": None, "properties": {"id": rid, "history": list(events)}}


OPEN = {"date": "2026-12-07", "status": "open", "by": "e-a", "how": None, "sources": []}
CLOSED = {"date": "2026-12-08", "status": "closed", "by": "e-b", "how": "source_found", "sources": ["x:1"]}


def test_events_added_at_the_end_and_new_rows_pass():
    old = [_row("gap-a", OPEN), _row("gap-b", OPEN)]
    new = [_row("gap-a", OPEN, CLOSED), _row("gap-b", OPEN), _row("gap-c", OPEN)]
    assert G.history_problems(old, new, "then") == []


def test_a_gone_id_fails():
    old = [_row("gap-a", OPEN), _row("gap-b", OPEN)]
    assert G.history_problems(old, [_row("gap-a", OPEN)], "then") == ["gap-b: in the log at then, gone now"]


def test_an_edited_or_dropped_event_fails():
    old = [_row("gap-a", OPEN, CLOSED)]
    edited = copy.deepcopy(CLOSED)
    edited["sources"] = ["x:2"]
    for new_history in ([OPEN, edited], [OPEN], [CLOSED, OPEN], [OPEN, OPEN, CLOSED]):
        problems = G.history_problems(old, [_row("gap-a", *new_history)], "then")
        assert problems == ["gap-a: history changed since then rather than added to"], new_history
