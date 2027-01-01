#!/usr/bin/env python3
"""Tests for verify_issues.py. Run: python3 test_verify_issues.py"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import verify_issues as vi  # noqa: E402

PR = {"number": 9, "state": "OPEN", "isDraft": False, "url": "https://github.com/zio/zio-json/pull/9"}


def node(number, title="A title", prs=(), mentioned=()):
    return {"number": number, "title": title, "body": "text", "comments": {"totalCount": 0, "nodes": []},
            "closedByPullRequestsReferences": {"nodes": list(prs)},
            "timelineItems": {"nodes": [{"source": {}}] + [{"source": dict(p, title="Fix it")} for p in mentioned]}}


def page(nodes, cursor=None, archived=False):
    return {"repository": {"isArchived": archived, "issues": {
        "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}, "nodes": nodes}}}


class VerifyIssues(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *argv, pages=()):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                mock.patch.object(vi, "gh_graphql", side_effect=list(pages)):
            code = vi.main([argv[0], "--dir", self.dir] + list(argv[1:]))
        return code, out.getvalue()

    def fetch(self, *nodes):
        code, out = self.cli("fetch", "--repo", "zio/zio-json", pages=[page(list(nodes))])
        self.assertEqual(code, 0, out)

    def refresh(self, *nodes):
        code, out = self.cli("refresh", pages=[page(list(nodes))])
        self.assertEqual(code, 0, out)
        return out

    def program(self, name, text="echo hello"):
        folder = os.path.join(self.dir, "repro", name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "check.sh"), "w") as handle:
            handle.write(text)
        return os.path.join(folder, "out.txt")

    def ran(self, name):
        self.program(name)
        code, out = self.cli("run", "--min-free-mb", "0", name)
        self.assertEqual(code, 0, out)

    def report(self, verdicts, *extra, checked="JVM only. Not run on JS."):
        with open(os.path.join(self.dir, "checked.md"), "w") as handle:
            handle.write(checked)
        with open(os.path.join(self.dir, "verdicts.json"), "w") as handle:
            json.dump(verdicts, handle)
        path = os.path.join(self.dir, "report.md")
        code, out = self.cli("report", "--tested", "zio-json 1.0", "--out", path, *extra)
        if code:
            self.assertFalse(os.path.exists(path))
            return out
        self.printed = out
        with open(path) as handle:
            return handle.read()

    def test_fetch_reads_every_page_and_keeps_open_prs(self):
        closed = dict(PR, number=8, state="CLOSED")
        code, out = self.cli("fetch", "--repo", "zio/zio-json", pages=[page([node(1)], "c"), page([node(2, prs=[PR, closed])])])
        self.assertEqual(code, 0, out)
        snapshot = vi.load(os.path.join(self.dir, "snapshot.json"))
        self.assertEqual([i["number"] for i in snapshot["issues"]], [1, 2])
        self.assertEqual(snapshot["issues"][1]["prs"], [{"url": PR["url"], "draft": False}])
        self.assertEqual(self.cli("fetch", "--repo", "zio/zio-json")[0], 1)

    def test_fetch_stops_on_archived(self):
        code, out = self.cli("fetch", "--repo", "zio/zio-nio", pages=[page([], archived=True)])
        self.assertEqual(code, 1)
        self.assertIn("ARCHIVED", out)

    def test_run_records_exit_timeout_and_refuses_other_names(self):
        path = self.program("1", "echo hi; exit 3")
        self.assertIn("exit=3", self.cli("run", "--min-free-mb", "0", "1")[1])
        with open(path) as handle:
            self.assertTrue(handle.read().startswith("hi\n"))
        self.program("2", "sleep 30")
        self.assertIn("exit=timeout", self.cli("run", "--min-free-mb", "0", "--timeout", "1", "2")[1])
        self.assertEqual(self.cli("run", "1 2")[0], 1)
        self.assertEqual(self.cli("run", "../issues")[0], 1)

    def test_run_gives_programs_the_default_sigint(self):
        import signal
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            self.program("1", "kill -INT $$; echo survived")
            self.assertNotIn("exit=0", self.cli("run", "--min-free-mb", "0", "1")[1])
        finally:
            signal.signal(signal.SIGINT, old)

    def test_report_needs_refresh(self):
        self.fetch(node(1))
        self.ran("1")
        self.assertIn("refresh first", self.report([{"number": 1, "status": "valid", "next": "fix", "evidence": "x"}]))

    def test_valid_needs_a_current_run(self):
        self.fetch(node(1))
        self.refresh(node(1))
        verdict = [{"number": 1, "status": "valid", "next": "fix", "evidence": "prints 1, expected 2"}]
        self.assertIn("no repro.scala", self.report(verdict))
        self.program("1")
        self.assertIn("never run", self.report(verdict))
        self.ran("1")
        self.program("1", "echo changed")
        self.assertIn("changed after its last run", self.report(verdict))
        self.ran("1")
        self.assertIn("prints 1, expected 2", self.report(verdict))

    def test_fixed_needs_a_control_or_a_source(self):
        self.fetch(node(1))
        self.refresh(node(1))
        self.ran("1")
        verdict = {"number": 1, "status": "fixed", "next": "close", "evidence": "prints 2"}
        self.assertIn("needs a control run", self.report([verdict]))
        self.assertIn("Fixed by #7", self.report([dict(verdict, fixed_by="#7")]))
        os.remove(os.path.join(self.dir, "report.md"))
        self.ran("1-control-0.9")
        self.assertIn("prints 2", self.report([verdict]))

    def test_rules_between_fields(self):
        self.fetch(node(1), node(2, prs=[PR]), node(3), node(4), node(5))
        self.refresh(node(1), node(2, prs=[PR]), node(3), node(4), node(5))
        for n in "12":
            self.ran(n)
        out = self.report([
            {"number": 1, "status": "valid", "next": "close", "evidence": "x"},
            {"number": 2, "status": "valid", "next": "fix", "evidence": "x"},
            {"number": 3, "status": "duplicate", "next": "close", "evidence": "x"},
            {"number": 4, "status": "plan", "next": "keep", "evidence": " "},
            {"number": 6, "status": "plan", "next": "keep", "evidence": "x"}])
        for text in ("#1: status 'valid' goes with", "#2: next 'fix', but a pull request is open",
                     "#3: needs 'duplicate_of'", "#4: no evidence", "#5: no verdict", "#6: not in this job"):
            self.assertIn(text, out)

    def test_public_leaves_out_notes_paths_and_closed(self):
        self.fetch(node(1, "Support @accessible | <b> in `@x`"), node(2, "Gone"))
        self.assertIn("#2 is no longer open", self.refresh(node(1, "Support @accessible | <b> in `@x`"), node(3)))
        self.ran("1")
        verdicts = [{"number": 1, "status": "valid", "next": "decide", "evidence": "ask @alice", "note": "SECRET NOTE"},
                    {"number": 2, "status": "plan", "next": "keep", "evidence": "gone row"}]
        text = self.report(verdicts, "--public")
        self.assertIn("Support `@accessible` \\| &lt;b> in `@x`", text)
        self.assertIn("ask `@alice`", text)
        self.assertIn("Closed meanwhile and not listed: #2", text)
        for word in ("SECRET NOTE", "repro/", "gone row", self.dir):
            self.assertNotIn(word, text)
        private = self.report(verdicts)
        self.assertIn("SECRET NOTE", private)
        self.assertIn("gone row", private)

    def test_mentioning_prs_are_kept_and_warned_about(self):
        merged = dict(PR, number=7, state="MERGED", url="https://github.com/zio/zio-json/pull/7")
        issue = node(1, mentioned=[PR, merged])
        code, out = self.cli("fetch", "--repo", "zio/zio-json", pages=[page([issue])])
        self.assertIn("mentioned in a merged pull request: " + merged["url"], out)
        self.refresh(issue)
        self.ran("1")
        self.report([{"number": 1, "status": "valid", "next": "fix", "evidence": "x"}])
        self.assertIn("an open pull request mentions it: " + PR["url"], self.printed)
        self.assertNotIn(merged["url"], self.printed)

    def test_report_says_what_was_not_verified_and_left_out(self):
        self.fetch(node(1))
        self.refresh(node(1), node(2))
        self.ran("1")
        self.ran("1-control-0.9")
        verdict = [{"number": 1, "status": "fixed", "next": "close", "evidence": "x"}]
        self.assertIn("checked.md is missing or empty", self.report(verdict, checked=" "))
        self.assertIn("a local path", self.report(verdict, "--public", checked="see %s/x" % self.dir))
        text = self.report(verdict)
        for part in ("Not run on JS.", "1 other open issues were not part", "`repro/1`, `repro/1-control-0.9`"):
            self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()
