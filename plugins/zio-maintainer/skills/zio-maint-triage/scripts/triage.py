#!/usr/bin/env python3
"""Listing and checking for issue triage. The script reads and checks; the judgement is the model's.

  triage.py list    --repo zio/zio-json --out batch.json [--limit 25] [--prs] [--all] [--query "..."]
  triage.py similar --repo zio/zio-json --number 123 "decoder option field missing"
  triage.py check   --batch batch.json --proposals proposals.json --table proposals.md

`list` writes one batch: the repository's labels and the open issues to triage (oldest first,
unlabelled only unless --all). `similar` searches the same repository for possible duplicates.
`check` refuses proposals that name a label the repository does not have, skip an item, or lack a
reason, and writes the table the maintainer reads.

Reads GitHub with `gh api graphql` (read-only); never writes to GitHub. Standard library only.
Exit 0: done. Exit 1: problems printed, nothing written.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
import time

ACTIONS = {
    "label": "add the labels",
    "duplicate": "same report as duplicate_of",
    "needs-info": "cannot be acted on until the reporter answers",
    "stale": "old and quiet: ask whether it still happens",
    "close": "already fixed, answered, or not about this repository",
    "none": "nothing to change",
    "private": "reads like a vulnerability report: the maintainer decides, nothing is drafted",
}
BODY_LIMIT = 3000

LIST_QUERY = """
query($q: String!, $owner: String!, $name: String!, $n: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    isArchived
    labels(first: 100, orderBy: {field: NAME, direction: ASC}) { totalCount nodes { name description } }
  }
  search(query: $q, type: ISSUE, first: $n, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on Issue { %(fields)s }
      ... on PullRequest { %(fields)s isDraft }
    }
  }
}
""" % {"fields": """__typename number title body createdAt updatedAt authorAssociation
        author { login } labels(first: 20) { nodes { name } }
        reactions { totalCount }
        comments(last: 1) { totalCount nodes { createdAt authorAssociation author { login } } }"""}

SIMILAR_QUERY = """
query($q: String!) {
  search(query: $q, type: ISSUE, first: 15) {
    nodes {
      ... on Issue { __typename number title state createdAt closedAt }
      ... on PullRequest { __typename number title state createdAt closedAt }
    }
  }
}
"""


def gh_graphql(query, variables, tries=4):
    """One GraphQL call through gh. Retries: GitHub answers 502 and TLS timeouts now and then."""
    cmd = ["gh", "api", "graphql", "-f", "query=" + query]
    for key, value in variables.items():
        if value is not None:
            cmd += ["-F" if isinstance(value, int) else "-f", "%s=%s" % (key, value)]
    last = ""
    for attempt in range(tries):
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if done.returncode == 0:
            return json.loads(done.stdout)["data"]
        last = done.stderr.strip() or done.stdout.strip()
        if "Could not resolve" in last:
            break
        time.sleep(3 * (attempt + 1))
    raise RuntimeError("gh api graphql failed: " + last[:300])


def one_line(text):
    return re.sub(r"\s+", " ", text or "").strip()


def days_since(stamp, now):
    then = datetime.datetime.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    return (now - then).days


def shape_item(node, now):
    """The fields a triager needs from one issue or pull request. Text in it is outside text."""
    body = node.get("body") or ""
    comments = node.get("comments") or {}
    last = (comments.get("nodes") or [None])[-1]
    return {
        "number": node["number"],
        "type": "pr" if node.get("__typename") == "PullRequest" else "issue",
        "title": one_line(node.get("title")),
        "author": (node.get("author") or {}).get("login", "ghost"),
        "author_role": (node.get("authorAssociation") or "NONE").lower(),
        "created": node["createdAt"][:10],
        "updated": node["updatedAt"][:10],
        "days_idle": days_since(node["updatedAt"], now),
        "labels": [label["name"] for label in (node.get("labels") or {}).get("nodes", [])],
        "comments": comments.get("totalCount", 0),
        "last_comment": None if not last else {
            "author": (last.get("author") or {}).get("login", "ghost"),
            "author_role": (last.get("authorAssociation") or "NONE").lower(),
            "date": last["createdAt"][:10]},
        "reactions": (node.get("reactions") or {}).get("totalCount", 0),
        "body": body[:BODY_LIMIT],
        "body_cut": len(body) > BODY_LIMIT,
    }


def split_repo(repo):
    if not re.match(r"^[\w.-]+/[\w.-]+$", repo or ""):
        raise ValueError("Not owner/name: %r" % repo)
    return repo.split("/", 1)


def cmd_list(args):
    owner, name = split_repo(args.repo)
    if not 1 <= args.limit <= 100:
        raise ValueError("--limit is 1 to 100; triage in batches")
    q = "repo:%s is:open is:%s%s sort:created-asc" % (
        args.repo, "pr" if args.prs else "issue", "" if args.all else " no:label")
    if args.query:
        q += " " + args.query
    if args.from_json:
        with open(args.from_json, encoding="utf-8") as handle:
            data = json.load(handle)
    else:
        data = gh_graphql(LIST_QUERY, {"q": q, "owner": owner, "name": name, "n": args.limit, "cursor": None})
    repository = data["repository"]
    if repository is None:
        raise ValueError("Repository %s not found (moved to zio-archive?)" % args.repo)
    now = datetime.datetime.now(datetime.timezone.utc)
    batch = {
        "repo": args.repo,
        "archived": repository["isArchived"],
        "read_at": now.strftime("%Y-%m-%dT%H:%MZ"),
        "search": q,
        "matching": data["search"]["issueCount"],
        "labels": [{"name": l["name"], "description": l.get("description") or ""}
                   for l in repository["labels"]["nodes"]],
        "labels_cut": repository["labels"]["totalCount"] > len(repository["labels"]["nodes"]),
        "items": [shape_item(node, now) for node in data["search"]["nodes"] if node],
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(batch, handle, indent=1, ensure_ascii=False)
    print("Wrote %s: %d of %d matching (%s)" % (args.out, len(batch["items"]), batch["matching"], q))
    print("Labels in %s: %d%s" % (args.repo, len(batch["labels"]),
                                  " (more exist; only the first 100 were read)" if batch["labels_cut"] else ""))
    if batch["archived"]:
        print("ARCHIVED repository: it gets no work.")
    return 0


def cmd_similar(args):
    split_repo(args.repo)
    words = one_line(re.sub(r"[^\w\s.#-]", " ", args.words))
    if not words:
        raise ValueError("Give a few words to search for")
    data = gh_graphql(SIMILAR_QUERY, {"q": "repo:%s %s%s" % (args.repo, "" if args.with_prs else "is:issue ", words)})
    hits = [n for n in data["search"]["nodes"] if n and n["number"] != args.number]
    for node in hits:
        print("#%d\t%s\t%s\t%s\t%s" % (
            node["number"], "pr" if node["__typename"] == "PullRequest" else "issue",
            node["state"].lower(), node["createdAt"][:10], one_line(node["title"])[:110]))
    print("%d possible matches for %r. A match in words is not a duplicate: read it before proposing one."
          % (len(hits), words))
    return 0


def check_proposals(batch, proposals):
    """Return (problems, rows). Rows are in batch order."""
    problems = []
    if not isinstance(proposals, list):
        return ["The proposals file must hold a list of objects."], []
    known = {label["name"] for label in batch["labels"]}
    items = {item["number"]: item for item in batch["items"]}
    seen, rows = {}, []
    for index, entry in enumerate(proposals):
        where = "entry %d" % (index + 1)
        if not isinstance(entry, dict) or not isinstance(entry.get("number"), int):
            problems.append("%s: needs an integer 'number'" % where)
            continue
        number = entry["number"]
        where = "#%d" % number
        if number not in items:
            problems.append("%s: not in this batch" % where)
            continue
        if number in seen:
            problems.append("%s: proposed twice" % where)
            continue
        seen[number] = entry
        action = entry.get("action")
        labels = entry.get("labels") or []
        reason = one_line(entry.get("reason") or "")
        duplicate_of = entry.get("duplicate_of")
        if action not in ACTIONS:
            problems.append("%s: action %r is not one of %s" % (where, action, ", ".join(ACTIONS)))
            continue
        if not isinstance(labels, list) or not all(isinstance(l, str) for l in labels):
            problems.append("%s: 'labels' must be a list of names" % where)
            continue
        for label in labels:
            if label not in known:
                problems.append("%s: the repository has no label %r" % (where, label))
            elif label in items[number]["labels"]:
                problems.append("%s: already has the label %r" % (where, label))
        if action == "label" and not labels:
            problems.append("%s: action 'label' without labels" % where)
        if action in ("none", "private") and labels:
            problems.append("%s: action %r takes no labels" % (where, action))
        if action == "duplicate":
            if not isinstance(duplicate_of, int) or duplicate_of == number:
                problems.append("%s: action 'duplicate' needs 'duplicate_of', the number of another issue" % where)
        elif duplicate_of is not None:
            problems.append("%s: 'duplicate_of' only goes with action 'duplicate'" % where)
        if not reason:
            problems.append("%s: no reason" % where)
        if action == "private" and len(reason) > 80:
            problems.append("%s: keep the reason of a 'private' row to a few words; details go to the maintainer, not into this file" % where)
    for number in items:
        if number not in seen:
            problems.append("#%d: no proposal. Every item of the batch gets one row; use 'none' with a reason." % number)
    if not problems:
        rows = [(items[n], seen[n]) for n in items]
    return problems, rows


def cell(text):
    return one_line(text).replace("|", "\\|")


def render_table(batch, rows):
    counts = {}
    for _, entry in rows:
        counts[entry["action"]] = counts.get(entry["action"], 0) + 1
    out = ["# Triage proposals: %s" % batch["repo"], "",
           "- Read from GitHub: %s · Search: `%s` · In this batch: %d of %d matching" % (
               batch["read_at"], batch["search"], len(batch["items"]), batch["matching"]),
           "- Proposals only. Nothing was changed on GitHub.",
           "- " + ", ".join("%s %d" % (a, counts[a]) for a in ACTIONS if a in counts), "",
           "| # | Title | Idle | Action | Labels to add | Duplicate of | Reason |",
           "|---|---|---|---|---|---|---|"]
    for item, entry in rows:
        out.append("| %d | %s | %dd | %s | %s | %s | %s |" % (
            item["number"], cell(item["title"])[:80], item["days_idle"], entry["action"],
            ", ".join("`%s`" % l for l in entry.get("labels") or []) or "",
            ("#%d" % entry["duplicate_of"]) if entry.get("duplicate_of") else "",
            cell(entry.get("reason") or "")))
    return "\n".join(out) + "\n"


def cmd_check(args):
    with open(args.batch, encoding="utf-8") as handle:
        batch = json.load(handle)
    with open(args.proposals, encoding="utf-8") as handle:
        proposals = json.load(handle)
    problems, rows = check_proposals(batch, proposals)
    if problems:
        print("%d problem(s); no table written:" % len(problems))
        for problem in problems:
            print("- " + problem)
        return 1
    with open(args.table, "w", encoding="utf-8") as handle:
        handle.write(render_table(batch, rows))
    print("Wrote %s: %d proposals" % (args.table, len(rows)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("list", help="write one batch of open issues to triage")
    p.add_argument("--repo", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--limit", type=int, default=25)
    p.add_argument("--prs", action="store_true", help="pull requests instead of issues")
    p.add_argument("--all", action="store_true", help="also items that already have a label")
    p.add_argument("--query", help="extra GitHub search words, e.g. 'created:<2025-01-01'")
    p.add_argument("--from-json", help="read the GraphQL answer from a file instead of GitHub")
    p.set_defaults(run=cmd_list)

    p = sub.add_parser("similar", help="search the repository for possible duplicates")
    p.add_argument("--repo", required=True)
    p.add_argument("--number", type=int, default=0, help="the issue being triaged; left out of the result")
    p.add_argument("--with-prs", action="store_true", help="also pull requests (a merged fix can show an issue is done)")
    p.add_argument("words")
    p.set_defaults(run=cmd_similar)

    p = sub.add_parser("check", help="check proposals against the batch and write the table")
    p.add_argument("--batch", required=True)
    p.add_argument("--proposals", required=True)
    p.add_argument("--table", required=True)
    p.set_defaults(run=cmd_check)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.TimeoutExpired) as problem:
        print("Stopped: %s" % problem, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
