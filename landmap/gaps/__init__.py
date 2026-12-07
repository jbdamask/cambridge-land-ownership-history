"""The gap log, data/gaps/ (docs/DATA.md "Gap log"; spec "The gap log").

gaps.jsonl holds one GeoJSON Feature per line, one per gap, in order of id. reasons.json gives each reason
code its sentence and where.json the places a record might still be for each code: codes, sentences and
places are data, never code. This module reads, checks and writes the log; __main__ is its command line.
A lot or ground row is opened and closed by sync alone; add and close handle the wider rows.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from landmap import paths

GAPS_DIR = paths.DATA_DIR / "gaps"
LOG = "gaps.jsonl"
REASONS = "reasons.json"
WHERE = "where.json"

FIELDS = ("id", "scope", "era", "years", "lot", "today_lots", "addresses", "neighborhoods", "reason",
          "searched", "might_exist", "history")
NOTE_SCOPES = ("lot", "ground")  # rows named after a fog note; only sync opens and closes them
WIDER_SCOPES = ("area", "era", "source")
SCOPES = NOTE_SCOPES + WIDER_SCOPES
NOTE_HOWS = ("owner_shown", "sheet_placed", "deed_found", "lot_retraced")
WIDER_HOW = "source_found"
SEARCHED_KEYS = ("dataset", "sheet", "book", "page", "title", "url", "result")
COMPARED_KEYS = ("dataset", "sheet", "book", "page", "url")  # what check compares with the fog note
MIGHT_KEYS = ("where", "what", "url", "checked")
EVENT_KEYS = ("date", "status", "by", "how", "sources")
GEOMETRY_TYPES = ("Polygon", "MultiPolygon")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WIDER_ID_RE = re.compile(r"^gap-[a-z0-9]+(-[a-z0-9]+)*$")
GROUND_SERIAL_RE = re.compile(r"^ground-\d{4}$")

ACROSS_ERAS = "Across eras"
NO_NEIGHBORHOOD = "No neighborhood"


class GapError(Exception):
    """A refused command. args[0] is the list of every reason it was refused."""

    def __init__(self, problems: list[str]):
        super().__init__(problems)
        self.problems = problems


# ---------------------------------------------------------------- reading and writing

def read_rows(log: Path) -> tuple[list[dict], list[str]]:
    """The rows of a gaps.jsonl file, and a problem for each line that is not a JSON object.
    A missing file is an empty log."""
    rows, problems = [], []
    if not log.exists():
        return rows, problems
    for n, line in enumerate(log.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            problems.append(f"{log.name} line {n}: not JSON ({e.msg})")
            continue
        if not isinstance(row, dict):
            problems.append(f"{log.name} line {n}: not a JSON object")
            continue
        rows.append(row)
    return rows, problems


def _ordered(row: dict) -> dict:
    props = row.get("properties") or {}
    ordered = {k: props[k] for k in FIELDS if k in props}
    ordered.update({k: v for k, v in props.items() if k not in ordered})
    return {"type": row.get("type"), "geometry": row.get("geometry"), "properties": ordered}


def write_rows(log: Path, rows: list[dict]) -> None:
    """Write the log: one row per line, in order of id, properties in the order docs/DATA.md gives them."""
    rows = sorted(rows, key=row_id)
    text = "".join(json.dumps(_ordered(r), ensure_ascii=False) + "\n" for r in rows)
    log.parent.mkdir(parents=True, exist_ok=True)
    tmp = log.with_name(log.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(log)


def load_reasons(gaps_dir: Path) -> dict[str, str]:
    p = gaps_dir / REASONS
    return json.loads(p.read_text(encoding="utf-8"))["reasons"] if p.exists() else {}


def load_where(gaps_dir: Path) -> dict[str, list[dict]]:
    p = gaps_dir / WHERE
    return json.loads(p.read_text(encoding="utf-8"))["where"] if p.exists() else {}


def props(row: dict) -> dict:
    p = row.get("properties") if isinstance(row, dict) else None
    return p if isinstance(p, dict) else {}


def row_id(row: dict) -> str:
    v = props(row).get("id")
    return v if isinstance(v, str) else ""


def status(row: dict) -> str | None:
    """The row's status: its last event's."""
    h = props(row).get("history")
    if isinstance(h, list) and h and isinstance(h[-1], dict):
        return h[-1].get("status")
    return None


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def actor(by: str | None = None) -> str:
    """Who writes an event: --by, else BEADS_ACTOR."""
    who = (by or os.environ.get("BEADS_ACTOR", "")).strip()
    if not who:
        raise GapError(["no agent name: set BEADS_ACTOR or pass --by"])
    return who


# ---------------------------------------------------------------- field checks

def _is_str(v) -> bool:
    return isinstance(v, str) and v != ""


def _is_opt_str(v) -> bool:
    return v is None or isinstance(v, str)


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_str_list(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) and x for x in v)


def row_problems(row: dict, reasons: dict[str, str]) -> list[str]:
    """Every way one row breaks docs/DATA.md "Gap log": a missing field, a field of the wrong type, a reason
    not in reasons.json, an id that does not fit its scope, a history that does not start open or a closed
    event that names no source."""
    out: list[str] = []
    p = props(row)
    rid = p.get("id") if isinstance(p.get("id"), str) and p.get("id") else "(row with no id)"

    def bad(msg: str) -> None:
        out.append(f"{rid}: {msg}")

    if not isinstance(row, dict) or row.get("type") != "Feature":
        bad('is not a GeoJSON Feature ("type": "Feature")')
    if not isinstance(row, dict) or not isinstance(row.get("properties"), dict):
        bad("has no properties object")
        return out
    if "geometry" not in row:
        bad("lacks geometry (null for a gap in a source or a span of years)")
    geom = row.get("geometry")
    if geom is not None and not (isinstance(geom, dict) and geom.get("type") in GEOMETRY_TYPES
                                 and isinstance(geom.get("coordinates"), list)):
        bad("geometry is neither null nor a Polygon or MultiPolygon")

    missing = [f for f in FIELDS if f not in p]
    for f in missing:
        bad(f"lacks the field {f}")
    for f in p:
        if f not in FIELDS:
            bad(f"has the field {f}, which docs/DATA.md does not list")

    if "id" in p and not _is_str(p["id"]):
        bad("id is not a string")
    scope = p.get("scope")
    if "scope" in p and scope not in SCOPES:
        bad(f"scope {scope!r} is not one of {', '.join(SCOPES)}")
    if "era" in p and not _is_opt_str(p["era"]):
        bad("era is neither a string nor null")
    if "years" in p:
        y = p["years"]
        if not (isinstance(y, list) and len(y) == 2 and all(_is_int(v) for v in y)):
            bad("years is not [first, last] as two integers")
        elif y[0] > y[1]:
            bad(f"years {y} runs backward")
    if "lot" in p and not _is_opt_str(p["lot"]):
        bad("lot is neither a string nor null")
    for f in ("today_lots", "addresses", "neighborhoods"):
        if f in p and not _is_str_list(p[f]):
            bad(f"{f} is not a list of strings")
    if geom is None and (p.get("today_lots") or p.get("neighborhoods")):
        bad("has today_lots or neighborhoods but no geometry")
    if "reason" in p:
        if not _is_str(p["reason"]):
            bad("reason is not a string")
        elif p["reason"] not in reasons:
            bad(f"reason {p['reason']!r} is not in data/gaps/reasons.json")

    # The id and the scope agree.
    if isinstance(p.get("id"), str) and scope in SCOPES:
        era, lot = p.get("era"), p.get("lot")
        if scope in NOTE_SCOPES:
            if not _is_str(era):
                bad(f"a {scope} row names no era")
            elif not p["id"].startswith(era + ":"):
                bad(f"id does not start with its era {era}:")
            elif scope == "lot" and not (p["id"] == f"{era}:{lot}" or (
                    _is_str(lot) and p["id"].startswith(f"{era}:{lot}:") and len(p["id"]) > len(f"{era}:{lot}:"))):
                bad(f"id is not <era>:<lot> ({era}:{lot}), or <era>:<lot>:<unit> for a condominium unit")
            elif scope == "lot" and GROUND_SERIAL_RE.match(lot or ""):
                bad("a lot row's id is a ground id")
            elif scope == "ground" and not GROUND_SERIAL_RE.match(p["id"][len(era) + 1:]):
                bad("id is not <era>:ground-<serial of 4 digits>")
            if scope == "ground" and lot is not None:
                bad("a ground row has a lot")
        else:
            if not WIDER_ID_RE.match(p["id"]):
                bad("a wider gap's id is not gap- and lower-case words joined by hyphens")
            if lot is not None:
                bad(f"an {scope} row has a lot")

    if "searched" in p:
        s = p["searched"]
        if not isinstance(s, list):
            bad("searched is not a list")
        else:
            for i, e in enumerate(s, 1):
                if not isinstance(e, dict) or set(e) != set(SEARCHED_KEYS):
                    bad(f"searched entry {i} does not have exactly the keys {', '.join(SEARCHED_KEYS)}")
                    continue
                if not all(_is_opt_str(e[k]) for k in ("dataset", "sheet", "book", "page", "url")):
                    bad(f"searched entry {i}: dataset, sheet, book, page and url are each a string or null")
                if not _is_str(e["title"]) or not _is_str(e["result"]):
                    bad(f"searched entry {i}: title and result are each a string")

    if "might_exist" in p:
        m = p["might_exist"]
        if not isinstance(m, list):
            bad("might_exist is not a list")
        else:
            for i, e in enumerate(m, 1):
                if not isinstance(e, dict) or set(e) != set(MIGHT_KEYS):
                    bad(f"might_exist entry {i} does not have exactly the keys {', '.join(MIGHT_KEYS)}")
                    continue
                if not _is_str(e["where"]) or not _is_str(e["what"]) or not _is_opt_str(e["url"]):
                    bad(f"might_exist entry {i}: where and what are strings, url a string or null")
                if not (e["checked"] is None or (isinstance(e["checked"], str) and DATE_RE.match(e["checked"]))):
                    bad(f"might_exist entry {i}: checked is neither a date nor null")

    if "history" in p:
        h = p["history"]
        if not isinstance(h, list) or not h:
            bad("history is not a list of events")
        else:
            for i, ev in enumerate(h, 1):
                if not isinstance(ev, dict) or set(ev) != set(EVENT_KEYS):
                    bad(f"history event {i} does not have exactly the keys {', '.join(EVENT_KEYS)}")
                    continue
                if not (isinstance(ev["date"], str) and DATE_RE.match(ev["date"])):
                    bad(f"history event {i}: date is not YYYY-MM-DD")
                if not _is_str(ev["by"]):
                    bad(f"history event {i}: by names no agent")
                if not isinstance(ev["sources"], list) or not all(_is_str(x) for x in ev["sources"]):
                    bad(f"history event {i}: sources is not a list of strings")
                    continue
                if ev["status"] == "open":
                    if ev["how"] is not None or ev["sources"]:
                        bad(f"history event {i}: an open event has how null and no sources")
                elif ev["status"] == "closed":
                    hows = NOTE_HOWS if scope in NOTE_SCOPES else (WIDER_HOW,)
                    if ev["how"] not in hows:
                        bad(f"history event {i}: a {scope} row closes with how {' or '.join(hows)}, not {ev['how']!r}")
                    if not ev["sources"]:
                        bad(f"history event {i}: a closed event names no source that filled the gap")
                else:
                    bad(f"history event {i}: status {ev['status']!r} is neither open nor closed")
            if isinstance(h[0], dict) and h[0].get("status") != "open":
                bad("history does not start with an open event")
    return out


def log_problems(rows: list[dict], reasons: dict[str, str]) -> list[str]:
    """Every row's problems, and each id two rows share."""
    out: list[str] = []
    seen: dict[str, int] = {}
    for r in rows:
        out.extend(row_problems(r, reasons))
        rid = row_id(r)
        if rid:
            seen[rid] = seen.get(rid, 0) + 1
    out.extend(f"{rid}: {n} rows share this id" for rid, n in sorted(seen.items()) if n > 1)
    return out


# ---------------------------------------------------------------- check

def _searched_key(entry: dict) -> tuple:
    return tuple(entry.get(k) for k in COMPARED_KEYS)


def check(gaps_dir: Path = GAPS_DIR, build_dir: Path = paths.BUILD_DIR) -> list[str]:
    """Every failure of the gap log against the built eras (docs/DATA.md "Commands", check): a fog lot or
    fog ground, a condominium with no unit rows or a condominium unit with no owner named with no open row
    under its note id; an open lot or ground row with none of these under its id in its era; a row whose
    searched differs from its note's in dataset, sheet, book, page or url; a
    closed row naming no source; a missing field, a field of the wrong type, an unknown reason; two rows
    with one id. An empty list means it passes."""
    rows, problems = read_rows(gaps_dir / LOG)
    if not (gaps_dir / REASONS).exists():
        problems.append(f"{gaps_dir / REASONS} is missing")
    reasons = load_reasons(gaps_dir)
    problems.extend(log_problems(rows, reasons))
    by_id: dict[str, dict] = {}
    for r in rows:
        by_id.setdefault(row_id(r), r)

    eras_file = build_dir / "eras.json"
    if not eras_file.exists():
        problems.append(f"{eras_file} is missing: run make build before the check")
        return problems
    eras = [e["era"] for e in json.loads(eras_file.read_text(encoding="utf-8"))["eras"]]

    # era -> note id -> what it is a gap in, for messages: fog (a lot or ground), or a condominium's note (one
    # with no unit rows, on its lot; one per unit whose row names no owner, on the unit in sources.json).
    gaps: dict[str, dict[str, str]] = {}
    for era in eras:
        lots_p = build_dir / "eras" / era / "lots.geojson"
        notes_p = build_dir / "eras" / era / "notes.json"
        sources_p = build_dir / "eras" / era / "sources.json"
        if not lots_p.exists():
            problems.append(f"{lots_p} is missing")
            continue
        notes = json.loads(notes_p.read_text(encoding="utf-8")) if notes_p.exists() else {}
        srcs = json.loads(sources_p.read_text(encoding="utf-8")) if sources_p.exists() else {}
        gaps[era] = {}
        for f in json.loads(lots_p.read_text(encoding="utf-8"))["features"]:
            fp = f.get("properties") or {}
            nid = fp.get("note")
            if fp.get("shade") == "fog":
                if not nid:
                    problems.append(f"era {era}: fog {fp.get('kind')} {fp.get('lot')} has no note id")
                    continue
                # A deed era's fog lot is a ground feature named after today's lot, so the kind is for messages.
                gaps[era][nid] = f"fog {fp.get('kind')}"
            elif fp.get("shade") == "condo":
                if nid:
                    gaps[era][nid] = "condominium with no unit rows"
                for u in (srcs.get(fp.get("source")) or {}).get("units") or []:
                    if u.get("note"):
                        gaps[era][u["note"]] = f"condominium unit {u.get('unit')} with no owner named"
        for nid in sorted(gaps[era]):
            what = gaps[era][nid]
            row = by_id.get(nid)
            # A partial era's fog outside its map has one note, gap-<era>-outside-map, and one area row
            # (docs/DATA.md "Partial eras"); every other note has a lot or ground row.
            scopes = ("area",) if nid.startswith("gap-") else NOTE_SCOPES
            if row is None or status(row) != "open" or props(row).get("scope") not in scopes \
                    or props(row).get("era") != era:
                problems.append(f"{nid}: {what} in era {era} has no open row in the gap log")
                continue
            note = notes.get(nid)
            if note is None:
                problems.append(f"{nid}: {what} in era {era} has no note in {notes_p}")
                continue
            got = [_searched_key(e) for e in props(row).get("searched") or [] if isinstance(e, dict)]
            want = [_searched_key(e) for e in note.get("searched") or []]
            if got != want:
                kind = "fog note's" if what.startswith("fog") else "note's"
                problems.append(f"{nid}: searched differs from its {kind} in dataset, sheet, book, page or url"
                                f" (row {got}, note {want})")

    for r in rows:
        p = props(r)
        if p.get("scope") in NOTE_SCOPES and status(r) == "open":
            if p.get("id") not in gaps.get(p.get("era"), {}):
                problems.append(f"{p.get('id')}: open {p.get('scope')} row has no fog under its id in era "
                                f"{p.get('era')}, nor a condominium note")
    return problems


# ---------------------------------------------------------------- add and close

def add(new: dict, gaps_dir: Path = GAPS_DIR, by: str | None = None, date: str | None = None) -> dict:
    """Add a wider gap from a row file's Feature (no history) with its first open event, and return it.
    Refuses a lot or ground row, an id that is not gap-<words> or is already used, and any field problem.
    A row file with no might_exist starts from its reason's places in where.json, each checked null."""
    log = gaps_dir / LOG
    rows, problems = read_rows(log)
    if problems:
        raise GapError(problems)
    if not isinstance(new, dict) or not isinstance(new.get("properties"), dict):
        raise GapError(["the row file is not one GeoJSON Feature with properties"])
    p = dict(new["properties"])
    rid = p.get("id") if isinstance(p.get("id"), str) else "(row with no id)"
    refused: list[str] = []
    if p.get("scope") in NOTE_SCOPES:
        refused.append(f"{rid}: a {p['scope']} row comes from sync alone; add writes only area, era and source rows")
    if "history" in p:
        refused.append(f"{rid}: the row file holds a history; add writes the first event itself")
    if not (isinstance(p.get("id"), str) and p["id"].startswith("gap-")):
        refused.append(f"{rid}: a wider gap's id starts with gap-")
    if any(row_id(r) == p.get("id") for r in rows):
        refused.append(f"{rid}: the id is already used in {log}")
    if refused:
        raise GapError(refused)

    if "might_exist" not in p:
        p["might_exist"] = [{"where": e["where"], "what": e["what"], "url": e.get("url"), "checked": None}
                            for e in load_where(gaps_dir).get(p.get("reason"), [])]
    p["history"] = [{"date": date or today(), "status": "open", "by": actor(by), "how": None, "sources": []}]
    row = _ordered({"type": new.get("type"), "geometry": new.get("geometry"), "properties": p})
    if "geometry" not in new:
        row.pop("geometry")
    problems = row_problems(row, load_reasons(gaps_dir))
    if problems:
        raise GapError(problems)
    write_rows(log, rows + [row])
    return row


def close(gap_id: str, sources: list[str], gaps_dir: Path = GAPS_DIR, how: str = WIDER_HOW,
          by: str | None = None, date: str | None = None) -> dict:
    """Append a closed event (how source_found, the sources given) to an open wider gap, and return the row.
    Refuses a lot or ground row, which sync closes when its fog goes."""
    log = gaps_dir / LOG
    rows, problems = read_rows(log)
    if problems:
        raise GapError(problems)
    refused: list[str] = []
    if how != WIDER_HOW:
        refused.append(f"{gap_id}: close takes --how {WIDER_HOW} only; sync closes lot and ground rows")
    sources = [s.strip() for s in sources if s and s.strip()]
    if not sources:
        refused.append(f"{gap_id}: name each source that filled the gap with --source")
    row = next((r for r in rows if row_id(r) == gap_id), None)
    if row is None:
        refused.append(f"{gap_id}: no row has this id in {log}")
    elif props(row).get("scope") in NOTE_SCOPES:
        refused.append(f"{gap_id}: a {props(row)['scope']} row is closed by sync when its fog goes, not by close")
    elif status(row) != "open":
        refused.append(f"{gap_id}: the row is already closed")
    if refused:
        raise GapError(refused)
    props(row)["history"].append(
        {"date": date or today(), "status": "closed", "by": actor(by), "how": how, "sources": sources})
    problems = row_problems(row, load_reasons(gaps_dir))
    if problems:
        raise GapError(problems)
    write_rows(log, rows)
    return row


# ---------------------------------------------------------------- history in git

def history_problems(old_rows: list[dict], new_rows: list[dict], label: str) -> list[str]:
    """Each gap id of an earlier log (label names it) that is gone now, and each row whose history now is
    not its earlier history with events added at the end."""
    new = {}
    for r in new_rows:
        new.setdefault(row_id(r), r)
    out = []
    for r in old_rows:
        rid = row_id(r)
        if not rid:
            continue
        if rid not in new:
            out.append(f"{rid}: in the log at {label}, gone now")
            continue
        was = props(r).get("history") or []
        now = props(new[rid]).get("history") or []
        if now[:len(was)] != was:
            out.append(f"{rid}: history changed since {label} rather than added to")
    return out


# ---------------------------------------------------------------- list

def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def select(rows: list[dict], era: str | None = None, neighborhood: str | None = None,
           closed: bool = False) -> list[dict]:
    """The open rows (closed rows with closed=True), narrowed to one era and one neighborhood, by id."""
    want = "closed" if closed else "open"
    out = [r for r in rows if status(r) == want
           and (era is None or props(r).get("era") == era)
           and (neighborhood is None or neighborhood in (props(r).get("neighborhoods") or []))]
    return sorted(out, key=row_id)


def _line(row: dict, reasons: dict[str, str], closed: bool) -> str:
    p = props(row)
    sentence = reasons.get(p.get("reason"), p.get("reason") or "")
    if closed:
        ev = p["history"][-1]
        tail = f"closed {ev['date']} by {ev['by']} ({ev['how']}): {'; '.join(ev['sources'])}"
    elif p.get("addresses"):
        tail = f"today's address: {p['addresses'][0]}"
    elif p.get("might_exist"):
        tail = f"might be found at: {p['might_exist'][0]['where']}"
    else:
        tail = "no place known where a record might be found"
    return f"{p.get('id')} | {sentence} | {tail}"


def listing(rows: list[dict], reasons: dict[str, str], era: str | None = None,
            neighborhood: str | None = None, closed: bool = False) -> str:
    """The gaps grouped by era in order of years, then across eras; within each, by today's neighborhood
    in alphabetical order, then no neighborhood. Each group's heading gives its count."""
    chosen = select(rows, era, neighborhood, closed)
    state = "Closed" if closed else "Open"
    if not chosen:
        return f"No {state.lower()} gaps match.\n"
    groups: dict[str | None, list[dict]] = {}
    for r in chosen:
        groups.setdefault(props(r).get("era"), []).append(r)

    def era_key(e):
        first = min((y[0] for r in groups[e] if isinstance(y := props(r).get("years"), list) and y
                     and _is_int(y[0])), default=0)
        return (e is None, first, e or "")

    out = [f"{state} gaps by era, then by today's neighborhoods: {_plural(len(chosen), 'gap')}", ""]
    for e in sorted(groups, key=era_key):
        members = groups[e]
        out.append(f"{'Era ' + e if e is not None else ACROSS_ERAS} ({_plural(len(members), 'gap')})")
        by_hood: dict[str, list[dict]] = {}
        for r in members:
            hoods = props(r).get("neighborhoods") or []
            if neighborhood is not None:
                hoods = [neighborhood]
            for h in hoods or [None]:
                by_hood.setdefault(h, []).append(r)
        for h in sorted(by_hood, key=lambda h: (h is None, h or "")):
            out.append(f"  {h if h is not None else NO_NEIGHBORHOOD} ({_plural(len(by_hood[h]), 'gap')})")
            out.extend(f"    {_line(r, reasons, closed)}" for r in by_hood[h])
        out.append("")
    return "\n".join(out)


def as_json_lines(rows: list[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
