#!/usr/bin/env python3
"""Land committed work on main: lock, merge main, run the fast tests on the merge, push only if they pass.

  python3 infinite-source/tools/land.py              from the root of the tree whose HEAD holds your commits
  python3 infinite-source/tools/land.py --dry-run    everything except the push (lands alone, joins no batch)

Why: an agent that pushes by hand can push after a failed or stale test run, and agents landing at once queue
behind each other re-merging. This takes one lock per repo (in the git directory every worktree shares), so
landings go one at a time, and every push is of a merge that passed the fast tests.

Steps: refuse if tracked files have uncommitted changes; refuse if a commit to land carries Claude or Anthropic
attribution lines; refuse if a commit to land adds a secret on a text line (an AWS key id, an AWS secret key or session
token, a private key block), naming sha, file, line and kind but never the value; join the queue; take the lock (waits up to --wait seconds); fetch and merge <remote>/<main>
(a conflict is aborted and left to you); merge the batch (below); run the team's tests (infinite-source/tests,
when present) and the project's fast tests on the merged tree; push HEAD to <remote>/<main>; release the lock.
A push rejected because main moved is retried from the merge, up to three times.
Exit codes: 0 landed, 1 tests failed, 2 refused (dirty tree, attribution, secret, merge conflict, lock timeout,
push failed).

Batch rule: every lander, after its own refusals, writes a queue file (its HEAD sha, tree and pid) in the shared
git directory. Whoever holds the lock merges its own HEAD and then, in queue order, every queued sha whose lander
is still running; a sha that conflicts, carries attribution lines or adds a secret is skipped and left to its lander. One test
run covers the whole batch. Pass: one push lands them all, and each lander in it exits 0 saying
"landed in batch <sha>" without testing or pushing again. Fail: the holder drops the batch and lands its own
work alone, so one bad commit can neither block nor slip past the others; they take the lock in turn.
A queue file whose lander has died is ignored and removed.

The fast tests are `fast_tests` in infinite-source/project.json. When it is "auto" or empty, the command is found
on the merged tree: package.json's test script, pytest or unittest for Python, cargo, go, or a Makefile `test`
target, in that order. A repo with no tests of its own yet lands on the team's tests alone, and says so.
"""
from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project  # noqa: E402

ATTRIBUTION = re.compile(r"co-authored-by:[^\n]*(claude|anthropic)|claude-session:|generated with \[claude code\]", re.I)
POLL = 1.0  # seconds between looks at the lock and at this lander's queue file

# Secrets an added line must never carry. Each is (kind, pattern); a match is reported by kind, never by value.
B64 = r"A-Za-z0-9/+="
SECRET_NAME = r"aws_?secret_?access_?key|aws_?session_?token|secret_?access_?key|session_?token"
SECRETS = [
    ("AWS access key id", re.compile(r"(?<![A-Z0-9])(AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])")),
    ("AWS secret key or session token assignment",
     re.compile(rf"(?i)({SECRET_NAME})[\"']?\s*(=|:|=>)\s*[\"']?[{B64}]{{16,}}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY[A-Z ]*-----")),
]
SECRET_40 = re.compile(rf"(?<![{B64}])[{B64}]{{40}}(?![{B64}])")  # AWS secret access keys are 40 characters
SECRET_NAMED = re.compile(r"(?i)secret.?access.?key|session.?token|aws.{0,20}secret")
MAX_SHOWN = 20


def secrets(top: Path, span: str) -> list[tuple[str, str, int, str]]:
    """(sha, file, line, kind) for each secret on a line added by a commit in span; text files only, values never kept."""
    r = subprocess.run(["git", "-c", "core.quotePath=false", "log", "-p", "-U0", "--no-color", "--no-ext-diff",
                        "--no-textconv", "--format=%x00%H", span], cwd=top, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    found: list[tuple[str, str, int, str]] = []
    sha, path, n, in_hunk, prev = "", "", 0, False, ""
    for line in r.stdout.splitlines():
        if line.startswith("\x00"):
            sha, path, in_hunk = line[1:].strip(), "", False
        elif line.startswith("diff --git "):
            path, in_hunk = "", False
        elif not in_hunk and line.startswith("+++ "):
            p = line[4:].strip().strip('"')
            path = p[2:] if p.startswith("b/") else p
        elif line.startswith("@@"):
            m = re.match(r"@@ -\S+ \+(\d+)", line)
            n, in_hunk, prev = (int(m.group(1)) if m else 0), True, ""
        elif in_hunk and line.startswith("+"):
            text = line[1:]
            kinds = [kind for kind, rx in SECRETS if rx.search(text)]
            if not kinds and any(re.search(r"[^0-9a-f]", t) for t in SECRET_40.findall(text)) \
                    and (SECRET_NAMED.search(text) or SECRET_NAMED.search(prev)):
                kinds = ["40-character AWS secret next to its name"]
            found += [(sha, path, n, k) for k in kinds]
            prev, n = text, n + 1
        elif in_hunk and line.startswith(" "):
            prev, n = line[1:], n + 1
    return found


def refused(top: Path, span: str) -> bool:
    """Say why and return True when a commit in span carries attribution lines or adds a secret."""
    if ATTRIBUTION.search(git("log", "--format=%B%x00", span, cwd=top).stdout):
        say("a commit to land carries Claude or Anthropic attribution lines; amend or revert it first")
        return True
    found = secrets(top, span)
    if not found:
        return False
    say("refused: a commit to land adds a secret (values are not shown):")
    for sha, path, n, kind in found[:MAX_SHOWN]:
        say(f"  {sha[:9]} {path}:{n}: {kind}")
    if len(found) > MAX_SHOWN:
        say(f"  ... and {len(found) - MAX_SHOWN} more")
    say("take it out of the commits (git revert, or a fresh commit without it on a new branch), rotate the key, "
        "and land again")
    return True


def git(*args: str, cwd: Path, check: bool = False) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r


def detect_tests(top: Path) -> str | None:
    """The project's test command, found from its files, or None when it has no tests yet."""
    pkg = top / "package.json"
    if pkg.is_file():
        try:
            script = (json.loads(pkg.read_text(encoding="utf-8")).get("scripts") or {}).get("test", "")
        except (ValueError, AttributeError):
            script = ""
        if script and "no test specified" not in script:
            return "npm test --silent"
    if (top / "tests").is_dir() or any((top / f).is_file() for f in ("pytest.ini", "conftest.py")):
        if importlib.util.find_spec("pytest"):
            return f"{sys.executable} -m pytest -q"
        if (top / "tests").is_dir():
            return f"{sys.executable} -m unittest discover -q -s tests"
    if (top / "Cargo.toml").is_file():
        return "cargo test -q"
    if (top / "go.mod").is_file():
        return "go test ./..."
    make = top / "Makefile"
    if make.is_file() and re.search(r"^test\s*:", make.read_text(encoding="utf-8", errors="replace"), re.M):
        return "make test"
    return None


def say(msg: str) -> None:
    print(f"land: {msg}", flush=True)


def common_dir(top: Path) -> Path:
    common = Path(git("rev-parse", "--git-common-dir", cwd=top, check=True).stdout.strip())
    return common if common.is_absolute() else (top / common).resolve()


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OverflowError, ValueError):
        return False
    return True


def read_entry(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def queued(queue: Path, mine: Path | None) -> list[tuple[Path, dict]]:
    """The other landers waiting, in queue order. Entries of dead landers are removed and left out."""
    out = []
    for p in sorted(queue.glob("*.json")) if queue.is_dir() else []:
        if p == mine:
            continue
        e = read_entry(p)
        if not e or not isinstance(e.get("pid"), int) or not e.get("sha"):
            continue
        if not alive(e["pid"]):
            try:
                p.unlink()
            except OSError:
                pass
            continue
        if not e.get("landed"):
            out.append((p, e))
    return out


def mark_landed(path: Path, sha: str) -> None:
    e = read_entry(path)
    if e is None:
        return  # its lander already left
    e["landed"] = sha
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(e), encoding="utf-8")
    os.replace(tmp, path)


def landed_in_batch(top: Path, mine: Path | None) -> str | None:
    """The batch sha, when another lander pushed this tree's HEAD for it."""
    e = read_entry(mine) if mine else None
    sha = (e or {}).get("landed")
    if sha and git("merge-base", "--is-ancestor", "HEAD", sha, cwd=top).returncode == 0:
        return sha
    return None


def lock(top: Path, wait: int, mine: Path | None = None):
    """The held lock file, None on timeout, or the batch sha (a str) when this lander was landed while waiting."""
    f = open(common_dir(top) / "infinite-source-land.lock", "a+")
    deadline = time.time() + wait
    told = False
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except BlockingIOError:
            done = landed_in_batch(top, mine)
            if done:
                f.close()
                return done
            if time.time() > deadline:
                f.close()
                return None
            if not told:
                say("another landing holds the lock; waiting (it may land this tree in its batch)")
                told = True
            time.sleep(POLL)


def run_tests(top: Path, fixed: str) -> int:
    """0 when the team's tests and the fast tests pass on the tree, else 1."""
    if (top / "infinite-source" / "tests").is_dir():
        say("running the team's tests on the merge: python3 -m unittest discover -s infinite-source/tests")
        h = subprocess.run([sys.executable, "-m", "unittest", "discover", "-q", "-s", "infinite-source/tests"], cwd=top)
        if h.returncode != 0:
            say("the team's tests failed; nothing was pushed")
            return 1
    tests = fixed or detect_tests(top)
    if tests:
        say(f"running the fast tests on the merge: {tests}")
        t = subprocess.run(tests, shell=True, cwd=top)
        if t.returncode == 5 and "pytest" in tests and not fixed:
            say("pytest found no tests yet; landing on the team's tests")
        elif t.returncode != 0:
            say(f"the fast tests failed (exit {t.returncode}); nothing was pushed")
            return 1
    else:
        say("no project tests found yet (no package.json test script, tests/ folder, Cargo.toml, go.mod "
            "or Makefile test target); landing on the team's tests alone")
    return 0


def merge_batch(top: Path, target: str, queue: Path, mine: Path | None) -> list[tuple[Path, dict]]:
    """Merge every waiting lander's sha into HEAD, in queue order; skip the ones that conflict or carry attribution."""
    members = []
    for p, e in queued(queue, mine):
        sha, where = e["sha"], e.get("worktree", "?")
        if git("cat-file", "-e", f"{sha}^{{commit}}", cwd=top).returncode != 0:
            continue
        if git("merge-base", "--is-ancestor", sha, target, cwd=top).returncode == 0:
            continue  # already on main; its lander will see that itself
        if ATTRIBUTION.search(git("log", "--format=%B%x00", f"{target}..{sha}", cwd=top).stdout):
            say(f"batch: skipped {sha[:9]} ({where}): it carries attribution lines")
            continue
        if secrets(top, f"{target}..{sha}"):
            say(f"batch: skipped {sha[:9]} ({where}): it adds a secret; its lander is refused")
            continue
        if git("merge", "--no-edit", sha, cwd=top).returncode != 0:
            git("merge", "--abort", cwd=top)
            say(f"batch: skipped {sha[:9]} ({where}): it conflicts; its lander lands it alone")
            continue
        members.append((p, e))
    return members


def land(top: Path, a, remote: str, main_branch: str, fixed: str, queue: Path, mine: Path | None) -> int:
    target = f"{remote}/{main_branch}"
    orig = git("rev-parse", "HEAD", cwd=top, check=True).stdout.strip()
    batch = mine is not None
    tries = 0
    while tries < 3:
        if git("rev-parse", "HEAD", cwd=top).stdout.strip() != orig:
            git("reset", "-q", "--hard", orig, cwd=top, check=True)  # drop the last try's merges; only our own work stays
        if git("fetch", remote, cwd=top).returncode != 0:
            say(f"git fetch {remote} failed")
            return 2
        has_main = git("rev-parse", "--verify", "--quiet", target, cwd=top).returncode == 0
        span = f"{target}..HEAD" if has_main else "HEAD"
        if refused(top, span):
            return 2
        if not git("rev-list", span, cwd=top).stdout.strip():
            say(f"nothing to land: HEAD is already on {target}")
            return 0
        if has_main:
            m = git("merge", "--no-edit", target, cwd=top)
            if m.returncode != 0:
                git("merge", "--abort", cwd=top)
                say(f"merging {target} conflicts; merge it yourself (git merge {target}), keep both sides' work, "
                    "commit, and land again")
                return 2
        members = merge_batch(top, target, queue, mine) if batch and has_main else []
        if members:
            say(f"batch: testing this tree with {len(members)} other queued landing(s): "
                + ", ".join(f"{e['sha'][:9]} ({e.get('worktree', '?')})" for _, e in members))
        if run_tests(top, fixed) != 0:
            if members:
                say("the batch failed its tests; dropping the batch and landing this tree alone")
                batch = False
                continue
            return 1
        if a.dry_run:
            say("dry run: tests passed; not pushing")
            return 0
        p = git("push", remote, f"HEAD:{main_branch}", cwd=top)
        if p.returncode == 0:
            sha = git("rev-parse", "HEAD", cwd=top).stdout.strip()
            for path, _ in members:
                mark_landed(path, sha)
            say(f"landed {sha[:9]} on {target}" + (f" with {len(members)} queued landing(s)" if members else ""))
            return 0
        if "rejected" not in p.stderr and "fetch first" not in p.stderr:
            say("push failed: " + p.stderr.strip()[-300:])
            return 2
        say("main moved during the landing; merging again")
        tries += 1
    say("main kept moving; three tries failed")
    return 2


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--wait", type=int, default=1800, help="seconds to wait for the lock")
    a = ap.parse_args(argv)
    top = Path(git("rev-parse", "--show-toplevel", cwd=Path.cwd(), check=True).stdout.strip())
    cfg = project.config(top) or project.config()
    remote, main_branch = cfg.get("remote", "origin"), cfg.get("main_branch", "main")
    fixed = str(cfg.get("fast_tests") or "").strip()
    fixed = "" if fixed.lower() == "auto" else fixed
    if git("status", "--porcelain", "--untracked-files=no", cwd=top).stdout.strip():
        say("tracked files have uncommitted changes: commit your own files first (git add <paths>; git commit)")
        return 2
    target = f"{remote}/{main_branch}"
    known = git("rev-parse", "--verify", "--quiet", target, cwd=top).returncode == 0
    if refused(top, f"{target}..HEAD" if known else "HEAD"):
        return 2
    queue = common_dir(top) / "infinite-source-land-queue"
    mine = None
    if a.dry_run:
        waiting = queued(queue, None)
        if waiting:
            say(f"dry run: {len(waiting)} other landing(s) queued; a real landing would test them with this tree")
    else:
        queue.mkdir(exist_ok=True)
        head = git("rev-parse", "HEAD", cwd=top, check=True).stdout.strip()
        mine = queue / f"{time.time_ns()}-{os.getpid()}.json"
        mine.write_text(json.dumps({"sha": head, "worktree": str(top), "pid": os.getpid()}), encoding="utf-8")
    try:
        held = lock(top, a.wait, mine)
        if isinstance(held, str):
            say(f"landed in batch {held[:9]} on {target}")
            return 0
        if held is None:
            say(f"the lock was held for over {a.wait} s; try again, or ask the lead what is landing")
            return 2
        try:
            done = landed_in_batch(top, mine)
            if done:
                say(f"landed in batch {done[:9]} on {target}")
                return 0
            return land(top, a, remote, main_branch, fixed, queue, mine)
        finally:
            fcntl.flock(held, fcntl.LOCK_UN)
            held.close()
    finally:
        if mine is not None:
            try:
                mine.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
