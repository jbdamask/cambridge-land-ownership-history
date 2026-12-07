"""The gap log's commands (docs/DATA.md "Gap log", "Commands"). Run from the repo root:

  .venv/bin/python -m landmap.gaps sync [--build DIR] [--data DIR] [--store DIR] [--by NAME]
      Opens, refreshes and closes the lot and ground rows from the built eras, with today's lots, addresses
      and neighborhoods (the saved city-neighborhoods copy in the source store). Writes gaps.jsonl only.
  .venv/bin/python -m landmap.gaps check [--build DIR]
      Fails when the log and the built eras disagree, or a row breaks the contract. Reads build/ and data/gaps/.
  .venv/bin/python -m landmap.gaps add <row file> [--by NAME]
      Adds a wider gap (id gap-<words>; scope area, era or source) with its first open event.
  .venv/bin/python -m landmap.gaps close <id> --how source_found --source <source id or URL> [--source ...]
      Closes a wider gap with the sources that filled it.
  .venv/bin/python -m landmap.gaps list [--era ERA] [--neighborhood NAME] [--closed] [--json]
      Prints the open gaps by era, then by today's neighborhood. Reads only gaps.jsonl and reasons.json.

Every command takes --gaps DIR (default data/gaps/). Events are written by --by, else BEADS_ACTOR.
Each exits 1 with every failure listed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from landmap import gaps as G
from landmap import paths


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--gaps", type=Path, default=G.GAPS_DIR, help="the gap log folder (default data/gaps/)")
    ap = argparse.ArgumentParser(prog="python -m landmap.gaps", description="The gap log, data/gaps/.")
    sub = ap.add_subparsers(dest="command", required=True)

    s = sub.add_parser("sync", parents=[common], help="open, refresh and close lot and ground rows from the build")
    s.add_argument("--build", type=Path, default=paths.BUILD_DIR, help="the build folder (default build/)")
    s.add_argument("--data", type=Path, default=paths.DATA_DIR,
                   help="the data folder whose manifests name the saved copies (default data/)")
    s.add_argument("--store", type=Path, default=None, help="the source store (default config/paths.json's)")
    s.add_argument("--by", help="agent name (default BEADS_ACTOR)")

    c = sub.add_parser("check", parents=[common], help="check the log against the built eras")
    c.add_argument("--build", type=Path, default=paths.BUILD_DIR, help="the build folder (default build/)")

    a = sub.add_parser("add", parents=[common], help="add a wider gap from a row file")
    a.add_argument("row_file", type=Path)
    a.add_argument("--by", help="agent name (default BEADS_ACTOR)")

    cl = sub.add_parser("close", parents=[common], help="close a wider gap")
    cl.add_argument("id")
    cl.add_argument("--how", required=True, help=G.WIDER_HOW)
    cl.add_argument("--source", action="append", required=True, help="a source id or manifest URL; repeats")
    cl.add_argument("--by", help="agent name (default BEADS_ACTOR)")

    ls = sub.add_parser("list", parents=[common], help="list the open gaps")
    ls.add_argument("--era")
    ls.add_argument("--neighborhood")
    ls.add_argument("--closed", action="store_true", help="list closed gaps with the sources that filled each")
    ls.add_argument("--json", action="store_true", help="print the matching rows, one per line")
    return ap


def _fail(problems: list[str], what: str) -> int:
    print(f"{what}: {len(problems)} {'problem' if len(problems) == 1 else 'problems'}", file=sys.stderr)
    for p in problems:
        print(f"  {p}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    gaps_dir: Path = args.gaps
    try:
        if args.command == "sync":
            from landmap.gaps.sync import summary, sync
            done, problems = sync(gaps_dir, args.build, args.data, args.store, by=args.by)
            print(summary(done))
            if problems:
                return _fail(problems, "gap log sync left problems")
            return 0
        if args.command == "check":
            problems = G.check(gaps_dir, args.build)
            if problems:
                return _fail(problems, "gap log check failed")
            rows, _ = G.read_rows(gaps_dir / G.LOG)
            print(f"gap log check passed: {len(rows)} rows")
            return 0
        if args.command == "add":
            try:
                new = json.loads(args.row_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                return _fail([f"{args.row_file}: {e}"], "add refused")
            row = G.add(new, gaps_dir, by=args.by)
            print(f"added {row['properties']['id']} (open)")
            return 0
        if args.command == "close":
            row = G.close(args.id, args.source, gaps_dir, how=args.how, by=args.by)
            print(f"closed {row['properties']['id']}")
            return 0
        if args.command == "list":
            rows, problems = G.read_rows(gaps_dir / G.LOG)
            if problems:
                return _fail(problems, "list failed")
            if args.json:
                sys.stdout.write(G.as_json_lines(G.select(rows, args.era, args.neighborhood, args.closed)))
            else:
                sys.stdout.write(G.listing(rows, G.load_reasons(gaps_dir), args.era, args.neighborhood,
                                           args.closed))
            return 0
    except G.GapError as e:
        return _fail(e.problems, f"{args.command} refused")
    return 2


if __name__ == "__main__":
    sys.exit(main())
