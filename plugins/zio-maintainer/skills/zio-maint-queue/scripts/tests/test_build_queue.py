#!/usr/bin/env python3
"""Tests for build_queue.py. Run: python3 test_build_queue.py"""
import csv
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import build_queue as bq  # noqa: E402

A, B, C = "a" * 40, "b" * 40, "c" * 40


def pr(number, head=A, author="alice", typename="User", paths=("core/src/main/scala/X.scala",),
       ci="SUCCESS", reviews=(), title="Fix a thing", repo="zio/zio", created="2026-12-01T00:00:00Z",
       checks=None, mergeable="MERGEABLE"):
    return {"number": number, "title": title, "isDraft": False, "createdAt": created,
            "updatedAt": "2026-12-20T00:00:00Z", "additions": 10, "deletions": 2,
            "changedFiles": len(paths), "headRefOid": head, "baseRefName": "series/2.x",
            "reviewDecision": "REVIEW_REQUIRED", "mergeable": mergeable, "author": {"login": author, "__typename": typename},
            "repository": {"nameWithOwner": repo}, "files": {"nodes": [{"path": p} for p in paths]},
            "commits": {"nodes": [{"commit": {"statusCheckRollup": rollup(ci, checks)}}]},
            "reviews": {"nodes": list(reviews)}}


def rollup(state, checks):
    """GitHub's rollup. `checks` is a list of check-run conclusions (None = still running) or
    ("status", <state>) pairs for commit statuses."""
    if not state:
        return None
    if checks is None:
        return {"state": state}
    nodes = []
    for check in checks:
        if isinstance(check, tuple):
            nodes.append({"__typename": "StatusContext", "state": check[1]})
        else:
            nodes.append({"__typename": "CheckRun", "status": "COMPLETED" if check else "IN_PROGRESS",
                          "conclusion": check})
    return {"state": state, "contexts": {"totalCount": len(nodes), "nodes": nodes}}


def review(login, commit, state="COMMENTED"):
    return {"author": {"login": login}, "state": state, "submittedAt": "2026-12-10T00:00:00Z",
            "commit": {"oid": commit}}


REPORT = """# Review: zio/zio#%d "Fix a thing"

- Head: %s · Base: series/2.x @ 1234567 · Author: alice · Reviewed: 2026-12-10
- Posted on GitHub: %s
- Trial merge with series/2.x: clean

## What this PR does, in plain English

Words.

## Verdict

approve with nits. Only small points.

## PRIVATE (do not post; do not commit)

secret-finding-text
"""


class Desk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.desk = self.tmp.name
        os.makedirs(os.path.join(self.desk, "reports"))
        self.out = os.path.join(self.desk, "queue", "reviews.tsv")

    def tearDown(self):
        self.tmp.cleanup()

    def report(self, number, head, posted="no", name=None, text=None):
        path = os.path.join(self.desk, "reports", name or "2026-12-10-review-zio-%d.md" % number)
        with open(path, "w") as handle:
            handle.write(text if text is not None else REPORT % (number, head, posted))
        return path

    def run_queue(self, nodes, *extra, viewer="me"):
        src = os.path.join(self.desk, "prs.json")
        with open(src, "w") as handle:
            json.dump({"viewer": viewer, "nodes": nodes}, handle)
        code = bq.main(["--from-json", src, "--out", self.out] + list(extra))
        self.assertEqual(code, 0)
        with open(self.out, newline="") as handle:
            return list(csv.DictReader(handle, delimiter="\t"))

    def by_number(self, rows):
        return {int(r["number"]): r for r in rows}

    def test_states(self):
        self.report(2, A)                      # reviewed at the live head
        self.report(3, B[:11])                 # reviewed at an older head, short SHA
        os.makedirs(os.path.join(self.desk, ".claims", "zio-zio-4"))
        rows = self.by_number(self.run_queue([
            pr(1), pr(2), pr(3, head=C), pr(4),
            pr(5, reviews=[review("me", A)]),                  # posted by me at head, no report
            pr(6, head=C, reviews=[review("me", A)]),          # posted by me, head moved
            pr(7, reviews=[review("someone-else", A)]),        # another reviewer does not count
        ]))
        self.assertEqual({n: r["state"] for n, r in rows.items()},
                         {1: "queued", 2: "reviewed", 3: "re-review", 4: "claimed",
                          5: "reviewed", 6: "re-review", 7: "queued"})
        self.assertEqual(rows[2]["verdict"], "approve with nits")
        self.assertEqual(rows[2]["report"], os.path.join("reports", "2026-12-10-review-zio-2.md"))
        self.assertEqual(rows[3]["reviewed_head"], B[:11])
        self.assertEqual(rows[6]["reviewed_head"], A)
        self.assertEqual((rows[5]["posted"], rows[2]["posted"], rows[6]["posted"]), ("yes", "no", "no"))

    def test_posted_from_report(self):
        self.report(2, A, posted="yes, 2026-12-11")
        self.assertEqual(self.run_queue([pr(2)])[0]["posted"], "yes")

    def test_order(self):
        self.report(3, B)
        rows = self.run_queue([
            pr(1, created="2026-12-05T00:00:00Z"), pr(2, created="2026-11-01T00:00:00Z"),
            pr(3, head=C), pr(4, ci="FAILURE", created="2026-01-01T00:00:00Z"),
        ])
        # re-review first; then queued, oldest first, failing CI last.
        self.assertEqual([int(r["number"]) for r in rows], [3, 2, 1, 4])

    def test_bots_left_out_by_default(self):
        nodes = [pr(1), pr(2, author="dependabot", typename="Bot"), pr(3, author="scala-steward"),
                 pr(4, author="renovate[bot]")]
        self.assertEqual([r["number"] for r in self.run_queue(nodes)], ["1"])
        kinds = {r["number"]: r["kind"] for r in self.run_queue(nodes, "--include-bots")}
        self.assertEqual(kinds, {"1": "code", "2": "bot", "3": "bot", "4": "bot"})

    def test_kind_docs(self):
        rows = self.by_number(self.run_queue([
            pr(1, paths=("docs/reference/a.md", "README.md")),
            pr(2, paths=("docs/a.md", "core/X.scala")),
        ]))
        self.assertEqual((rows[1]["kind"], rows[2]["kind"]), ("docs", "code"))

    def test_ci(self):
        rows = self.by_number(self.run_queue([pr(1, ci="SUCCESS"), pr(2, ci="FAILURE"),
                                              pr(3, ci="PENDING"), pr(4, ci=None)]))
        self.assertEqual([rows[n]["ci"] for n in (1, 2, 3, 4)], ["pass", "fail", "pending", "none"])

    def test_cancelled_check_is_not_a_failure(self):
        # GitHub's rollup says FAILURE when a check was cancelled; the single checks tell them apart.
        rows = self.by_number(self.run_queue([
            pr(1, ci="FAILURE", checks=["SUCCESS", "CANCELLED", "SKIPPED"]),
            pr(2, ci="FAILURE", checks=["SUCCESS", "CANCELLED", "FAILURE"]),
            pr(3, ci="FAILURE", checks=["CANCELLED", None]),
            pr(4, ci="FAILURE", checks=["SUCCESS", "TIMED_OUT"]),
            pr(5, ci="SUCCESS", checks=["SUCCESS", "NEUTRAL", "SKIPPED", ("status", "SUCCESS")]),
            pr(6, ci="FAILURE", checks=["SUCCESS", ("status", "ERROR")]),
            pr(7, ci="PENDING", checks=["SUCCESS", ("status", "PENDING")]),
            pr(8, ci="FAILURE", checks=[]),
        ]))
        self.assertEqual({n: r["ci"] for n, r in rows.items()},
                         {1: "cancelled", 2: "fail", 3: "pending", 4: "fail", 5: "pass", 6: "fail",
                          7: "pending", 8: "fail"})

    def test_cancelled_is_not_sorted_last(self):
        rows = self.run_queue([
            pr(1, created="2026-12-05T00:00:00Z"),
            pr(2, ci="FAILURE", checks=["CANCELLED"], created="2026-11-01T00:00:00Z"),
            pr(3, ci="FAILURE", checks=["FAILURE"], created="2026-01-01T00:00:00Z"),
        ])
        self.assertEqual([int(r["number"]) for r in rows], [2, 1, 3])

    def test_merge_column(self):
        rows = self.by_number(self.run_queue([
            pr(1), pr(2, mergeable="CONFLICTING"), pr(3, mergeable="UNKNOWN"), pr(4, mergeable=None)]))
        self.assertEqual([rows[n]["merge"] for n in (1, 2, 3, 4)], ["clean", "conflict", "unknown", "unknown"])

    def test_mine_column(self):
        rows = self.by_number(self.run_queue([pr(1, author="me"), pr(2, author="alice"), pr(3, author="Me")]))
        self.assertEqual([rows[n]["mine"] for n in (1, 2, 3)], ["yes", "no", "yes"])
        # No login known: nothing is called the maintainer's.
        rows = self.by_number(self.run_queue([pr(1, author="")], viewer=""))
        self.assertEqual(rows[1]["mine"], "no")

    def test_conflicts_and_own_pull_requests_go_last(self):
        rows = self.run_queue([
            pr(1, author="me", created="2026-01-01T00:00:00Z"),            # own: cannot review it
            pr(2, mergeable="CONFLICTING", created="2026-02-01T00:00:00Z"),  # waits for its author
            pr(3, created="2026-12-05T00:00:00Z"),
            pr(4, mergeable="UNKNOWN", created="2026-11-01T00:00:00Z"),      # unknown is not a conflict
            pr(5, ci="FAILURE", created="2026-03-01T00:00:00Z"),
        ])
        self.assertEqual([int(r["number"]) for r in rows], [4, 3, 2, 5, 1])

    def test_note_is_kept_and_everything_else_recomputed(self):
        self.run_queue([pr(1), pr(2)])
        with open(self.out) as handle:
            lines = handle.read().splitlines()
        cols = lines[0].split("\t")
        row = lines[1].split("\t")
        row[cols.index("note")] = "ask Kit first"
        row[cols.index("state")] = "hand-edited"
        with open(self.out, "w") as handle:
            handle.write("\n".join([lines[0], "\t".join(row)] + lines[2:]) + "\n")
        rows = self.by_number(self.run_queue([pr(1), pr(2)]))
        self.assertEqual(rows[1]["note"], "ask Kit first")
        self.assertEqual(rows[1]["state"], "queued")

    def test_title_cannot_break_the_table(self):
        rows = self.run_queue([pr(1, title="evil\ttitle\nstate\treviewed")])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "evil title state reviewed")
        self.assertEqual(rows[0]["state"], "queued")

    def test_private_section_never_reaches_the_queue(self):
        self.report(2, A)
        self.run_queue([pr(2)])
        with open(self.out) as handle:
            self.assertNotIn("secret-finding-text", handle.read())

    def test_private_and_security_files_are_not_opened(self):
        self.report(2, A, name="SECURITY-PRIVATE.md")
        self.report(3, A, name="2026-12-10-review-zio-3-private.md")
        os.makedirs(os.path.join(self.desk, "reports", "private"))
        self.report(4, A, name=os.path.join("private", "review-4.md"))
        rows = self.by_number(self.run_queue([pr(2), pr(3), pr(4)]))
        self.assertEqual({r["state"] for r in rows.values()}, {"queued"})

    def test_older_report_headers(self):
        for number, text in [
            (2, "# Review of zio/zio #2: \"T\"\n\nAuthor: x. Head: `%s`. Reviewed 2026-12-24.\n" % A[:11]),
            (3, "# Re-review: zio/zio#3 \"T\"\n\n- Head `%s`, merge-base `1234567`.\n\n"
                "## Update, 2026-12-28 evening: new head `%s`\n" % (B[:11], A[:11])),
            (4, "# Review: zio/zio PR #4, \"T\"\n\nHead `%s`, tested as merged.\n" % B[:11]),
        ]:
            self.report(number, "", text=text)
        rows = self.by_number(self.run_queue([pr(2), pr(3), pr(4)]))
        self.assertEqual({n: r["state"] for n, r in rows.items()},
                         {2: "reviewed", 3: "reviewed", 4: "re-review"})

    def test_newest_report_wins(self):
        old = self.report(2, B, name="2026-12-01-review-zio-2.md")
        new = self.report(2, A, name="2026-12-20-rereview-zio-2.md")
        os.utime(old, (1, 1))
        os.utime(new, (2, 2))
        row = self.run_queue([pr(2)])[0]
        self.assertEqual((row["state"], row["report"]), ("reviewed", os.path.join("reports", "2026-12-20-rereview-zio-2.md")))

    def test_same_number_in_two_repositories(self):
        self.report(2, A)
        rows = self.run_queue([pr(2), pr(2, repo="zio/zio-http")])
        self.assertEqual({r["repo"]: r["state"] for r in rows}, {"zio/zio": "reviewed", "zio/zio-http": "queued"})

    def test_needs_a_scope(self):
        self.assertEqual(bq.main(["--out", self.out]), 1)
        self.assertEqual(bq.main(["--repo", "not a repo", "--out", self.out]), 1)
        self.assertFalse(os.path.exists(self.out))


if __name__ == "__main__":
    unittest.main()
