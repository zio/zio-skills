#!/usr/bin/env python3
"""Build and check the JSON payload for one GitHub pull request review.

Reads review drafts ({"summary": str, "comments": [{"path", "line", "start_line"?, "body"}]}),
refuses drafts that break the public-text rules of zio-maint-rules, and writes the payload for
`gh api -X POST repos/<owner>/<repo>/pulls/<n>/reviews --input <file>`.

Exit 0: payload written. Exit 1: problems printed, nothing written. Standard library only.
"""
import argparse
import json
import re
import sys

LABELS = ("**Important:**", "**Medium:**", "**Minor:**")
FOOTER = "Written by an LLM"
EVENTS = ("COMMENT", "APPROVE", "REQUEST_CHANGES")
# Words that mark text that must stay out of public comments.
# Case-sensitive on purpose: Scala code in a comment may say `private val`.
PRIVATE_MARKERS = re.compile(r"\bPRIVATE\b|(?i:do not post)|\[URGENT\]|SECURITY-PRIVATE")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def right_side_lines(diff_text):
    """Map path -> set of line numbers that a review comment may target (right side of the diff)."""
    result, path, line = {}, None, None
    for raw in diff_text.splitlines():
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            path = None if target == "/dev/null" else re.sub(r"^b/", "", target)
            if path is not None:
                result.setdefault(path, set())
            line = None
        elif raw.startswith("--- ") or raw.startswith("diff --git"):
            line = None
        elif raw.startswith("@@"):
            m = HUNK.match(raw)
            line = int(m.group(1)) if m else None
        elif line is not None and path is not None:
            if raw.startswith("+") or raw.startswith(" "):
                result[path].add(line)
                line += 1
            elif raw.startswith("-") or raw.startswith("\\"):
                pass
            else:
                line = None
    return result


def last_line(text):
    lines = [l for l in text.rstrip().splitlines() if l.strip()]
    return lines[-1].strip() if lines else ""


def check(drafts, diff_lines):
    problems = []
    summary = drafts.get("summary", "")
    comments = drafts.get("comments", [])
    if not isinstance(summary, str) or not isinstance(comments, list):
        return ["drafts must be {\"summary\": string, \"comments\": list}"]
    if not summary.strip() and not comments:
        problems.append("nothing to post: empty summary and no comments")
    texts = [("summary", summary)] if summary.strip() else []
    for i, c in enumerate(comments, 1):
        where = f"comment {i}"
        for key in ("path", "line", "body"):
            if key not in c:
                problems.append(f"{where}: missing \"{key}\"")
        if any(k not in c for k in ("path", "line", "body")):
            continue
        where = f"comment {i} ({c['path']}:{c['line']})"
        body = c["body"]
        texts.append((where, body))
        starts = [label for label in LABELS if body.lstrip().startswith(label)]
        if not starts:
            problems.append(f"{where}: must start with one of {', '.join(LABELS)}")
        if sum(body.count(label) for label in LABELS) > 1:
            problems.append(f"{where}: more than one severity label; split the comment")
        if not isinstance(c["line"], int) or c["line"] < 1:
            problems.append(f"{where}: \"line\" must be a positive integer")
            continue
        start = c.get("start_line")
        if start is not None and (not isinstance(start, int) or start < 1 or start >= c["line"]):
            problems.append(f"{where}: \"start_line\" must be an integer below \"line\"")
            continue
        if diff_lines is not None:
            allowed = diff_lines.get(c["path"])
            if allowed is None:
                problems.append(f"{where}: file is not in the diff")
            else:
                wanted = range(start if start is not None else c["line"], c["line"] + 1)
                missing = [n for n in wanted if n not in allowed]
                if missing:
                    problems.append(f"{where}: line(s) {missing} not on the right side of the diff")
    for where, text in texts:
        if last_line(text) != FOOTER:
            problems.append(f"{where}: last line must be exactly \"{FOOTER}\"")
        if PRIVATE_MARKERS.search(text):
            problems.append(f"{where}: holds a private marker (PRIVATE / do not post / [URGENT]); remove private content")
    return problems


def build(drafts, commit, event):
    payload = {"commit_id": commit, "event": event, "body": drafts.get("summary", ""), "comments": []}
    for c in drafts.get("comments", []):
        item = {"path": c["path"], "line": c["line"], "side": "RIGHT", "body": c["body"]}
        if c.get("start_line") is not None:
            item["start_line"] = c["start_line"]
            item["start_side"] = "RIGHT"
        payload["comments"].append(item)
    return payload


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--drafts", required=True, help="JSON file with the drafts")
    p.add_argument("--commit", required=True, help="full head SHA the review is pinned to")
    p.add_argument("--event", default="COMMENT", choices=EVENTS)
    p.add_argument("--diff", help="unified diff of the PR (gh pr diff); enables the line check")
    p.add_argument("--out", required=True, help="where to write the payload")
    a = p.parse_args(argv)

    with open(a.drafts, encoding="utf-8") as f:
        drafts = json.load(f)
    problems = []
    if not re.fullmatch(r"[0-9a-f]{40}", a.commit):
        problems.append("--commit must be the full 40-character head SHA")
    diff_lines = None
    if a.diff:
        with open(a.diff, encoding="utf-8", errors="replace") as f:
            diff_lines = right_side_lines(f.read())
    problems += check(drafts, diff_lines)
    if problems:
        print("REFUSED: fix these, show the new text to the maintainer, then run again:", file=sys.stderr)
        for line in problems:
            print(f"  - {line}", file=sys.stderr)
        return 1
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(build(drafts, a.commit, a.event), f, ensure_ascii=False, indent=2)
    n = len(drafts.get("comments", []))
    print(f"OK: {a.event} review with {n} line comment(s) written to {a.out}"
          + ("" if a.diff else " (lines NOT checked: no --diff)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
