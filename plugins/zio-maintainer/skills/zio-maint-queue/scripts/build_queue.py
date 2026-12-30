#!/usr/bin/env python3
"""Build the review queue for zio pull requests from live GitHub data and local review reports.

The queue is a derived view: every column but `note` is recomputed on each run, so it is never
edited by hand. `note` is the maintainer's column and is carried over by (repo, number).

  build_queue.py --repo zio/zio --repo zio/zio-http --out queue/reviews.tsv --reports reports

Reads GitHub with `gh api graphql` (read-only). Standard library only.
Exit 0: file written. Exit 1: a problem was printed, nothing written.
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time

COLUMNS = ["repo", "number", "state", "kind", "ci", "merge", "mine", "head", "created", "updated", "size",
           "author", "decision", "reviewed_head", "report", "verdict", "posted", "note", "title"]
# Order in which a maintainer should look at rows. Within a state: oldest first.
STATE_ORDER = ["re-review", "queued", "claimed", "reviewed"]
BOT_LOGINS = {"dependabot", "renovate", "scala-steward", "github-actions", "zio-scala-steward",
              "copilot-swe-agent", "mergify", "zio-assistant"}
DOC_FILE = re.compile(r"(^|/)docs?/|\.mdx?$|(^|/)website/|^README|^CHANGELOG|^LICENSE", re.I)

QUERY = """
query($q: String!, $cursor: String) {
  viewer { login }
  search(query: $q, type: ISSUE, first: 40, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number title isDraft createdAt updatedAt additions deletions changedFiles
        headRefOid baseRefName reviewDecision mergeable
        author { login __typename }
        repository { nameWithOwner }
        files(first: 50) { nodes { path } }
        commits(last: 1) { nodes { commit { statusCheckRollup {
          state
          contexts(first: 100) { totalCount nodes {
            __typename
            ... on CheckRun { status conclusion }
            ... on StatusContext { state }
          } }
        } } } }
        reviews(last: 40) { nodes { author { login } state submittedAt commit { oid } } }
      }
    }
  }
}
"""


def gh_graphql(query, variables, tries=4):
    """One GraphQL call through gh. Retries: GitHub answers 502 and TLS timeouts now and then."""
    cmd = ["gh", "api", "graphql", "-f", "query=" + query]
    for key, value in variables.items():
        if value is not None:
            cmd += ["-f", "%s=%s" % (key, value)]
    last = ""
    for attempt in range(tries):
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if done.returncode == 0:
            return json.loads(done.stdout)["data"]
        last = done.stderr.strip() or done.stdout.strip()
        time.sleep(3 * (attempt + 1))
    raise RuntimeError("gh api graphql failed: " + last[:300])


def fetch(scopes, include_drafts):
    """Return (viewer login, list of pull request nodes) for search scopes like 'repo:zio/zio'."""
    viewer, nodes = "", []
    for scope in scopes:
        q = scope + " is:pr is:open" + ("" if include_drafts else " draft:false")
        cursor = None
        while True:
            data = gh_graphql(QUERY, {"q": q, "cursor": cursor})
            viewer = data["viewer"]["login"]
            search = data["search"]
            if search["issueCount"] > 1000:
                raise RuntimeError("%s matches %d pull requests; GitHub search returns 1000 at most. "
                                   "List repositories one by one with --repo." % (scope, search["issueCount"]))
            nodes += [n for n in search["nodes"] if n]
            if not search["pageInfo"]["hasNextPage"]:
                break
            cursor = search["pageInfo"]["endCursor"]
    return viewer, nodes


def clean(text):
    """One line, no tabs: a title is outside text and must not break the table."""
    return re.sub(r"\s+", " ", text or "").strip()


def is_bot(author):
    if not author:
        return False
    login = author.get("login", "")
    return (author.get("__typename") == "Bot" or login.endswith("[bot]")
            or login.lower().replace("app/", "") in BOT_LOGINS)


def kind_of(node):
    """bot, docs or code. Whether code is a performance change is the reader's judgement."""
    if is_bot(node.get("author")):
        return "bot"
    paths = [f["path"] for f in (node.get("files") or {}).get("nodes", [])]
    if paths and node.get("changedFiles", 0) <= len(paths) and all(DOC_FILE.search(p) for p in paths):
        return "docs"
    return "code"


ROLLUP = {"SUCCESS": "pass", "FAILURE": "fail", "ERROR": "fail", "PENDING": "pending", "EXPECTED": "pending"}
CHECK_FAILED = {"FAILURE", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}
CHECK_FINE = {"SUCCESS", "NEUTRAL", "SKIPPED"}


# GitHub computes this lazily: the first read of a pull request often says UNKNOWN.
MERGE = {"MERGEABLE": "clean", "CONFLICTING": "conflict"}


def ci_of(node):
    """pass, fail, cancelled, pending or none for the head commit.

    GitHub's rollup state says FAILURE when a check was only cancelled (a newer push, a stopped
    run), so the single checks decide: a real failure wins, then anything still running, then
    cancelled. The rollup alone is used when the checks are missing or were not all read.
    """
    commits = (node.get("commits") or {}).get("nodes", [])
    rollup = (commits[-1]["commit"].get("statusCheckRollup") if commits else None) or {}
    overall = ROLLUP.get(rollup.get("state"), "none")
    contexts = rollup.get("contexts") or {}
    checks = [c for c in contexts.get("nodes") or [] if c]
    if not checks:
        return overall
    seen = set()
    for check in checks:
        if check.get("__typename") == "StatusContext":
            seen.add(ROLLUP.get(check.get("state"), "pending"))
        elif check.get("status") != "COMPLETED":
            seen.add("pending")
        elif check.get("conclusion") in CHECK_FAILED:
            seen.add("fail")
        elif check.get("conclusion") == "CANCELLED":
            seen.add("cancelled")
        elif check.get("conclusion") in CHECK_FINE:
            seen.add("pass")
        else:
            seen.add("fail")  # a conclusion this script does not know: do not call it fine
    if "fail" in seen:
        return "fail"
    if contexts.get("totalCount", len(checks)) > len(checks):
        return overall  # more checks exist than were read
    for value in ("pending", "cancelled", "pass"):
        if value in seen:
            return value
    return overall


def same_commit(a, b):
    """Reports often hold a short SHA."""
    return bool(a) and bool(b) and (a.startswith(b) or b.startswith(a))


REPORT_TITLE = re.compile(r"^# (?:Re-?review|Review)(?: of)?:? +([\w.-]+/[\w.-]+) *(?:PR *)?#(\d+)", re.I | re.M)
# A reviewed commit: "Head: <sha>", "Head `<sha>`", "new head <sha>", "head still <sha>".
REPORT_HEAD = re.compile(r"\bhead\b[^0-9a-f`\n]{0,12}`?([0-9a-f]{7,40})\b", re.I)
REPORT_UPDATE = re.compile(r"^#+ *update\b", re.I)
REPORT_POSTED = re.compile(r"^- Posted on GitHub: +(\S+)", re.M)
REPORT_VERDICT = re.compile(r"^## Verdict[^\n]*\n+([^\n]+)", re.M)
VERDICTS = ["approve with nits", "request changes", "approve", "comment", "close"]
HEADER_LINES = 15


def read_report(path):
    """Pick repo, number, reviewed commits, posted and verdict out of one review report.

    None if the file is not a review report. The header written by zio-maint-review is the
    contract; older free-form headers are read as well as they allow. Only these fields are read:
    the rest of a report (it can hold a PRIVATE section) is never copied anywhere.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read(400_000)
    except OSError:
        return None
    title = REPORT_TITLE.search(text)
    if not title:
        return None
    lines = text.splitlines()
    # Commits this report says it reviewed: the header, plus every "Update ... new head" heading.
    where = lines[:HEADER_LINES] + [line for line in lines[HEADER_LINES:] if REPORT_UPDATE.match(line)]
    heads = []
    for line in where:
        heads += [h for h in REPORT_HEAD.findall(line) if h not in heads]
    posted, verdict_line = REPORT_POSTED.search(text), REPORT_VERDICT.search(text)
    verdict = ""
    if verdict_line:
        low = verdict_line.group(1).lower()
        verdict = next((v for v in VERDICTS if v in low), "")
    return {"repo": title.group(1), "number": int(title.group(2)), "heads": heads,
            "posted": "yes" if posted and posted.group(1).lower().startswith("yes") else "no",
            "verdict": verdict, "path": path, "mtime": os.path.getmtime(path)}


def scan_reports(folder):
    """Newest report per (repo, number) under a folder, two levels deep."""
    found = {}
    if not folder or not os.path.isdir(folder):
        return found
    for root, dirs, files in os.walk(folder):
        depth = os.path.relpath(root, folder).count(os.sep)
        dirs[:] = [d for d in dirs if not d.startswith(".") and not d.endswith("-evidence")
                   and "private" not in d.lower() and depth < 1]
        for name in files:
            if not name.endswith(".md") or "security" in name.lower() or "private" in name.lower():
                continue
            report = read_report(os.path.join(root, name))
            if report:
                key = (report["repo"].lower(), report["number"])
                if key not in found or report["mtime"] > found[key]["mtime"]:
                    found[key] = report
    return found


def shown_path(path, base_dir):
    """Relative inside the desk folder, absolute outside it."""
    rel = os.path.relpath(path, base_dir)
    return path if rel.startswith("..") else rel


def build_rows(nodes, viewer, reports, claims, notes, include_bots, base_dir):
    rows = []
    for node in nodes:
        repo, number, head = node["repository"]["nameWithOwner"], node["number"], node["headRefOid"]
        kind = kind_of(node)
        if kind == "bot" and not include_bots:
            continue
        key = (repo.lower(), number)
        author_login = (node.get("author") or {}).get("login", "")
        own = bool(viewer) and author_login.lower() == viewer.lower()
        report = reports.get(key)
        mine = [r for r in (node.get("reviews") or {}).get("nodes", [])
                if viewer and (r.get("author") or {}).get("login") == viewer and r.get("state") != "PENDING"]
        mine_at_head = any(same_commit((r.get("commit") or {}).get("oid", ""), head) for r in mine)
        if report and any(same_commit(h, head) for h in report["heads"]):
            state = "reviewed"
        elif mine_at_head:
            state = "reviewed"
        elif report or mine:
            state = "re-review"
        elif ("%s-%d" % (repo.replace("/", "-"), number)).lower() in claims:
            state = "claimed"
        else:
            state = "queued"
        # The commit the last review looked at: what a re-review diffs against.
        mine_commits = [(r.get("commit") or {}).get("oid", "") for r in mine]
        reviewed_head = head if state == "reviewed" else (
            report["heads"][-1] if report and report["heads"] else (mine_commits[-1] if mine_commits else ""))
        posted = "yes" if mine_at_head or (report and state == "reviewed" and report["posted"] == "yes") else "no"
        rows.append({
            "repo": repo, "number": str(number), "state": state, "kind": kind, "ci": ci_of(node),
            "merge": MERGE.get(node.get("mergeable"), "unknown"), "mine": "yes" if own else "no",
            "head": head, "created": node["createdAt"][:10], "updated": node["updatedAt"][:10],
            "size": "+%d/-%d" % (node.get("additions", 0), node.get("deletions", 0)),
            "author": clean((node.get("author") or {}).get("login", "ghost")),
            "decision": (node.get("reviewDecision") or "none").lower(),
            "reviewed_head": reviewed_head,
            "report": shown_path(report["path"], base_dir) if report else "",
            "verdict": report["verdict"] if report else "",
            "posted": posted, "note": notes.get(key, ""), "title": clean(node.get("title"))[:120],
        })
    # Within a state: rows the maintainer can act on first, oldest first; then rows that wait for
    # their author (a failed check, a conflict); the maintainer's own pull requests last.
    rows.sort(key=lambda r: (STATE_ORDER.index(r["state"]), r["kind"] == "bot", r["mine"] == "yes",
                             r["ci"] == "fail" or r["merge"] == "conflict",
                             r["created"], r["repo"], int(r["number"])))
    return rows


def read_old(path):
    """Return ({(repo, number): note}, set of keys) from the previous queue file."""
    notes, keys = {}, set()
    if os.path.isfile(path):
        with open(path, newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle, delimiter="\t"):
                try:
                    key = (row["repo"].lower(), int(row["number"]))
                except (KeyError, ValueError):
                    continue
                keys.add(key)
                if (row.get("note") or "").strip():
                    notes[key] = clean(row["note"])
    return notes, keys


def read_claims(folder):
    """Names of the claim folders of other sessions (zio-maint-rules §9): <owner>-<repo>-<n>."""
    return {name.lower() for name in os.listdir(folder)} if os.path.isdir(folder) else set()


def write_rows(path, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--repo", action="append", default=[], help="owner/name; repeat for several")
    parser.add_argument("--org", help="every repository of one organization (at most 1000 open pull requests)")
    parser.add_argument("--out", default="review-queue.tsv", help="queue file to write (default: ./review-queue.tsv)")
    parser.add_argument("--reports", help="folder with review reports (default: 'reports' beside the "
                                          "queue file's folder, else the folder of the queue file)")
    parser.add_argument("--claims", help="claims folder (default: .claims beside the reports folder)")
    parser.add_argument("--include-bots", action="store_true", help="keep dependency-bot pull requests")
    parser.add_argument("--include-drafts", action="store_true")
    parser.add_argument("--from-json", help="read {'viewer': login, 'nodes': [...]} from a file instead of GitHub")
    args = parser.parse_args(argv)

    scopes = ["repo:" + r for r in args.repo] + (["org:" + args.org] if args.org else [])
    if not scopes and not args.from_json:
        print("Give --repo owner/name (repeatable) or --org name.", file=sys.stderr)
        return 1
    bad = [r for r in args.repo if not re.match(r"^[\w.-]+/[\w.-]+$", r)]
    if bad:
        print("Not owner/name: " + ", ".join(bad), file=sys.stderr)
        return 1

    out = os.path.abspath(args.out)
    out_dir = os.path.dirname(out)
    desk = os.path.dirname(out_dir) if os.path.basename(out_dir) == "queue" else out_dir
    reports_dir = os.path.abspath(args.reports) if args.reports else (
        os.path.join(desk, "reports") if os.path.isdir(os.path.join(desk, "reports")) else desk)
    claims_dir = os.path.abspath(args.claims) if args.claims else os.path.join(desk, ".claims")

    try:
        if args.from_json:
            with open(args.from_json, encoding="utf-8") as handle:
                data = json.load(handle)
            viewer, nodes = data.get("viewer", ""), data["nodes"]
        else:
            viewer, nodes = fetch(scopes, args.include_drafts)
            if any(n.get("mergeable") == "UNKNOWN" for n in nodes):
                # The first read made GitHub start computing; a second read usually has the answer.
                time.sleep(5)
                viewer, nodes = fetch(scopes, args.include_drafts)
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as problem:
        print("Could not read the pull requests: %s" % problem, file=sys.stderr)
        return 1

    notes, old_keys = read_old(out)
    rows = build_rows(nodes, viewer, scan_reports(reports_dir), read_claims(claims_dir), notes,
                      args.include_bots, desk)
    write_rows(out, rows)

    now_keys = {(r["repo"].lower(), int(r["number"])) for r in rows}
    counts = {s: sum(1 for r in rows if r["state"] == s) for s in STATE_ORDER}
    print("Wrote %s: %d rows (%s)" % (out, len(rows), ", ".join("%s %d" % (s, counts[s]) for s in STATE_ORDER)))
    print("Open pull requests read: %d; left out: %d (bots unless --include-bots)" % (len(nodes), len(nodes) - len(rows)))
    if old_keys:
        gone = sorted(old_keys - now_keys)
        print("New since the last run: %d. Left the queue (merged, closed, draft or bot): %d%s" % (
            len(now_keys - old_keys), len(gone),
            (": " + ", ".join("%s#%d" % k for k in gone[:20])) if gone else ""))
        lost = [k for k in gone if k in notes]
        if lost:
            print("Notes dropped with their rows: " + "; ".join("%s#%d: %s" % (k[0], k[1], notes[k]) for k in lost))
    return 0


if __name__ == "__main__":
    sys.exit(main())
