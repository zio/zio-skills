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
