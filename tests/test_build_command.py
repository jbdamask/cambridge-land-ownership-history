"""The one build command on the fixture: it exits 0, writes every built file docs/DATA.md names whose
module exists, and prints the era list with counts.
"""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

from landmap import paths
from landmap.build import __main__ as B

FIX = Path(__file__).parent / "fixtures"


def _table() -> list[tuple[str, str]]:
    """(file, written by) for each row of docs/DATA.md's table of built files."""
    text = (paths.ROOT / "docs" / "DATA.md").read_text(encoding="utf-8")
    body = text.split("| File | Written by | Holds |", 1)[1].split("\n\n", 1)[0]
    return [(m.group(1), m.group(2)) for m in re.finditer(r"^\| `([^`]+)` \| ([^|]+) \|", body, re.M)]


def _exists(name: str) -> bool:
    return importlib.util.find_spec(f"landmap.build.{name}") is not None


def test_the_build_command_writes_every_built_file(tmp_path):
    out = tmp_path / "build"
    r = subprocess.run([sys.executable, "-m", "landmap.build", "--data", str(FIX / "data"),
                        "--store", str(FIX / "store"), "--out", str(out)],
                       cwd=paths.ROOT, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    eras = json.loads((out / "eras.json").read_text(encoding="utf-8"))["eras"]
    for e in eras:
        assert e["era"] in r.stdout
    writer = {"atlas": "eras", "deed": "deeds", "city": "city_eras"}
    table = _table()
    assert {f for f, _ in table} >= {"eras.json", "hex/grid.geojson", "eras/<era>/hex.json", "search.json", "overlap.json"}
    for f, by in table:
        modules = [m for m in re.findall(r"[a-z_]+", by) if m in B.MODULES]
        if "<era>" in f:
            for e in eras:
                mod = "today" if e["era"] == "today" else writer[e["kind"]]
                if _exists(mod) and _exists(modules[-1] if f.endswith("hex.json") else mod):
                    assert (out / f.replace("<era>", e["era"])).is_file(), (f, e["era"])
        elif "<" in f:
            # one file per sheet or deed page used: the fixture shows owners from atlas sheets only
            if f.startswith("sheets/") and _exists(modules[0]):
                assert list((out / "sheets").glob("*.jpg")), f
        elif modules and _exists(modules[0]):
            assert (out / f).is_file(), f
