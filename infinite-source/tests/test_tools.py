"""The team's tools: the spec brief check, the issue check, the rule budget, generated files, rule pointers, scratch,
the lead's job records."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infinite-source" / "tools"))
import crons  # noqa: E402
import ideas  # noqa: E402
import issue_check  # noqa: E402
import scratch  # noqa: E402
import spec_brief  # noqa: E402
import team_use  # noqa: E402

GOOD = ("""**You asked for**: "Do the thing"

**You will get**
- The thing.

**You will not get**
- The other thing.

**Cost**: two tasks, no money.

**Decide**
1. Spend $5 on a run?
   Recommended: yes.

""" + spec_brief.HOW + """

Detail for agents: [spec](https://github.com/o/r/blob/main/infinite-source/specs/1-thing.md)
""")


def spec_root(d):
    (Path(d) / "infinite-source" / "specs").mkdir(parents=True)
    (Path(d) / "infinite-source" / "specs" / "1-thing.md").write_text("spec")
    return Path(d)


class SpecBrief(unittest.TestCase):
    def test_good_brief_passes(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(spec_brief.problems(GOOD, spec_root(d)), [])

    def test_long_brief_fails(self):
        with tempfile.TemporaryDirectory() as d:
            bad = spec_brief.problems(GOOD.replace("- The thing.", "- " + "word " * 250), spec_root(d))
            self.assertTrue(any("the limit is 200" in b for b in bad))

    def test_missing_part_time_estimate_and_questions_fail(self):
        with tempfile.TemporaryDirectory() as d:
            root = spec_root(d)
            self.assertTrue(spec_brief.problems(GOOD.replace("**Cost**", "Cost"), root))
            self.assertTrue(spec_brief.problems(GOOD.replace("no money.", "about three days."), root))
            four = GOOD.replace("1. Spend $5 on a run?\n   Recommended: yes.", "1. A?\n2. B?\n3. C?\n4. D?")
            self.assertTrue(spec_brief.problems(four, root))


class IssueCheck(unittest.TestCase):
    def states(self, issues, epics=()):
        return {r["number"]: r["state"] for r in issue_check.needs_action(issues, list(epics), "2026-01-01")}

    @staticmethod
    def issue(n, labels=(), created="2026-02-01"):
        return {"number": n, "title": f"t{n}", "labels": [{"name": l} for l in labels], "createdAt": created}

    def test_new_bug_and_approved_are_reported(self):
        got = self.states([self.issue(10), self.issue(11, ["bug"]), self.issue(12, ["approved_spec"])])
        self.assertEqual(got, {10: "new", 11: "bug", 12: "approved"})

    def test_issues_in_hand_or_older_than_the_flow_are_not(self):
        issues = [self.issue(10, ["drafting"]), self.issue(11, ["pending_approval"]), self.issue(12, ["proposal"]),
                  self.issue(13, ["approved_spec"]), self.issue(14, created="2025-12-01")]
        self.assertEqual(self.states(issues, ["Feature (#13)"]), {})
        self.assertEqual(self.states([self.issue(9, ["approved_spec"])], ["Epic for #90"]), {9: "approved"})


class Rules(unittest.TestCase):
    def test_team_rules_stay_within_their_budget(self):
        r = team_use.rules()
        self.assertEqual(len(r["team"]), len(team_use.TEAM_RULE_FILES), "a team rule file is missing")
        self.assertLessEqual(r["team_total"], team_use.TEAM_BUDGET, r["team"])

    def test_generated_files_match_a_fresh_build(self):
        out = subprocess.run([sys.executable, str(ROOT / "infinite-source/tools/generated.py"), "check"], cwd=ROOT,
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_every_path_and_section_a_rule_file_names_exists(self):
        path = re.compile(r"(?<![\w/~.<-])((?:infinite-source|\.beads|\.claude)/[\w./-]*[\w/])")
        section = re.compile(r"((?:[\w.-]+/)*[A-Z][\w-]*\.md) \"([^\"]+)\"")
        files = team_use.TEAM_RULE_FILES + team_use.PROJECT_RULE_FILES + ["infinite-source/README.md", ".beads/PRIME.md"]
        bad = []
        for rel in files:
            text = (ROOT / rel).read_text(encoding="utf-8")
            for m in path.finditer(text):
                p = m.group(1).rstrip(".,;:)")
                if text[m.end():m.end() + 1] in "<*" or any(c in p for c in "<>*{}"):
                    continue
                if p.startswith(".claude/worktrees") or p.startswith(".beads/plans"):
                    continue
                if not (ROOT / p).exists():
                    bad.append(f"{rel}: {p}")
            for name, sec in section.findall(text):
                target = next((c for c in (name, f"infinite-source/{name}") if (ROOT / c).is_file()), None)
                heads = [] if target is None else [l.lstrip("#").strip() for l in
                                                   (ROOT / target).read_text(encoding="utf-8").splitlines()
                                                   if l.startswith("#")]
                if not any(h.startswith(sec) for h in heads):
                    bad.append(f'{rel}: {name} "{sec}"')
        self.assertEqual(bad, [])


class Scratch(unittest.TestCase):
    def test_closed_beads_folders_are_listed_for_deletion(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("e-ab-1", "e-ab-2-1", "e-zz-9"):
                (Path(d) / name).mkdir()
                (Path(d) / name / "f").write_text("x" * 10)
            by_name = {scratch.agent_name("ab-1"): {"id": "ab-1", "status": "closed"},
                       scratch.agent_name("ab-2.1"): {"id": "ab-2.1", "status": "open"}}
            groups = scratch.sort(Path(d), by_name)
            self.assertEqual([p.name for p, _, _ in groups["closed"]], ["e-ab-1"])
            self.assertEqual([p.name for p, _, _ in groups["open"]], ["e-ab-2-1"])
            self.assertEqual([p.name for p, _, _ in groups["unknown"]], ["e-zz-9"])
            self.assertEqual(groups["closed"][0][1], 10)


class Crons(unittest.TestCase):
    def test_the_shipped_schedule_has_rows(self):
        self.assertIn("check-in", crons.rows(ROOT / "infinite-source" / "CRONS.md"))

    def test_records_live_outside_the_schedule_and_flag_renewals(self):
        import datetime as dt
        with tempfile.TemporaryDirectory() as d:
            md, state = Path(d) / "CRONS.md", Path(d) / "home" / "crons.json"
            table = "| id | cron | prompt |\n|---|---|---|\n| a | `1 * * * *` | `A` |\n| b | `2 * * * *` | `B` |\n"
            md.write_text("# Lead crons\n\n" + table)
            day = dt.date(2026, 1, 1)
            rec = crons.record(state, "a", "job1", day, 30)
            self.assertEqual(rec["expires"], "2026-01-31")
            self.assertEqual(md.read_text(), "# Lead crons\n\n" + table)
            now = {s["row"]: s["action"] for s in crons.status(md, state, day + dt.timedelta(days=1), 2)}
            self.assertEqual(now, {"a": "", "b": "missing"})
            late = {s["row"]: s["action"] for s in crons.status(md, state, day + dt.timedelta(days=29), 2)}
            self.assertEqual(late["a"], "renew")

    def test_the_schedule_asks_for_no_job_ids(self):
        text = (ROOT / "infinite-source" / "CRONS.md").read_text(encoding="utf-8")
        self.assertNotIn("in its row", text)
        self.assertNotIn("expire after 7 days", text)


class Ideas(unittest.TestCase):
    BEADS = [
        {"id": "ab-1", "title": "Weather reminders", "labels": ["idea", "scout:way-out-there"], "updated_at": "2026-01-02",
         "notes": "red team: holds\nOWNER RATING: 5/5 accept: exactly the kind of surprise I want"},
        {"id": "ab-2", "title": "Talking mascot", "labels": ["idea", "scout:way-out-there"], "updated_at": "2026-01-03",
         "notes": "OWNER RATING: 3/5 : maybe\nOWNER RATING: 1/5 reject: gimmicky; nothing like this again"},
        {"id": "ab-3", "title": "CSV export", "labels": ["idea", "scout:user"], "notes": ""},
    ]

    def test_taste_groups_by_the_latest_rating_in_the_owners_words(self):
        text = ideas.taste(self.BEADS, "Jo")
        self.assertIn("2 of 3 ideas rated", text)
        loved, disliked = text.split("## Disliked")
        self.assertIn("exactly the kind of surprise I want", loved)
        self.assertIn("gimmicky; nothing like this again", disliked)
        self.assertNotIn("maybe", text)
        self.assertIn("way-out-there: 3.0 stars on average, 2 rated", text)

    def test_no_ratings_yet(self):
        self.assertIn("No ratings yet", ideas.taste([self.BEADS[2]]))

    def test_rating_comments_on_proposals_are_recorded_once(self):
        issues = [{"number": 7, "body": "A feature.\n\nIdea: ab-3", "comments": [
            {"body": "Rating: 4/5 accept: useful every Monday", "url": "u1"},
            {"body": "looks good", "url": "u2"},
            {"body": "rating: 2 reject - too much work", "url": "u3"}]},
            {"number": 8, "body": "No idea line", "comments": [{"body": "Rating: 5/5: yes", "url": "u4"}]}]
        beads = {b["id"]: b for b in self.BEADS}
        todo = ideas.from_comments(issues, beads)
        self.assertEqual([b for b, _ in todo], ["ab-3", "ab-3"])
        self.assertTrue(todo[0][1].startswith("OWNER RATING: 4/5 accept: useful every Monday [u1] ("))
        beads["ab-3"] = {**beads["ab-3"], "notes": "\n".join(n for _, n in todo)}
        self.assertEqual(ideas.from_comments(issues, beads), [])
        self.assertEqual([r["stars"] for r in ideas.ratings(beads["ab-3"])], [4, 2])

    def test_later_is_never_a_dislike_and_comes_back_after_twelve_weeks(self):
        bead = {"id": "ab-4", "title": "Offline mode", "labels": ["idea", "scout:user"],
                "notes": ideas.note_line(2, ["later"], "good, not this quarter", on="2026-01-01")}
        r = ideas.ratings(bead)[-1]
        self.assertEqual((r["stars"], r["later"], r["why"], r["on"]), (2, True, "good, not this quarter", "2026-01-01"))
        text = ideas.taste(self.BEADS + [bead])
        self.assertNotIn("Offline mode", text.split("## Disliked")[1].split("## Later")[0])
        self.assertIn("Offline mode", text.split("## Later")[1])
        import datetime as dt
        self.assertEqual(ideas.later([bead], 12, dt.date(2026, 3, 1)), [])
        self.assertEqual([b["id"] for b, _ in ideas.later([bead], 12, dt.date(2026, 3, 30))], ["ab-4"])

    def test_a_rating_needs_no_comment(self):
        line = ideas.note_line(4, None, "", on="2026-02-02")
        self.assertEqual(line, "OWNER RATING: 4/5: (2026-02-02)")
        r = ideas.ratings({"notes": line})[-1]
        self.assertEqual((r["stars"], r["why"], r["later"]), (4, "", False))
        self.assertIn("no comment", ideas.row({"id": "x", "title": "T"}, r))
        m = ideas.COMMENT.match("Rating: 3/5 reject later: not now")
        self.assertEqual((m.group(1), m.group(2).split(), m.group(3)), ("3", ["reject", "later"], "not now"))

    def test_similar_ranks_by_meaning_words_not_by_date(self):
        beads = [
            {"id": "s-1", "title": "Weekly invoice digest email", "description": "email a summary of unpaid invoices",
             "labels": ["idea"], "notes": "OWNER RATING: 5/5: saves me a morning"},
            {"id": "s-2", "title": "Animated mascot", "description": "a cartoon guide that talks",
             "labels": ["idea"], "notes": "OWNER RATING: 1/5: gimmicky"},
            {"id": "s-3", "title": "Dark theme", "description": "a dark colour scheme", "labels": ["idea"], "notes": ""},
            {"id": "s-4", "title": "Invoice digest by email", "description": "email unpaid invoices summary weekly",
             "labels": ["idea"], "notes": ""}]
        ranked = ideas.similar("Daily email of overdue invoices", beads)
        self.assertEqual(ranked[0][1]["id"] in ("s-1", "s-4"), True)
        report = ideas.similar_report("Weekly invoice digest email of unpaid invoices", beads, "s-4")
        self.assertLess(report.index("s-1"), report.index("Possible duplicates"))
        self.assertNotIn("Animated mascot (", report.split("Possible duplicates")[0])
        self.assertIn("Possible duplicates", ideas.similar_report("Invoice digest by email weekly", beads))

    def test_eval_compares_guesses_made_before_the_rating_with_the_average(self):
        def b(i, guess, rating, after=False):
            g, r = f"PREDICTED: {guess}/5: x", f"OWNER RATING: {rating}/5: y"
            return {"id": f"e-{i}", "labels": ["idea"], "notes": "\n".join([r, g] if after else [g, r])}
        beads = [b(1, 5, 5), b(2, 1, 1), b(3, 4, 4), b(4, 2, 2), b(5, 5, 1, after=True)]
        self.assertEqual(ideas.scored(beads), [(5, 5), (1, 1), (4, 4), (2, 2)])
        text = ideas.evaluate(beads)
        self.assertIn("4 guesses scored", text)
        self.assertIn("miss by 0.0 stars", text)
        self.assertIn("better than guessing the average", text)
        self.assertIn("at least 3", ideas.evaluate(beads[:2]))


if __name__ == "__main__":
    unittest.main()
