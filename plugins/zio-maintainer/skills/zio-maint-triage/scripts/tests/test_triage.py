#!/usr/bin/env python3
"""Tests for triage.py. Run: python3 test_triage.py"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import triage  # noqa: E402


def node(number, labels=(), body="text", typename="Issue", title="A title"):
    return {"__typename": typename, "number": number, "title": title, "body": body,
            "createdAt": "2024-01-01T00:00:00Z", "updatedAt": "2024-06-01T00:00:00Z",
            "authorAssociation": "NONE", "author": {"login": "alice"},
            "labels": {"nodes": [{"name": l} for l in labels]}, "reactions": {"totalCount": 2},
            "comments": {"totalCount": 1, "nodes": [{"createdAt": "2024-06-01T00:00:00Z",
                                                     "authorAssociation": "MEMBER", "author": {"login": "bob"}}]}}


def answer(nodes, archived=False):
    return {"repository": {"isArchived": archived, "labels": {"totalCount": 3, "nodes": [
                {"name": "bug", "description": "Something isn't working"},
                {"name": "enhancement", "description": None}, {"name": "question", "description": ""}]}},
            "search": {"issueCount": 40, "pageInfo": {"hasNextPage": True, "endCursor": "x"}, "nodes": nodes}}


class Triage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, name):
        return os.path.join(self.dir, name)

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = triage.main(list(argv))
        return code, out.getvalue()

    def batch(self, nodes, archived=False):
        with open(self.path("answer.json"), "w") as handle:
            json.dump(answer(nodes, archived), handle)
        code, out = self.run_cli("list", "--repo", "zio/zio-json", "--out", self.path("batch.json"),
                                 "--from-json", self.path("answer.json"))
        self.assertEqual(code, 0, out)
        with open(self.path("batch.json")) as handle:
            return json.load(handle), out

    def check(self, proposals):
        with open(self.path("proposals.json"), "w") as handle:
            json.dump(proposals, handle)
        return self.run_cli("check", "--batch", self.path("batch.json"), "--proposals",
                            self.path("proposals.json"), "--table", self.path("table.md"))

    def test_list_shapes_items(self):
        batch, out = self.batch([node(1, body="x" * 5000, title="two\nlines\there"), node(2, typename="PullRequest")])
        first = batch["items"][0]
        self.assertEqual((first["title"], len(first["body"]), first["body_cut"]), ("two lines here", 3000, True))
        self.assertEqual(first["last_comment"], {"author": "bob", "author_role": "member", "date": "2024-06-01"})
        self.assertGreater(first["days_idle"], 300)
        self.assertEqual(batch["items"][1]["type"], "pr")
        self.assertEqual([l["name"] for l in batch["labels"]], ["bug", "enhancement", "question"])
        self.assertIn("2 of 40 matching", out)
        self.assertIn("no:label", batch["search"])

    def test_list_says_archived(self):
        self.assertIn("ARCHIVED", self.batch([node(1)], archived=True)[1])

    def test_list_refuses_bad_input(self):
        self.assertEqual(self.run_cli("list", "--repo", "zio", "--out", self.path("b.json"))[0], 1)
        self.assertEqual(self.run_cli("list", "--repo", "zio/zio", "--limit", "500", "--out", self.path("b.json"))[0], 1)
        self.assertFalse(os.path.exists(self.path("b.json")))

    def test_good_proposals_make_a_table(self):
        self.batch([node(1), node(2), node(3), node(4)])
        code, out = self.check([
            {"number": 1, "action": "label", "labels": ["bug"], "reason": "stack trace from 0.7.3 [fact]"},
            {"number": 2, "action": "duplicate", "duplicate_of": 1, "reason": "same error | same input [estimate]"},
            {"number": 3, "action": "needs-info", "reason": "no version, no input [fact]"},
            {"number": 4, "action": "none", "reason": "a design discussion still going [opinion]"},
        ])
        self.assertEqual(code, 0, out)
        with open(self.path("table.md")) as handle:
            table = handle.read()
        self.assertIn("| 1 | A title |", table)
        self.assertIn("`bug`", table)
        self.assertIn("| #1 |", table)
        self.assertIn("same error \\| same input", table)
        self.assertIn("Nothing was changed on GitHub", table)

    def test_problems_write_no_table(self):
        self.batch([node(1, labels=("bug",)), node(2), node(3), node(4), node(5)])
        code, out = self.check([
            {"number": 1, "action": "label", "labels": ["bug", "needs-triage"], "reason": "r"},
            {"number": 2, "action": "duplicate", "duplicate_of": 2, "reason": "r"},
            {"number": 3, "action": "wontfix", "reason": "r"},
            {"number": 4, "action": "stale", "reason": ""},
            {"number": 4, "action": "none", "reason": "r"},
            {"number": 99, "action": "none", "reason": "r"},
        ])
        self.assertEqual(code, 1)
        for expected in ["no label 'needs-triage'", "#1: already has the label 'bug'", "#2: action 'duplicate' needs",
                         "#3: action 'wontfix'", "#4: no reason", "#4: proposed twice", "#99: not in this batch",
                         "#5: no proposal"]:
            self.assertIn(expected, out)
        self.assertFalse(os.path.exists(self.path("table.md")))

    def test_label_rules(self):
        self.batch([node(1), node(2), node(3)])
        code, out = self.check([
            {"number": 1, "action": "label", "labels": [], "reason": "r"},
            {"number": 2, "action": "none", "labels": ["bug"], "reason": "r"},
            {"number": 3, "action": "close", "duplicate_of": 1, "reason": "r"},
        ])
        self.assertEqual(code, 1)
        for expected in ["#1: action 'label' without labels", "#2: action 'none' takes no labels",
                         "#3: 'duplicate_of' only goes with"]:
            self.assertIn(expected, out)

    def test_private_row_carries_no_details(self):
        self.batch([node(1)])
        self.assertEqual(self.check([{"number": 1, "action": "private", "reason": "x" * 200}])[0], 1)
        self.assertEqual(self.check([{"number": 1, "action": "private", "reason": "told the maintainer"}])[0], 0)


if __name__ == "__main__":
    unittest.main()
