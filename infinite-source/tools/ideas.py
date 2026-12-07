#!/usr/bin/env python3
"""The owner's ratings of the team's ideas, and how well the team predicts them.

  python3 infinite-source/tools/ideas.py taste                     a short summary of the owner's taste and the eval line
  python3 infinite-source/tools/ideas.py similar <id> | --text "<idea>"
                                                                   the rated ideas most like this one, in the owner's words,
                                                                   and any near-duplicate in the ledger
  python3 infinite-source/tools/ideas.py predict <id> <1-5> "<why>"
                                                                   record the team's guess before the owner sees the idea
  python3 infinite-source/tools/ideas.py eval                      how far the guesses miss, against always guessing the average
  python3 infinite-source/tools/ideas.py later [weeks]             ideas rated `later` at least that many weeks ago (default 12)
  python3 infinite-source/tools/ideas.py rate <id> <1-5> [accept|reject] [later] ["<why>"]
                                                                   record a rating the owner gave anywhere; the why is optional
  python3 infinite-source/tools/ideas.py sync                      copy `Rating:` comments from proposal issues onto
                                                                   their idea beads (the issue body names `Idea: <id>`)

Every idea is a closed bead labelled `idea` (infinite-source/STRATEGIST.md "The idea ledger"). A rating is a note on
it: `OWNER RATING: <n>/5 [accept|reject] [later]: <why> (<date>)`; the latest counts. `later` means good but not now:
it is never read as a dislike. A guess is a note `PREDICTED: <n>/5: <why>`, refused once the owner has rated. On a
proposal issue the owner comments `Rating: 4/5 accept: <why>`; sync records each such comment once, keyed by its URL.
Similarity is word overlap (TF-IDF cosine) on the title, description and the owner's words. Nothing here calls a model.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project  # noqa: E402

WORDS = r"((?:\s+(?:accept|reject|later))*)"
NOTE = re.compile(r"^OWNER RATING:[ \t]*([1-5])/5" + WORDS.replace(r"\s", r"[ \t]") + r"[ \t]*:?[ \t]*(.*)$", re.I | re.M)
GUESS = re.compile(r"^PREDICTED:[ \t]*([1-5])/5[ \t]*:?[ \t]*(.*)$", re.I | re.M)
COMMENT = re.compile(r"^\s*rating:\s*([1-5])\s*(?:/\s*5)?" + WORDS + r"\s*[:\-–—]?\s*(.*)", re.I | re.S)
IDEA_REF = re.compile(r"^\s*Idea:\s*`?([A-Za-z0-9][\w.-]*)`?\s*$", re.M)
DATE = re.compile(r"\s*\((\d{4}-\d{2}-\d{2})\)\s*$")
TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("a an and are as at be but by for from has have in into is it its of on or so that the their them they this "
           "to was we what when which who will with you your can could would should not no nothing like".split())
DUPLICATE = 0.5
SHOW = 5


def bd(args: list[str]):
    r = subprocess.run(["bd", *args], cwd=project.ROOT, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise SystemExit(f"ideas: bd {' '.join(args[:2])} failed: {(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout


def note_line(stars: int, words: list[str] | str | None, why: str = "", source: str = "", on: str = "") -> str:
    if isinstance(words, str):
        words = [words]
    words = [w for w in ("accept", "reject", "later") if w in [x.lower() for x in words or [] if x]]
    why = " ".join((why or "").split())
    on = on or dt.date.today().isoformat()
    return (f"OWNER RATING: {stars}/5{''.join(' ' + w for w in words)}: {why}{f' [{source}]' if source else ''}"
            f" ({on[:10]})").replace(":  [", ": [").replace(":  (", ": (")


def ratings(bead: dict) -> list[dict]:
    out = []
    for m in NOTE.finditer(str(bead.get("notes") or "")):
        words = m.group(2).lower().split()
        rest = m.group(3)
        d = DATE.search(rest)
        why = re.sub(r"\s*\[[^\]]*\]\s*$", "", DATE.sub("", rest)).strip()
        out.append({"stars": int(m.group(1)), "verdict": next((w for w in words if w in ("accept", "reject")), ""),
                    "later": "later" in words, "why": why, "on": d.group(1) if d else "", "at": m.start()})
    return out


def guesses(bead: dict) -> list[dict]:
    return [{"stars": int(m.group(1)), "why": m.group(2).strip(), "at": m.start()}
            for m in GUESS.finditer(str(bead.get("notes") or ""))]


def scout(bead: dict) -> str:
    return next((l[6:] for l in bead.get("labels") or [] if str(l).startswith("scout:")), "unknown")


def stars(n: int) -> str:
    return "★" * n + "☆" * (5 - n)


def row(bead: dict, r: dict) -> str:
    tag = " later" if r["later"] else (f" {r['verdict']}" if r["verdict"] else "")
    why = f"\"{r['why']}\"" if r["why"] else "no comment"
    return f"{stars(r['stars'])}{tag} | {bead.get('title', '')} ({scout(bead)}, {bead.get('id')}): {why}"


# ---- similarity -------------------------------------------------------------------------------------------------
def words_of(text: str) -> list[str]:
    return [w for w in TOKEN.findall(text.lower()) if w not in STOP and len(w) > 2]


def text_of(bead: dict) -> str:
    rs = ratings(bead)
    return " ".join([str(bead.get("title") or ""), str(bead.get("description") or ""), rs[-1]["why"] if rs else ""])


def vectors(texts: list[str]) -> list[dict[str, float]]:
    docs = [Counter(words_of(t)) for t in texts]
    df = Counter(w for d in docs for w in d)
    n = len(docs)
    out = []
    for d in docs:
        v = {w: c * (math.log((1 + n) / (1 + df[w])) + 1) for w, c in d.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        out.append({w: x / norm for w, x in v.items()})
    return out


def similar(query: str, beads: list[dict], skip: str = "") -> list[tuple[float, dict]]:
    """Every bead but `skip`, most similar to the query text first."""
    pool = [b for b in beads if b.get("id") != skip]
    vs = vectors([query] + [text_of(b) for b in pool])
    q = vs[0]
    scored = [(round(sum(q[w] * x for w, x in v.items() if w in q), 2), b) for v, b in zip(vs[1:], pool)]
    return sorted(scored, key=lambda s: -s[0])


def similar_report(query: str, beads: list[dict], skip: str = "") -> str:
    ranked = similar(query, beads, skip)
    rated = [(s, b) for s, b in ranked if ratings(b) and s > 0][:SHOW]
    lines = ["# Rated ideas most like this one"]
    lines += [f"- {s:.2f} {row(b, ratings(b)[-1])}" for s, b in rated] or ["- none rated yet that share its words"]
    dups = [(s, b) for s, b in ranked if s >= DUPLICATE]
    if dups:
        lines += ["", f"# Possible duplicates (similarity {DUPLICATE} or more): bring it back only with new evidence"]
        lines += [f"- {s:.2f} {b.get('title', '')} ({b.get('id')})" for s, b in dups]
    lines += ["", "A `later` rating means good but not now, never a dislike."]
    return "\n".join(lines) + "\n"


# ---- predictions ------------------------------------------------------------------------------------------------
def scored(beads: list[dict]) -> list[tuple[int, int]]:
    """(guess, rating) for each idea guessed before its first rating; `later` ratings are about timing, so left out."""
    out = []
    for b in beads:
        rs, gs = ratings(b), guesses(b)
        if not rs or rs[-1]["later"]:
            continue
        before = [g for g in gs if g["at"] < rs[0]["at"]]
        if before:
            out.append((before[-1]["stars"], rs[-1]["stars"]))
    return out


def evaluate(beads: list[dict]) -> str:
    pairs = scored(beads)
    if len(pairs) < 3:
        return f"Taste check: {len(pairs)} guesses scored so far; at least 3 are needed to say anything."
    all_stars = [rs[-1]["stars"] for rs in (ratings(b) for b in beads) if rs and not rs[-1]["later"]]
    team = sum(abs(g - r) for g, r in pairs) / len(pairs)
    base = 0.0
    for _, r in pairs:  # the average of every other rating, so the baseline never sees the answer
        others = list(all_stars)
        others.remove(r)
        base += abs((sum(others) / len(others) if others else 3) - r)
    base /= len(pairs)
    mean = sum(all_stars) / len(all_stars)
    verdict = ("better than guessing the average" if team < base - 0.1 else
               "no better than guessing the average" if team <= base + 0.1 else "worse than guessing the average")
    return (f"Taste check: {len(pairs)} guesses scored. The team's guesses miss by {team:.1f} stars on average; "
            f"always guessing the average ({mean:.1f}) misses by {base:.1f}: {verdict}.")


# ---- later ------------------------------------------------------------------------------------------------------
def later(beads: list[dict], weeks: int = 12, today: dt.date | None = None) -> list[tuple[dict, dict]]:
    today = today or dt.date.today()
    out = []
    for b in beads:
        rs = ratings(b)
        if rs and rs[-1]["later"]:
            on = rs[-1]["on"] or str(b.get("updated_at") or "")[:10]
            try:
                age = (today - dt.date.fromisoformat(on)).days
            except ValueError:
                age = 10 ** 6
            if age >= weeks * 7:
                out.append((b, rs[-1]))
    return out


# ---- taste ------------------------------------------------------------------------------------------------------
def taste(beads: list[dict], owner: str = "the owner") -> str:
    rated = [(b, ratings(b)[-1]) for b in beads if ratings(b)]
    lines = [f"# {owner}'s taste in ideas", f"{len(rated)} of {len(beads)} ideas rated. The latest rating of each counts."]
    if not rated:
        return "\n".join(lines + ["", "No ratings yet. Use your judgment, and the vision."]) + "\n"
    lines += ["For any idea, `ideas.py similar` shows the ratings that bear on it; these are only examples."]
    rated.sort(key=lambda p: (p[1]["on"] or str(p[0].get("updated_at") or "")), reverse=True)
    groups = [("Loved (4-5 stars)", [p for p in rated if p[1]["stars"] >= 4 and not p[1]["later"]]),
              ("Disliked (1-2 stars): nothing in these directions", [p for p in rated if p[1]["stars"] <= 2 and not p[1]["later"]]),
              ("Later: good, not now", [p for p in rated if p[1]["later"]])]
    for head, rows in groups:
        if rows:
            lines += ["", f"## {head}"] + [f"- {row(b, r)}" for b, r in rows[:SHOW]]
    lines += ["", "## By scout"]
    for name in sorted({scout(b) for b, _ in rated}):
        st = [r["stars"] for b, r in rated if scout(b) == name and not r["later"]]
        if st:
            lines.append(f"- {name}: {sum(st) / len(st):.1f} stars on average, {len(st)} rated")
    lines += ["", evaluate(beads)]
    return "\n".join(lines) + "\n"


def from_comments(issues: list[dict], beads: dict[str, dict]) -> list[tuple[str, str]]:
    """(bead id, note) for each `Rating:` comment on a proposal issue that its idea bead does not yet hold."""
    out = []
    for issue in issues:
        ref = IDEA_REF.search(issue.get("body") or "")
        bead = beads.get(ref.group(1)) if ref else None
        if not bead:
            continue
        held = str(bead.get("notes") or "")
        for c in issue.get("comments") or []:
            m = COMMENT.match(c.get("body") or "")
            url = c.get("url") or f"#{issue['number']}"
            if m and url not in held:
                out.append((bead["id"], note_line(int(m.group(1)), m.group(2).split(), m.group(3), url,
                                                  str(c.get("createdAt") or ""))))
    return out


def idea_beads() -> list[dict]:
    return json.loads(bd(["list", "-l", "idea", "--all", "--json", "--limit", "0"]) or "[]")


def one(bead_id: str) -> dict:
    bead = json.loads(bd(["show", bead_id, "--json"]) or "[]")
    bead = bead[0] if isinstance(bead, list) and bead else bead
    if "idea" not in (bead or {}).get("labels", []):
        raise SystemExit(f"ideas: {bead_id} is not an idea bead (label idea)")
    return bead


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "taste"
    args = argv[1:]
    if cmd == "taste":
        print(taste(idea_beads(), project.config().get("owner") or "the owner"), end="")
        return 0
    if cmd == "similar":
        if args[:1] == ["--text"] and len(args) > 1:
            print(similar_report(" ".join(args[1:]), idea_beads()), end="")
            return 0
        if len(args) != 1:
            print('usage: ideas.py similar <id> | --text "<idea>"')
            return 2
        bead = one(args[0])
        print(similar_report(f"{bead.get('title', '')} {bead.get('description', '')}", idea_beads(), args[0]), end="")
        return 0
    if cmd == "predict":
        if len(args) < 2 or args[1] not in "12345" or len(args[1]) != 1:
            print('usage: ideas.py predict <id> <1-5> "<why>"')
            return 2
        bead = one(args[0])
        if ratings(bead):
            print(f"ideas: {args[0]} is already rated; a guess made after the rating would not test anything")
            return 2
        line = f"PREDICTED: {args[1]}/5: {' '.join(' '.join(args[2:]).split())}"
        bd(["note", args[0], line])
        print(f"ideas: {args[0]} {line}")
        return 0
    if cmd == "eval":
        print(evaluate(idea_beads()))
        return 0
    if cmd == "later":
        weeks = int(args[0]) if args and args[0].isdigit() else 12
        due = later(idea_beads(), weeks)
        print("\n".join(f"- {row(b, r)} (rated {r['on'] or 'earlier'})" for b, r in due)
              or f"ideas: nothing rated `later` {weeks} or more weeks ago")
        return 0
    if cmd == "rate":
        if len(args) < 2 or args[1] not in "12345" or len(args[1]) != 1:
            print('usage: ideas.py rate <id> <1-5> [accept|reject] [later] ["<why>"]')
            return 2
        rest, words = args[2:], []
        while rest and rest[0].lower() in ("accept", "reject", "later"):
            words.append(rest.pop(0))
        one(args[0])
        line = note_line(int(args[1]), words, " ".join(rest))
        bd(["note", args[0], line])
        print(f"ideas: {args[0]} {line}")
        return 0
    if cmd == "sync":
        r = subprocess.run(["gh", "issue", "list", "--label", "proposal", "--state", "all", "--limit", "200",
                            "--json", "number,body,comments"], cwd=project.ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            print("ideas: gh issue list failed: " + r.stderr.strip()[:200])
            return 2
        beads = {b["id"]: b for b in idea_beads()}
        todo = from_comments(json.loads(r.stdout or "[]"), beads)
        for bid, line in todo:
            bd(["note", bid, line])
            print(f"ideas: {bid} {line}")
        if not todo:
            print("ideas: no new ratings on proposal issues")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
