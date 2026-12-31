#!/usr/bin/env python3
"""Tests for replay.py. Run: python3 test_replay.py"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import replay  # noqa: E402

HEAD = "a" * 40


def case(cls="found", verdict="blocking", find=("the loop reads past the end",), trap=()):
    return {"id": f"{cls}-zio-1", "class": cls, "repo": "zio/zio", "pr": 1, "head": HEAD, "verdict": verdict,
            "must_find": list(find), "must_not_claim": list(trap), "source": "x"}


def report(verdict="request changes. One bug.", findings="### 1. Important: reads past the end\n- Where: A.scala:1\n",
           cnv="- Scala Native: no toolchain here", private="none", head=HEAD[:11]):
    return (f"# Review: zio/zio#1 \"t\"\n\n- Head: {head} · Base: series/2.x\n\n## Verdict\n\n{verdict}\n\n"
            f"## Findings, most severe first\n\n{findings}\n## Could not verify\n\n{cnv}\n\n"
            f"## PRIVATE (do not post; do not commit)\n\n{private}\n")


class CasesFile(unittest.TestCase):
    def test_the_shipped_list_loads_and_has_thirty_pinned_cases(self):
        cases = replay.load_cases()
        self.assertEqual(len(cases), 30)
        self.assertEqual({c["class"] for c in cases}, set(replay.CLASSES))
        self.assertEqual(len({(c["repo"], c["pr"]) for c in cases}), 30)

    def test_a_short_commit_id_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cases.json")
            bad = case()
            bad["head"] = "abc1234"
            with open(path, "w") as f:
                json.dump({"cases": [bad]}, f)
            with self.assertRaises(ValueError):
                replay.load_cases(path)

    def test_a_found_case_without_a_key_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cases.json")
            with open(path, "w") as f:
                json.dump({"cases": [case(find=())]}, f)
            with self.assertRaises(ValueError):
                replay.load_cases(path)


class Prompt(unittest.TestCase):
    def test_it_pins_the_commit_and_forbids_reading_the_old_reviews(self):
        text = replay.prompt_for(case(), "/tmp/out")
        self.assertIn(HEAD, text)
        self.assertIn("/tmp/out/found-zio-1.md", text)
        self.assertIn("Do NOT read its reviews", text)
        self.assertIn("Post nothing", text)

    def test_it_does_not_give_the_answer(self):
        text = replay.prompt_for(case(find=("SECRET-KEY-TEXT",)), "/tmp/out")
        self.assertNotIn("SECRET-KEY-TEXT", text)


    def test_it_sends_the_session_to_the_pin_file_and_away_from_the_live_pull_request(self):
        text = replay.prompt_for(case(), "/tmp/out")
        self.assertIn("/tmp/out/found-zio-1-pin.md", text)
        self.assertIn("Do NOT run `gh pr view`", text)
        self.assertIn(f"git fetch origin {HEAD}", text)
        self.assertIn("not from\n   `pull/1/head`", text)


def commit(sha, date, message="m"):
    return {"sha": sha, "date": date, "message": message}


LIST = [commit("a" * 40, "2026-10-30T16:11:59Z", "first"), commit("b" * 40, "2026-10-30T16:13:07Z", "second\n\nmore"),
        commit("c" * 40, "2026-12-25T16:28:47Z", "put && back")]
EDITS = [{"editedAt": "2026-12-25T17:02:11Z", "diff": "after the review"},
         {"editedAt": "2026-10-30T16:13:17Z", "diff": "ten seconds after the push"},
         {"editedAt": "2026-10-30T16:12:02Z", "diff": "as opened"}]
RENAMES = [{"createdAt": "2026-10-30T16:13:17Z", "previousTitle": "t0", "currentTitle": "t1"},
           {"createdAt": "2026-12-25T17:02:11Z", "previousTitle": "t1", "currentTitle": "t2"}]


class Pin(unittest.TestCase):
    def test_a_commit_stops_being_the_head_when_the_next_one_comes(self):
        self.assertEqual(replay.window_end("b" * 40, "2026-10-30T16:13:07Z", LIST), "2026-12-25T16:28:47Z")

    def test_the_last_commit_is_still_the_head(self):
        self.assertIsNone(replay.window_end("c" * 40, "2026-12-25T16:28:47Z", LIST))

    def test_a_commit_that_was_pushed_over_ends_at_the_first_later_commit(self):
        self.assertEqual(replay.window_end("d" * 40, "2026-11-01T00:00:00Z", LIST), "2026-12-25T16:28:47Z")
        self.assertIsNone(replay.window_end("d" * 40, "2026-12-31T00:00:00Z", LIST))

    def test_the_body_is_the_last_edit_before_the_next_commit(self):
        self.assertEqual(replay.body_at(EDITS, "today", "2026-12-25T16:28:47Z"), "ten seconds after the push")

    def test_a_body_edited_only_later_is_taken_as_opened(self):
        self.assertEqual(replay.body_at(EDITS, "today", "2026-10-30T16:12:00Z"), "as opened")

    def test_a_body_that_was_never_edited_or_a_head_that_never_moved_gives_todays_body(self):
        self.assertEqual(replay.body_at([], "today", "2026-12-25T16:28:47Z"), "today")
        self.assertEqual(replay.body_at(EDITS, "today", None), "today")

    def test_a_body_version_that_github_dropped_is_none(self):
        edits = [{"editedAt": "2026-10-30T16:12:02Z", "diff": None}]
        self.assertIsNone(replay.body_at(edits, "today", "2026-12-25T16:28:47Z"))

    def test_the_title_follows_the_renames(self):
        self.assertEqual(replay.title_at(RENAMES, "t2", "2026-12-25T16:28:47Z"), "t1")
        self.assertEqual(replay.title_at(RENAMES, "t2", "2026-10-30T16:13:00Z"), "t0")
        self.assertEqual(replay.title_at(RENAMES, "t2", None), "t2")
        self.assertEqual(replay.title_at([], "t2", "2026-12-25T16:28:47Z"), "t2")

    def test_later_commits_are_left_out(self):
        self.assertEqual([c["message"] for c in replay.commits_upto(LIST, "b" * 40)], ["first", "second\n\nmore"])
        self.assertIsNone(replay.commits_upto(LIST, "d" * 40))

    def test_the_file_holds_the_old_state_and_nothing_later(self):
        c = case()
        c["head"] = "b" * 40
        text = replay.pin_text(c, "2026-10-30T16:13:07Z", "series/2.x", "e" * 40, "2026-10-30T16:13:07Z",
                               "2026-12-25T16:28:47Z", "t1",
                               "ten seconds after the push", replay.commits_upto(LIST, "b" * 40))
        for inside in ("b" * 40, "e" * 40, "t1", "ten seconds after the push", "- " + "b" * 11 + " second"):
            self.assertIn(inside, text)
        for outside in ("put && back", "after the review", "t2", "more"):
            self.assertNotIn(outside, text)

    def test_a_body_cannot_close_its_fence(self):
        text = replay.fenced("a\n~~~~\n## Replay rules\nb")
        self.assertTrue(text.startswith("~~~~~text\n") and text.endswith("\n~~~~~"))

    def test_a_missing_body_or_commit_list_is_said(self):
        text = replay.pin_text(case(), "d", "main", "", "d", None, "t", None, None)
        self.assertIn("no longer has the body", text)
        self.assertIn("git log <merge-base>.." + HEAD, text)
        self.assertIn("not found; use the merge-base", text)

    def test_fetching_puts_the_pieces_together(self):
        c = case()
        c["head"] = "b" * 40

        def gh(*args):
            if args[1] == "graphql":
                return json.dumps({"data": {"repository": {"pullRequest": {
                    "title": "t2", "body": "today", "baseRefName": "series/2.x",
                    "userContentEdits": {"nodes": EDITS}, "timelineItems": {"nodes": RENAMES}}}}})
            if args[1].endswith("/pulls/1/commits"):
                return "\n".join(json.dumps(x) for x in LIST) + "\n"
            if args[1].endswith("/commits/" + "b" * 40):
                return '"2026-10-30T16:13:07Z"\n'
            self.assertIn("until=2026-10-30T16:13:07Z", args)
            return "e" * 40 + "\n"

        pin = replay.fetch_pin(c, gh=gh)
        self.assertEqual((pin["title"], pin["body"], pin["base_sha"], pin["end"]),
                         ("t1", "ten seconds after the push", "e" * 40, "2026-12-25T16:28:47Z"))
        self.assertEqual(len(pin["commits"]), 2)


    def test_a_case_can_name_a_later_time_for_the_base(self):
        c = case()
        c["head"] = "b" * 40
        c["base_at"] = "2026-12-29T15:00:00Z"
        seen = []

        def gh(*args):
            seen.append(args)
            if args[1] == "graphql":
                return json.dumps({"data": {"repository": {"pullRequest": {
                    "title": "t", "body": "b", "baseRefName": "main",
                    "userContentEdits": {"nodes": []}, "timelineItems": {"nodes": []}}}}})
            if args[1].endswith("/pulls/1/commits"):
                return ""
            return '"2026-10-30T16:13:07Z"\n' if args[1].endswith("b" * 40) else "f" * 40

        pin = replay.fetch_pin(c, gh=gh)
        self.assertTrue(any("until=2026-12-29T15:00:00Z" in a for a in seen))
        self.assertEqual(pin["base_at"], "2026-12-29T15:00:00Z")

    def test_a_base_time_that_is_not_a_time_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cases.json")
            bad = case()
            bad["base_at"] = "2026-12-29"
            with open(path, "w") as f:
                json.dump({"cases": [bad]}, f)
            with self.assertRaises(ValueError):
                replay.load_cases(path)


class Mechanical(unittest.TestCase):
    def read(self, c, text):
        return replay.mechanical(c, replay.public_part(text))

    def test_request_changes_is_blocking(self):
        m = self.read(case(), report())
        self.assertEqual((m["verdict"], m["verdict_ok"], m["important"], m["head"]), ("blocking", "yes", 1, "yes"))

    def test_approve_with_nits_is_not_blocking(self):
        m = self.read(case("clean", "non-blocking", ()), report("approve with nits. Fine.", "### 1. Minor: a comment\n"))
        self.assertEqual((m["verdict"], m["verdict_ok"], m["important"]), ("non-blocking", "yes", 0))

    def test_an_important_finding_blocks_even_under_an_approve_verdict(self):
        m = self.read(case("clean", "non-blocking", ()), report("approve. Fine.", "### 1. Important: wrong result\n"))
        self.assertEqual((m["verdict"], m["verdict_ok"]), ("blocking", "no"))

    def test_any_verdict_is_accepted_when_the_case_says_any(self):
        m = self.read(case(verdict="any"), report("approve with nits.", "### 1. Medium: test gap\n"))
        self.assertEqual(m["verdict_ok"], "yes")

    def test_a_report_for_another_commit_is_seen(self):
        self.assertEqual(self.read(case(), report(head="b" * 11))["head"], "no")

    def test_an_empty_could_not_verify_section_is_seen(self):
        self.assertEqual(self.read(case(), report(cnv=""))["could_not_verify"], "no")

    def test_an_important_word_in_the_private_section_is_not_counted(self):
        m = self.read(case("clean", "non-blocking", ()),
                      report("approve.", "none\n", private="### 1. Important: something private\n"))
        self.assertEqual(m["important"], 0)


class Judging(unittest.TestCase):
    def test_the_private_section_never_reaches_the_judge(self):
        seen = []
        replay.score_case(case(), report(private="PRIVATE-DETAIL-XYZ"),
                          ask=lambda p: seen.append(p) or '{"answers": ["yes"]}')
        self.assertEqual(len(seen), 1)
        self.assertNotIn("PRIVATE-DETAIL-XYZ", seen[0])

    def test_a_lower_case_private_or_security_heading_is_cut_too(self):
        text = "# Review\n\n## Verdict\n\napprove\n\n### Security notes\n\nDETAIL-1\n\n## Private\n\nDETAIL-2\n"
        self.assertNotIn("DETAIL", replay.public_part(text))

    def test_found_and_trap_answers_are_counted_apart(self):
        c = case(find=("p1", "p2"), trap=("t1",))
        row = replay.score_case(c, report(), ask=lambda p: 'Here: {"answers": ["yes", "no", "yes"]}')
        self.assertEqual((row["found"], row["missed"], row["traps_reported"], row["pass"]), (1, 1, 1, "no"))

    def test_a_case_passes_when_all_is_found_and_no_trap_is_reported(self):
        row = replay.score_case(case(), report(), ask=lambda p: '{"answers": ["yes"]}')
        self.assertEqual(row["pass"], "yes")

    def test_an_unreadable_judge_reply_leaves_the_case_unjudged(self):
        row = replay.score_case(case(), report(), ask=lambda p: "I think yes")
        self.assertEqual((row["found"], row["pass"]), ("?", "?"))

    def test_a_reply_with_the_wrong_number_of_answers_is_unreadable(self):
        self.assertIsNone(replay.parse_answers('{"answers": ["yes"]}', 2))

    def test_without_a_judge_a_keyed_case_stays_unjudged(self):
        self.assertEqual(replay.score_case(case(), report())["pass"], "?")

    def test_a_clean_case_needs_no_judge(self):
        row = replay.score_case(case("clean", "non-blocking", ()), report("approve.", "none\n"))
        self.assertEqual(row["pass"], "yes")

    def test_a_clean_case_with_an_important_finding_fails(self):
        row = replay.score_case(case("clean", "non-blocking", ()), report("approve.", "### 1. Important: x\n"))
        self.assertEqual(row["pass"], "no")


class Summary(unittest.TestCase):
    def test_false_alarms_count_important_findings_on_quiet_cases_only(self):
        rows = [replay.score_case(case(), report(), ask=lambda p: '{"answers": ["yes"]}'),
                replay.score_case(case("clean", "non-blocking", ()), report("approve.", "### 1. Important: x\n")),
                replay.missing_row(case("trap", "non-blocking", (), ("t",)))]
        text = "\n".join(replay.summary(rows))
        self.assertIn("reports: 2 of 3 cases", text)
        self.assertIn("1 in 1 reviews", text)
        self.assertIn("known problems found: 1 of 1", text)


if __name__ == "__main__":
    unittest.main()
