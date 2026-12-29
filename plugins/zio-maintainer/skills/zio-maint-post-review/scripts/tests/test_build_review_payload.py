#!/usr/bin/env python3
"""Tests for build_review_payload.py. Run: python3 test_build_review_payload.py"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import build_review_payload as b  # noqa: E402

DIFF = """diff --git a/core/A.scala b/core/A.scala
index 111..222 100644
--- a/core/A.scala
+++ b/core/A.scala
@@ -10,4 +10,5 @@ object A {
   val a = 1
-  val b = 2
+  val b = 3
+  val c = 4
   val d = 5
diff --git a/gone.txt b/gone.txt
deleted file mode 100644
--- a/gone.txt
+++ /dev/null
@@ -1 +0,0 @@
-bye
"""
SHA = "a" * 40
OK = "**Minor:** rename this.\n\nWritten by an LLM"


def drafts(*comments, summary="Looks fine.\n\nWritten by an LLM"):
    return {"summary": summary, "comments": list(comments)}


class Lines(unittest.TestCase):
    def test_right_side(self):
        self.assertEqual(b.right_side_lines(DIFF), {"core/A.scala": {10, 11, 12, 13}})


class Check(unittest.TestCase):
    def setUp(self):
        self.lines = b.right_side_lines(DIFF)

    def test_good(self):
        self.assertEqual(b.check(drafts({"path": "core/A.scala", "line": 11, "body": OK}), self.lines), [])

    def test_range(self):
        c = {"path": "core/A.scala", "line": 12, "start_line": 11, "body": OK}
        self.assertEqual(b.check(drafts(c), self.lines), [])
        self.assertEqual(b.build(drafts(c), SHA, "COMMENT")["comments"][0]["start_side"], "RIGHT")

    def test_no_label(self):
        c = {"path": "core/A.scala", "line": 11, "body": "rename this.\n\nWritten by an LLM"}
        self.assertTrue(any("must start with" in p for p in b.check(drafts(c), self.lines)))

    def test_two_labels(self):
        c = {"path": "core/A.scala", "line": 11, "body": "**Minor:** a. **Medium:** b.\n\nWritten by an LLM"}
        self.assertTrue(any("more than one" in p for p in b.check(drafts(c), self.lines)))

    def test_no_footer(self):
        c = {"path": "core/A.scala", "line": 11, "body": "**Minor:** rename this."}
        self.assertTrue(any("last line" in p for p in b.check(drafts(c), self.lines)))

    def test_footer_not_last(self):
        c = {"path": "core/A.scala", "line": 11, "body": "**Minor:** x\nWritten by an LLM\nPS more"}
        self.assertTrue(any("last line" in p for p in b.check(drafts(c), self.lines)))

    def test_summary_footer(self):
        self.assertTrue(any(p.startswith("summary") for p in b.check(drafts(summary="Fine."), self.lines)))

    def test_line_outside_diff(self):
        c = {"path": "core/A.scala", "line": 99, "body": OK}
        self.assertTrue(any("not on the right side" in p for p in b.check(drafts(c), self.lines)))

    def test_file_outside_diff(self):
        c = {"path": "other.scala", "line": 1, "body": OK}
        self.assertTrue(any("not in the diff" in p for p in b.check(drafts(c), self.lines)))

    def test_deleted_file(self):
        c = {"path": "gone.txt", "line": 1, "body": OK}
        self.assertTrue(any("not in the diff" in p for p in b.check(drafts(c), self.lines)))

    def test_private_marker(self):
        c = {"path": "core/A.scala", "line": 11, "body": "**Minor:** see PRIVATE section.\n\nWritten by an LLM"}
        self.assertTrue(any("private marker" in p for p in b.check(drafts(c), self.lines)))

    def test_scala_private_keyword_is_fine(self):
        c = {"path": "core/A.scala", "line": 11, "body": "**Minor:** make it `private val`.\n\nWritten by an LLM"}
        self.assertEqual(b.check(drafts(c), self.lines), [])

    def test_empty(self):
        self.assertTrue(b.check({"summary": "", "comments": []}, self.lines))

    def test_no_diff_skips_line_check(self):
        c = {"path": "other.scala", "line": 1, "body": OK}
        self.assertEqual(b.check(drafts(c), None), [])


class Main(unittest.TestCase):
    def run_main(self, d, commit=SHA):
        with tempfile.TemporaryDirectory() as t:
            dp, fp, op = (os.path.join(t, n) for n in ("d.json", "p.diff", "o.json"))
            json.dump(d, open(dp, "w"))
            open(fp, "w").write(DIFF)
            code = b.main(["--drafts", dp, "--commit", commit, "--diff", fp, "--out", op])
            return code, (json.load(open(op)) if os.path.exists(op) else None)

    def test_writes_payload(self):
        code, payload = self.run_main(drafts({"path": "core/A.scala", "line": 11, "body": OK}))
        self.assertEqual(code, 0)
        self.assertEqual(payload["commit_id"], SHA)
        self.assertEqual(payload["event"], "COMMENT")
        self.assertEqual(payload["comments"][0]["side"], "RIGHT")

    def test_refuses_and_writes_nothing(self):
        code, payload = self.run_main(drafts({"path": "core/A.scala", "line": 11, "body": "bad"}))
        self.assertEqual((code, payload), (1, None))

    def test_short_sha(self):
        code, payload = self.run_main(drafts(), commit="abc123")
        self.assertEqual((code, payload), (1, None))


if __name__ == "__main__":
    unittest.main()
