"""infinite-source/tools/land.py pushes a merge only when the fast tests pass on it, against a local bare remote."""
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAND = ROOT / "infinite-source" / "tools" / "land.py"
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=ENV, check=True).stdout.strip()


class Repo(unittest.TestCase):
    """A work clone of a local bare remote, with land.py and the fast tests (`test -s ok`) committed on main."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.remote = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.remote))
        self.work = self.tmp / "work"
        git(self.tmp, "clone", "-q", str(self.remote), str(self.work))
        git(self.work, "checkout", "-q", "-b", "main")
        (self.work / "infinite-source" / "tools").mkdir(parents=True)
        for f in ("land.py", "project.py"):
            shutil.copy(ROOT / "infinite-source" / "tools" / f, self.work / "infinite-source" / "tools" / f)
        (self.work / "ok").write_text("1")
        self.config("test -s ok")
        git(self.work, "add", ".")
        git(self.work, "commit", "-q", "-m", "start")
        git(self.work, "push", "-q", "origin", "HEAD:main")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def config(self, tests):
        (self.work / "infinite-source" / "project.json").write_text(json.dumps({"slug": "t", "fast_tests": tests}))

    def land(self):
        return subprocess.run([sys.executable, str(self.work / "infinite-source/tools/land.py"), "--wait", "5"], cwd=self.work,
                              capture_output=True, text=True, env=ENV)

    def remote_head(self):
        return git(self.remote, "rev-parse", "main")


class Land(Repo):
    def test_failing_tests_push_nothing_and_passing_tests_push(self):
        before = self.remote_head()
        (self.work / "ok").write_text("")  # the fast tests (`test -s ok`) now fail
        git(self.work, "commit", "-q", "-am", "break it")
        r = self.land()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("nothing was pushed", r.stdout)
        self.assertEqual(self.remote_head(), before)
        (self.work / "ok").write_text("2")
        git(self.work, "commit", "-q", "-am", "fix it")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.remote_head(), git(self.work, "rev-parse", "HEAD"))

    def test_main_that_moved_is_merged_before_the_tests(self):
        other = self.tmp / "other"
        git(self.tmp, "clone", "-q", str(self.remote), str(other))
        (other / "theirs").write_text("x")
        git(other, "add", "theirs")
        git(other, "commit", "-q", "-m", "theirs")
        git(other, "push", "-q", "origin", "HEAD:main")
        (self.work / "mine").write_text("y")
        git(self.work, "add", "mine")
        git(self.work, "commit", "-q", "-m", "mine")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        files = git(self.remote, "ls-tree", "--name-only", "main").split()
        self.assertIn("theirs", files)
        self.assertIn("mine", files)

    def test_attribution_and_a_dirty_tree_are_refused(self):
        (self.work / "a").write_text("1")
        git(self.work, "add", "a")
        git(self.work, "commit", "-q", "-m", "a\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
        self.assertEqual(self.land().returncode, 2)
        git(self.work, "reset", "-q", "--soft", "HEAD~1")
        git(self.work, "commit", "-q", "-m", "a")
        (self.work / "ok").write_text("dirty")
        self.assertEqual(self.land().returncode, 2)


    def test_auto_finds_the_projects_tests_and_lands_without_any(self):
        self.config("auto")
        (self.work / "x").write_text("1")
        git(self.work, "add", ".")
        git(self.work, "commit", "-q", "-m", "no project tests yet")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("no project tests found yet", r.stdout)
        (self.work / "Makefile").write_text("test:\n\ttest -s ok\n")
        (self.work / "ok").write_text("")
        git(self.work, "add", ".")
        git(self.work, "commit", "-q", "-m", "a failing make test")
        before = self.remote_head()
        r = self.land()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("running the fast tests on the merge: make test", r.stdout)
        self.assertEqual(self.remote_head(), before)


# Secrets built from pieces, so this file itself never holds one and lands clean. The key id and secret are AWS's own
# published examples (docs.aws.amazon.com, "Managing access keys"), which must be refused like real ones.
EXAMPLE_KEY_ID = "AKIA" + "IOSFODNN7EXAMPLE"
EXAMPLE_SECRET = "wJalrXUtnFEMI/K7MDENG/" + "bPxRfiCYEXAMPLEKEY"
SECRET_LINES = {
    "AWS access key id": ("aws_access_key_id = " + EXAMPLE_KEY_ID, EXAMPLE_KEY_ID),
    "temporary key id": ("key: AS" + "IA" + "Z" * 4 + "7" * 12, "AS" + "IA" + "Z" * 4 + "7" * 12),
    "secret key assignment": ("aws_secret" + "_access_key = " + EXAMPLE_SECRET, EXAMPLE_SECRET),
    "session token assignment": ("AWS_SESSION" + "_TOKEN=" + "FwoGZXIvYXdzE" + "Ab9" * 30, "FwoGZXIvYXdzE" + "Ab9" * 30),
    "JSON secret": ('{"SecretAccess' + 'Key": "' + EXAMPLE_SECRET + '"}', EXAMPLE_SECRET),
    "40 characters under the name": ("# aws secret for staging\n" + EXAMPLE_SECRET, EXAMPLE_SECRET),
    "private key block": ("-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow" + "IBAAKCAQEA" * 4, "MIIEow" + "IBAAKCAQEA" * 4),
    "OpenSSH private key block": ("-----BEGIN " + "OPENSSH PRIVATE KEY-----", "OPENSSH PRIVATE"),
}


class Secrets(Repo):
    """A commit adding a secret is refused with exit 2, naming sha, file, line and kind but never the value."""

    def commit_secret(self, text, name="conf.txt"):
        (self.work / name).write_text("first line\nsecond line\n" + text + "\nlast line\n")
        git(self.work, "add", name)
        git(self.work, "commit", "-q", "-m", "add " + name)
        return git(self.work, "rev-parse", "HEAD")

    def test_each_pattern_is_refused_and_its_value_never_printed(self):
        before = self.remote_head()
        for label, (text, value) in SECRET_LINES.items():
            with self.subTest(label):
                sha = self.commit_secret(text)
                r = self.land()
                out = r.stdout + r.stderr
                self.assertEqual(r.returncode, 2, out)
                self.assertEqual(self.remote_head(), before)
                self.assertIn(sha[:9], out)
                line = 4 if label.startswith("40") else 3  # the secret's line; the 40 characters sit under their name
                self.assertIn(f"conf.txt:{line}:", out)
                self.assertNotIn(value, out)
                git(self.work, "reset", "-q", "--hard", "HEAD~1")

    def test_aws_published_example_key_id_is_refused(self):
        sha = self.commit_secret(EXAMPLE_KEY_ID)
        r = self.land()
        out = r.stdout + r.stderr
        self.assertEqual(r.returncode, 2, out)
        self.assertIn(f"{sha[:9]} conf.txt:3: AWS access key id", out)
        self.assertNotIn(EXAMPLE_KEY_ID, out)

    def test_a_secret_in_an_earlier_commit_is_refused_too(self):
        sha = self.commit_secret(EXAMPLE_KEY_ID)
        (self.work / "later").write_text("clean")
        git(self.work, "add", "later")
        git(self.work, "commit", "-q", "-m", "later, clean")
        r = self.land()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(sha[:9], r.stdout)

    def test_clean_commits_land(self):
        (self.work / "conf.txt").write_text(
            "aws_secret" + "_access_key = os.environ['AWS_SECRET" + "_ACCESS_KEY']\n"
            "session_token = response['Credentials']['SessionToken']\n"
            "commit " + "0123456789abcdef" * 2 + "01234567 next to aws secret notes\n")
        git(self.work, "add", "conf.txt")
        git(self.work, "commit", "-q", "-m", "clean config")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.remote_head(), git(self.work, "rev-parse", "HEAD"))

    def test_binary_files_are_not_scanned(self):
        (self.work / "blob.bin").write_bytes(b"\x00\x01" + EXAMPLE_KEY_ID.encode() + b"\x00")
        git(self.work, "add", "blob.bin")
        git(self.work, "commit", "-q", "-m", "binary")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Batch(Repo):
    """Landers queued behind the lock land together on one test run; a bad or conflicting one never lands."""

    def setUp(self):
        super().setUp()
        self.runs = self.tmp / "runs"
        self.config(f"echo run >> {self.runs} && test -s ok")
        git(self.work, "commit", "-q", "-am", "count test runs")
        git(self.work, "push", "-q", "origin", "HEAD:main")
        self.queue = self.work / ".git" / "infinite-source-land-queue"

    def tree(self, name, files):
        path = self.tmp / name
        git(self.work, "worktree", "add", "-q", "-b", name, str(path), "main")
        for f, text in files.items():
            (path / f).write_text(text)
        git(path, "add", ".")
        git(path, "commit", "-q", "-m", name)
        return path

    def queue_up(self, trees):
        """Start one lander per tree while the test holds the lock, wait until all are queued, then let go."""
        held = open(self.work / ".git" / "infinite-source-land.lock", "a+")
        fcntl.flock(held, fcntl.LOCK_EX)
        procs = []
        try:
            for t in trees:
                procs.append(subprocess.Popen([sys.executable, str(t / "infinite-source/tools/land.py"), "--wait", "60"],
                                              cwd=t, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV))
                deadline = time.time() + 20
                while len(list(self.queue.glob("*.json"))) < len(procs) and time.time() < deadline:
                    time.sleep(0.05)  # one at a time, so the queue order is the start order
            self.assertEqual(len(list(self.queue.glob("*.json"))), len(trees))
        finally:
            fcntl.flock(held, fcntl.LOCK_UN)
            held.close()
        outs = [p.communicate(timeout=120)[0] for p in procs]
        return [(p.returncode, o) for p, o in zip(procs, outs)]

    def run_count(self):
        return len(self.runs.read_text().splitlines()) if self.runs.exists() else 0

    def on_main(self):
        return git(self.remote, "ls-tree", "--name-only", "main").split()

    def check_one_run_lands(self, n):
        trees = [self.tree(f"b{i}", {f"f{i}": "x"}) for i in range(n)]
        results = self.queue_up(trees)
        out = "\n".join(o for _, o in results)
        self.assertEqual([rc for rc, _ in results], [0] * n, out)
        self.assertEqual(self.run_count(), 1, out)
        self.assertEqual(out.count("landed in batch"), n - 1, out)
        for i in range(n):
            self.assertIn(f"f{i}", self.on_main())
        self.assertEqual(list(self.queue.glob("*.json")), [])

    def test_two_queued_landers_land_with_one_test_run(self):
        self.check_one_run_lands(2)

    def test_three_queued_landers_land_with_one_test_run(self):
        self.check_one_run_lands(3)

    def test_a_failing_member_never_lands_and_the_good_ones_still_do(self):
        trees = [self.tree("good1", {"g1": "x"}), self.tree("bad", {"ok": ""}), self.tree("good2", {"g2": "x"})]
        results = self.queue_up(trees)
        out = "\n".join(o for _, o in results)
        self.assertEqual([rc for rc, _ in results], [0, 1, 0], out)
        self.assertIn("the batch failed its tests", out)
        self.assertIn("g1", self.on_main())
        self.assertIn("g2", self.on_main())
        self.assertEqual(git(self.remote, "show", "main:ok"), "1")

    def test_a_conflicting_member_is_skipped_and_left_to_its_lander(self):
        trees = [self.tree("a", {"same": "a"}), self.tree("b", {"same": "b"}), self.tree("c", {"c": "x"})]
        results = self.queue_up(trees)
        out = "\n".join(o for _, o in results)
        self.assertEqual(sorted(rc for rc, _ in results[:2]), [0, 2], out)
        self.assertEqual(results[2][0], 0, out)
        self.assertIn("it conflicts; its lander lands it alone", out)
        self.assertIn("c", self.on_main())
        self.assertEqual(self.run_count(), 1, out)

    def test_a_queued_member_adding_a_secret_is_skipped(self):
        leaky = self.tree("leaky", {"leak": "x = " + EXAMPLE_KEY_ID})
        good = self.tree("good", {"g": "x"})
        waiter = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])  # stands in for a live lander
        try:
            self.queue.mkdir(exist_ok=True)
            for i, t in enumerate((leaky, good)):
                (self.queue / f"{i}-{waiter.pid}.json").write_text(
                    json.dumps({"sha": git(t, "rev-parse", "HEAD"), "worktree": str(t), "pid": waiter.pid}))
            (self.work / "mine").write_text("y")
            git(self.work, "add", "mine")
            git(self.work, "commit", "-q", "-m", "mine")
            r = self.land()
        finally:
            waiter.kill()
            waiter.wait()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("it adds a secret", r.stdout)
        self.assertNotIn(EXAMPLE_KEY_ID, r.stdout + r.stderr)
        self.assertIn("mine", self.on_main())
        self.assertIn("g", self.on_main())
        self.assertNotIn("leak", self.on_main())
        self.assertEqual(self.run_count(), 1, r.stdout)

    def test_a_dead_landers_queue_file_is_ignored(self):
        ghost = self.tree("ghost", {"ghost": "x"})
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.queue.mkdir(exist_ok=True)
        stale = self.queue / f"0-{dead.pid}.json"
        stale.write_text(json.dumps({"sha": git(ghost, "rev-parse", "HEAD"), "worktree": str(ghost), "pid": dead.pid}))
        (self.work / "mine").write_text("y")
        git(self.work, "add", "mine")
        git(self.work, "commit", "-q", "-m", "mine")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("batch", r.stdout)
        self.assertIn("mine", self.on_main())
        self.assertNotIn("ghost", self.on_main())
        self.assertFalse(stale.exists())


class Detect(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        sys.path.insert(0, str(ROOT / "infinite-source" / "tools"))
        import land
        self.detect = land.detect_tests

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_each_kind_of_project(self):
        self.assertIsNone(self.detect(self.tmp))
        (self.tmp / "package.json").write_text(json.dumps({"scripts": {"test": "echo \"Error: no test specified\" && exit 1"}}))
        self.assertIsNone(self.detect(self.tmp))
        (self.tmp / "package.json").write_text(json.dumps({"scripts": {"test": "vitest run"}}))
        self.assertEqual(self.detect(self.tmp), "npm test --silent")
        (self.tmp / "package.json").unlink()
        (self.tmp / "tests").mkdir()
        self.assertRegex(self.detect(self.tmp), r"-m (pytest -q|unittest discover -q -s tests)$")
        (self.tmp / "tests").rmdir()
        (self.tmp / "go.mod").write_text("module x")
        self.assertEqual(self.detect(self.tmp), "go test ./...")

if __name__ == "__main__":
    unittest.main()
