"""infinite-source/tools/land.py pushes a merge only when the fast tests pass on it, against a local bare remote."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAND = ROOT / "infinite-source" / "tools" / "land.py"
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=ENV, check=True).stdout.strip()


class Land(unittest.TestCase):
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
