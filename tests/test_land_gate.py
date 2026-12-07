"""make test-land (tools/land_gate.py): browser tests only when web code changed, needs_store tests only when
the store code or manifest changed, everything when the diff cannot be read."""
import importlib.util
import subprocess
import sys

from landmap import paths

_spec = importlib.util.spec_from_file_location("land_gate", paths.ROOT / "tools" / "land_gate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)


def test_a_data_only_change_skips_the_browser_and_store_tests():
    args, skipped = gate.pytest_args(["data/sheets/1903/1903-p19.json", "data/gaps/gaps.jsonl"])
    assert "--ignore=tests/browser" in args
    assert args[args.index("-m") + 1] == "not needs_store"
    assert args[-1] == "tests" and len(skipped) == 2


def test_a_web_change_runs_the_browser_tests():
    for f in ("web/app.js", "landmap/serve.py", "tests/browser/test_shell.py", "requirements.txt"):
        args, _ = gate.pytest_args(["data/x.json", f])
        assert "--ignore=tests/browser" not in args, f


def test_a_store_change_runs_the_needs_store_tests():
    for f in ("landmap/store.py", "landmap/store/__init__.py", "data/manifest/1903.jsonl"):
        args, _ = gate.pytest_args([f])
        assert "-m" not in args, f


def test_no_diff_runs_everything():
    args, skipped = gate.pytest_args(None)
    assert args == ["-q", "-n", "auto", "tests"] and skipped == []


def test_dry_run_prints_the_command_and_runs_nothing():
    r = subprocess.run([sys.executable, str(paths.ROOT / "tools" / "land_gate.py"), "--dry-run",
                        "--base", "no-such-ref-xyz"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0
    assert "running every test" in r.stdout and "-m pytest -q -n auto tests" in r.stdout
