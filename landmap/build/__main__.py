"""The one build command: every build module in order, into build/ (docs/DATA.md "Build interface").

  .venv/bin/python -m landmap.build [--data DIR] [--store DIR] [--out DIR]

Defaults: data/, the source store of config/paths.json, build/. The modules run in the order the data
contract gives; one not written yet is named as skipped, never left out silently. Then it prints the era
list with each era's counts, and the counts of the hex tiles, the search index and the rule 8 rows.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import sys
import time
from collections import Counter
from pathlib import Path

from landmap import paths
from landmap.build import geo

MODULES = ["today", "city_eras", "details", "eras", "deeds", "city_links", "colors", "hex", "search", "overlap",
           "card"]


def run(data_dir: Path, store_dir: Path, out_dir: Path, log=print) -> list[str]:
    """Run every module that exists; return the names of those skipped."""
    skipped = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in MODULES:
        full = f"landmap.build.{name}"
        if importlib.util.find_spec(full) is None:
            log(f"{name}: skipped, no module {full} yet")
            skipped.append(name)
            continue
        t0 = time.monotonic()
        importlib.import_module(full).build(data_dir, store_dir, out_dir)
        log(f"{name}: built in {time.monotonic() - t0:.1f} s")
    return skipped


def counts(out_dir: Path) -> list[str]:
    lines = ["", "Eras, in order:"]
    for e in geo.era_list(out_dir):
        d = geo.era_dir(out_dir, e["era"])
        feats = geo.features(out_dir, e["era"])
        c = Counter((f["properties"]["kind"], f["properties"]["shade"]) for f in feats)
        owners = geo.load(d / "owners.json") or {}
        hexes = geo.load(d / "hex.json") or {}
        lines.append(
            f"  {e['era']:>6}  {e['kind']:<5} {e['title']}: "
            + (f"{c[('lot', 'owner')]} lots with owners ({len(owners)} owner records), "
               f"{c[('lot', 'condo')]} condominium lots, {c[('lot', 'fog')]} fog lots, "
               f"{c[('ground', 'fog')]} fog ground, "
               f"{c[('lot', 'not_yet_transcribed')] + c[('ground', 'not_yet_transcribed')]} not yet transcribed, "
               f"{len(hexes)} hex tiles drawn" if d.is_dir() else "not built"))
    grid = (geo.load(out_dir / "hex" / "grid.geojson") or {}).get("features", [])
    search = geo.load(out_dir / "search.json") or {}
    ov = geo.load(out_dir / "overlap.json") or {}
    owners = search.get("owners", [])
    lines += ["", f"Hex tiles: {len(grid)}",
              f"Search: {len(search.get('addresses', []))} addresses, {len(search.get('streets', []))} streets, "
              f"{len(owners)} owner spellings ({sum(o['same_name_not_confirmed'] for o in owners)} in more than one era)",
              f"Rule 8: {len(ov)} of today's lots list lots of a past era, "
              f"{sum(len(r) for e in ov.values() for r in e.values())} rows in all"]
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.build", description=__doc__.split("\n")[0])
    ap.add_argument("--data", type=Path, default=paths.DATA_DIR)
    ap.add_argument("--store", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=paths.BUILD_DIR)
    args = ap.parse_args(argv)
    store = args.store or paths.source_store()
    print(f"data: {args.data}\nstore: {store}\nout: {args.out}")
    run(args.data, store, args.out)
    print("\n".join(counts(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
