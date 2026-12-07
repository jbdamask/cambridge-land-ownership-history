"""make live: serve a map that rebuilds itself as work lands on main.

  .venv/bin/python -m landmap.live [--home DIR] [--every SECONDS] [--port N] [--open] [--store DIR]

It keeps its own checkout of main at <home>/checkout: a git worktree of this repo, detached, which nothing
else uses, so it never touches the shared checkout. Every --every seconds (default 120) it fetches
origin/main. On a commit it has not built, it moves the checkout there, runs the build from that checkout
into a fresh folder <home>/builds/<commit>/build, copies the checkout's web/ beside it, writes
build/version.json {commit, subject, built_at}, and only then points the link <home>/current at the new
folder (os.replace on a link, one step), so the server never serves a half-written build. A build that
fails, or writes no eras.json, keeps the last good one on show, prints why and saves the output to
<home>/last-failed.log; that commit is not tried again. The two newest builds are kept, older ones removed.

It serves <home>/current/web and <home>/current/build with landmap.serve, on the same port rules as make
run, and /data/ from <home>/checkout/data, so a crop (a repo path the owner card loads at "/" + path)
committed after live started is there as soon as its commit is checked out. The page reads /build/version.json every 30 s and picks up a new build in place (web/js/live.js).
Default home: ~/.cambridge-land-ownership-history/live/. Ctrl+C stops it.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from landmap import paths, serve

HOME = Path("~/.cambridge-land-ownership-history/live").expanduser()
# Run from the checkout, so the build is the checkout's own code and data; {out} is the folder to fill
BUILD_CMD = [sys.executable, "-m", "landmap.build", "--out", "{out}"]
KEEP = 2  # builds kept on disk: the one on show and the one before it


def _now() -> str:
    return dt.datetime.now().strftime("%H:%M:%S")


class Live:
    """One checkout of <remote>/<branch> and the builds made from it, under home."""

    def __init__(self, repo: Path, home: Path, remote: str = "origin", branch: str = "main",
                 build_cmd: list[str] | None = None, log=print):
        self.repo = Path(repo)
        self.home = Path(home)
        self.remote = remote
        self.branch = branch
        self.build_cmd = build_cmd or BUILD_CMD
        self.log = log
        self.checkout = self.home / "checkout"
        self.builds = self.home / "builds"
        self.current = self.home / "current"
        self.failed: str | None = None  # the last commit whose build failed; not tried again

    # ---------- git ----------

    def _git(self, *args: str, cwd: Path | None = None) -> str:
        r = subprocess.run(["git", *args], cwd=cwd or self.checkout, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
        return r.stdout.strip()

    def _fetch(self) -> str:
        """Fetch <remote>/<branch>; return its commit."""
        where = self.checkout if (self.checkout / ".git").exists() else self.repo
        self._git("fetch", "--quiet", self.remote, self.branch, cwd=where)
        return self._git("rev-parse", f"{self.remote}/{self.branch}", cwd=where)

    def _ensure_checkout(self, commit: str) -> None:
        if (self.checkout / ".git").exists():
            return
        self.home.mkdir(parents=True, exist_ok=True)
        self._git("worktree", "add", "--quiet", "--detach", str(self.checkout), commit, cwd=self.repo)
        self.log(f"{_now()} made the live checkout {self.checkout}")

    # ---------- builds ----------

    def version(self) -> dict | None:
        """build/version.json of the build on show, or None."""
        try:
            return json.loads((self.current / "build" / "version.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def check(self) -> str:
        """One round: fetch, and build and swap in a new commit. Returns "unchanged", "built" or "failed"."""
        try:
            commit = self._fetch()
        except RuntimeError as err:
            self.log(f"{_now()} could not fetch {self.remote}/{self.branch}; still serving the last build. {err}")
            return "failed"
        shown = (self.version() or {}).get("commit")
        if commit in (shown, self.failed):
            return "unchanged"
        try:
            self._ensure_checkout(commit)
            self._git("checkout", "--quiet", "--detach", commit)
            subject = self._git("log", "-1", "--format=%s", commit)
        except RuntimeError as err:
            self.failed = commit
            self.log(f"{_now()} could not check out {commit[:12]}; still serving the last build. {err}")
            return "failed"
        self.log(f"{_now()} building {commit[:12]} {subject}")
        t0 = time.monotonic()
        folder = self.builds / commit[:12]
        part = self.builds / f"{commit[:12]}.part"
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        out = part / "build"
        cmd = [a.replace("{out}", str(out)) for a in self.build_cmd]
        r = subprocess.run(cmd, cwd=self.checkout, capture_output=True, text=True)
        why = None
        if r.returncode:
            why = f"the build exited with {r.returncode}"
        elif not (out / "eras.json").is_file():
            why = "the build wrote no eras.json"
        if why:
            self.failed = commit
            text = f"{commit} {subject}\n$ {' '.join(cmd)}\n\n{r.stdout}\n{r.stderr}"
            (self.home / "last-failed.log").write_text(text, encoding="utf-8")
            tail = "\n".join((r.stderr or r.stdout).strip().splitlines()[-15:])
            shutil.rmtree(part, ignore_errors=True)
            self.log(f"{_now()} build of {commit[:12]} failed: {why}; still serving "
                     f"{(shown or 'nothing')[:12]}. Output in {self.home / 'last-failed.log'}; its end:\n{tail}")
            return "failed"
        shutil.copytree(self.checkout / "web", part / "web")
        version = {"commit": commit, "subject": subject,
                   "built_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        (out / "version.json").write_text(json.dumps(version) + "\n", encoding="utf-8")
        shutil.rmtree(folder, ignore_errors=True)
        os.rename(part, folder)
        self._swap(folder)
        self.failed = None
        self._prune(folder)
        self.log(f"{_now()} serving {commit[:12]} {subject} (built in {time.monotonic() - t0:.0f} s)")
        return "built"

    def _swap(self, folder: Path) -> None:
        nxt = self.home / "current.next"
        if nxt.is_symlink() or nxt.exists():
            nxt.unlink()
        os.symlink(os.path.relpath(folder, self.home), nxt)
        os.replace(nxt, self.current)  # one step: a request sees the old build or the new one

    def _prune(self, keep: Path) -> None:
        done = [p for p in self.builds.iterdir() if p.is_dir() and not p.name.endswith(".part")]
        done.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        kept = [keep] + [p for p in done if p != keep][:KEEP - 1]
        for p in done:
            if p not in kept:
                shutil.rmtree(p, ignore_errors=True)

    def server(self, port: int, store: Path, quiet: bool = True):
        """landmap.serve.bind on the build on show, with /data/ from this checkout's data/ (not the data/ of
        the tree make live was started from), so crops follow main."""
        return serve.bind(port, self.current / "web", self.current / "build", store, quiet=quiet,
                          data=self.checkout / "data")

    def watch(self, every: float, stop: threading.Event) -> None:
        while not stop.wait(every):
            try:
                self.check()
            except Exception as err:  # keep watching; the last good build stays on show
                self.log(f"{_now()} the live check failed: {err!r}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.live", description=__doc__.split("\n")[0])
    ap.add_argument("--home", type=Path, default=HOME, help=f"where the checkout and builds live (default {HOME})")
    ap.add_argument("--every", type=float, default=120, help="seconds between fetches (default 120)")
    ap.add_argument("--port", type=int, default=8765, help="port to listen on; 0 takes a free one (default 8765)")
    ap.add_argument("--open", action="store_true", help="open the map in the default browser")
    ap.add_argument("--store", type=Path, default=None, help="source store (default: config/paths.json)")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--branch", default="main")
    args = ap.parse_args(argv)
    store = args.store or paths.source_store()
    live = Live(paths.ROOT, args.home.expanduser(), args.remote, args.branch, log=lambda s: print(s, flush=True))
    print(f"Checking {args.remote}/{args.branch} every {args.every:.0f} s into {live.home}.", flush=True)
    live.check()  # the first build, before serving, unless the last one is still current
    if live.version() is None:
        print("No build to serve yet: the page shows nothing until a commit on main builds.", flush=True)
    server = live.server(args.port, store)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Serving {url}\nPress Ctrl+C to stop.", flush=True)
    stop = threading.Event()
    threading.Thread(target=live.watch, args=(args.every, stop), daemon=True).start()
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
