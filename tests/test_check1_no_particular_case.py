"""Check 1: nothing about one particular case in the code.

Fails if any owner name of two or more words, any address or any area label, from the fixture or from
data/, or the city's placeholder owner text in tests/fixtures/forbidden.json, appears case-sensitively as a
whole string in landmap/ or web/ (web/vendor/ excepted, as code nobody here wrote).
"""
import csv
import json
from pathlib import Path

from landmap import paths

ROOT = paths.ROOT
FIX = Path(__file__).parent / "fixtures"
DATA_DIRS = [FIX / "data", paths.DATA_DIR]
CODE_DIRS = [ROOT / "landmap", ROOT / "web"]
SKIP = [ROOT / "web" / "vendor"]


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _names(values) -> set[str]:
    return {v.strip() for v in values if v and len(v.split()) >= 2}


def _case_strings() -> dict[str, str]:
    """Each string the code must not hold, with where it came from."""
    out: dict[str, str] = {}

    def add(values, where):
        for v in values:
            if v and v.strip():
                out.setdefault(v.strip(), where)

    for d in DATA_DIRS:
        for p in sorted(d.glob("areas/*.geojson")):
            add([f["properties"].get("label") for f in _load(p)["features"]], str(p))
        for p in sorted(d.glob("transcription/*/lots.geojson")):
            add(_names(f["properties"].get("name") for f in _load(p)["features"]), str(p))
        for p in sorted(d.glob("deeds/*.json")):
            deed = _load(p)
            add(_names((deed.get("grantors") or []) + (deed.get("grantees") or [])), str(p))
    # the today fixture's city rows: owners and addresses as the city spells them
    for r in (json.loads(l) for l in (FIX / "data" / "manifest" / "city.jsonl").read_text(encoding="utf-8").splitlines() if l):
        if r["store_path"].endswith(".csv"):
            with open(FIX / "store" / r["store_path"], encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            add(_names(x.get("Owner_Name") for x in rows), r["store_path"])
            add(_names(x.get("Owner_CoOwnerName") for x in rows), r["store_path"])
            add([x.get("Address") for x in rows], r["store_path"])
    add(_load(FIX / "forbidden.json")["placeholder_owner_texts"], "tests/fixtures/forbidden.json")
    return out


def _code_files() -> list[Path]:
    files = []
    for d in CODE_DIRS:
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if p.is_file() and not any(p.is_relative_to(s) for s in SKIP) and "__pycache__" not in p.parts:
                files.append(p)
    return files


def test_the_scan_has_cases_and_code_to_scan():
    strings = _case_strings()
    assert len(strings) > 20
    for p in sorted((FIX / "data" / "transcription").glob("*/lots.geojson")):
        assert _names(f["properties"]["name"] for f in _load(p)["features"]) <= set(strings)
    assert any(p.suffix == ".py" for p in _code_files())


def test_no_owner_address_or_area_label_appears_in_the_code():
    strings = _case_strings()
    found = []
    for p in _code_files():
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # images and other binary files hold no text to scan
        for s, where in strings.items():
            if s in text:
                found.append(f"{p.relative_to(ROOT)} holds {s!r} (from {where})")
    assert not found, "\n".join(found)
