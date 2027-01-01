#!/usr/bin/env python3
"""Bookkeeping for checking open issues against a release. The programs and verdicts are the model's.

  verify_issues.py fetch   --repo zio/zio-json --dir job [--only 12,34]
  verify_issues.py run     --dir job [--timeout 150] [--min-free-mb 2500] 12 34 34-control-0.7.1
  verify_issues.py refresh --dir job
  verify_issues.py report  --dir job --tested "zio-json 0.9.0" --out report.md [--public]

`fetch` saves every open issue with its comments and open linked pull requests. `run` runs
job/repro/<name>/repro.scala (scala-cli) or check.sh (bash) and saves the output in out.txt.
`refresh` reads again which issues and linked pull requests are open. `report` checks
job/verdicts.json and job/checked.md and writes the report; --public leaves out notes, local paths and issues that
are no longer open, and keeps outside text from notifying people.

Reads GitHub with `gh api graphql`; never writes to GitHub. Standard library only.
Exit 0: done. Exit 1: problems printed (report: nothing written; run: something did not run).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time

STATUSES = {
    "valid": "still happens, or still missing",
    "fixed": "no longer happens, or was added",
    "answered": "a question with its answer in the thread or the docs",
    "duplicate": "same report as duplicate_of",
    "not-reproduced": "tried, did not happen; not shown to be fixed",
    "plan": "a plan or tracker, nothing to run",
}
NEXT = [
    ("fix-first", "Ready to fix, first: lost data, hangs, crashes, wrong results"),
    ("fix", "Ready to fix: clear defects and small agreed changes"),
    ("fix-small", "Ready to fix, small: docs, messages, small additions"),
    ("pr-open", "A pull request is open"),
    ("decide", "Needs a decision, a design or benchmarks"),
    ("later", "Waits for a later version"),
    ("blocked", "Blocked by another repository"),
    ("ask", "Not reproduced"),
    ("close", "Can probably be closed"),
    ("keep", "Stays open, nothing to fix"),
]
ALLOWED = {
    "valid": {"fix-first", "fix", "fix-small", "pr-open", "decide", "later", "blocked"},
    "fixed": {"close", "keep"}, "answered": {"close", "keep"}, "duplicate": {"close"},
    "not-reproduced": {"ask", "pr-open"}, "plan": {"keep", "close"},
}
PUBLIC_LIMIT = 65536
PROGRAMS = ("repro.scala", "check.sh")

FULL = """title body createdAt updatedAt author { login } authorAssociation
  labels(first: 30) { nodes { name } }
  comments(first: 60) { totalCount nodes { createdAt body authorAssociation author { login } } }"""
LIST_QUERY = """
query($owner: String!, $name: String!, $n: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    isArchived
    issues(states: OPEN, first: $n, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number %s
        closedByPullRequestsReferences(first: 10, includeClosedPrs: false) { nodes { number state isDraft url } }
        timelineItems(last: 50, itemTypes: [CROSS_REFERENCED_EVENT]) { nodes { ... on CrossReferencedEvent {
          source { ... on PullRequest { number state isDraft url title } } } } } }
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


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1, ensure_ascii=False)


def open_issues(repo, fields, page):
    if not re.match(r"^[\w.-]+/[\w.-]+$", repo or ""):
        raise ValueError("Not owner/name: %r" % repo)
    owner, name = repo.split("/", 1)
    nodes, cursor = [], None
    while True:
        data = gh_graphql(LIST_QUERY % fields, {"owner": owner, "name": name, "n": page, "cursor": cursor})
        repository = data["repository"]
        if repository is None:
            raise ValueError("Repository %s not found (moved to zio-archive?)" % repo)
        if repository["isArchived"]:
            raise ValueError("ARCHIVED repository: it gets no work.")
        nodes += repository["issues"]["nodes"]
        info = repository["issues"]["pageInfo"]
        if not info["hasNextPage"]:
            return nodes
        cursor = info["endCursor"]


def open_prs(node):
    refs = (node.get("closedByPullRequestsReferences") or {}).get("nodes") or []
    return [{"url": p["url"], "draft": p["isDraft"]} for p in refs if p["state"] == "OPEN"]


def mentions(node):
    """Pull requests that name the issue without being linked to it: often the one that fixed it."""
    linked = {p["url"] for p in open_prs(node)}
    found = {}
    for item in (node.get("timelineItems") or {}).get("nodes") or []:
        source = (item or {}).get("source") or {}
        if source.get("url") and source["url"] not in linked:
            found[source["url"]] = {"url": source["url"], "state": source["state"].lower(), "title": source["title"]}
    return list(found.values())


def cmd_fetch(args):
    index = os.path.join(args.dir, "snapshot.json")
    if os.path.exists(index):
        raise ValueError("%s exists; use refresh, or another --dir" % index)
    nodes = open_issues(args.repo, FULL, 25)
    if args.only:
        wanted = {int(n) for n in args.only.split(",")}
        nodes = [n for n in nodes if n["number"] in wanted]
        missing = wanted - {n["number"] for n in nodes}
        if missing:
            print("Not an open issue: " + ", ".join("#%d" % n for n in sorted(missing)))
    os.makedirs(os.path.join(args.dir, "issues"), exist_ok=True)
    os.makedirs(os.path.join(args.dir, "repro"), exist_ok=True)
    cut = []
    for node in nodes:
        save(os.path.join(args.dir, "issues", "%d.json" % node["number"]), node)
        if node["comments"]["totalCount"] > len(node["comments"]["nodes"]):
            cut.append(node["number"])
    save(index, {"repo": args.repo, "read_at": now_utc(), "refreshed_at": None, "issues": [
        {"number": n["number"], "title": n["title"], "open": True, "prs": open_prs(n), "mentioned_in": mentions(n)}
        for n in nodes]})
    print("Saved %d open issues of %s in %s" % (len(nodes), args.repo, args.dir))
    for node in nodes:
        for pr in mentions(node):
            if pr["state"] != "closed":
                print("#%d is mentioned in a %s pull request: %s %s" % (node["number"], pr["state"], pr["url"], pr["title"]))
    if cut:
        print("Only the first 60 comments were saved for: " + ", ".join("#%d" % n for n in cut))
    return 0


def cmd_refresh(args):
    path = os.path.join(args.dir, "snapshot.json")
    snapshot = load(path)
    live = {n["number"]: n for n in open_issues(snapshot["repo"], "title", 100)}
    known = {i["number"] for i in snapshot["issues"]}
    for issue in snapshot["issues"]:
        node = live.get(issue["number"])
        before = {p["url"] for p in issue["prs"]}
        if issue["open"] and node is None:
            print("#%d is no longer open" % issue["number"])
        issue["open"] = node is not None
        if node:
            issue["title"], issue["prs"] = node["title"], open_prs(node)
            issue["mentioned_in"] = mentions(node)
            after = {p["url"] for p in issue["prs"]}
            for url in sorted(after - before):
                print("#%d has a new open pull request: %s" % (issue["number"], url))
            for url in sorted(before - after):
                print("#%d: this pull request is not open any more: %s" % (issue["number"], url))
    snapshot["refreshed_at"] = now_utc()
    snapshot["not_in_job"] = len(set(live) - known)
    save(path, snapshot)
    print("Open now: %d of %d. Open issues outside this job: %d" % (
        sum(i["open"] for i in snapshot["issues"]), len(known), snapshot["not_in_job"]))
    return 0


def program_of(folder):
    for name in PROGRAMS:
        if os.path.isfile(os.path.join(folder, name)):
            return os.path.join(folder, name)
    return None


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:16]


def free_mb():
    """Available memory, or None where /proc is missing (macOS)."""
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            return int(re.search(r"MemAvailable:\s+(\d+)", handle.read()).group(1)) // 1024
    except (OSError, AttributeError):
        return None


def default_sigint():
    # A job started in the background ignores SIGINT and its children inherit that: a program that
    # tests ctrl-c would then pass or hang for the wrong reason.
    signal.signal(signal.SIGINT, signal.SIG_DFL)


def run_one(folder, timeout):
    """Run the folder's program; write out.txt; return the result line."""
    program = program_of(folder)
    name = os.path.basename(program)
    cmd = ["bash", name] if name == "check.sh" else [
        "scala-cli", "run", name, "--java-opt", "-Xmx700m", "--suppress-outdated-dependency-warning"]
    sha, started = digest(program), time.time()
    with open(os.path.join(folder, "out.txt"), "w", encoding="utf-8") as out:
        process = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=subprocess.STDOUT, start_new_session=True, preexec_fn=default_sigint)
        try:
            code = str(process.wait(timeout=timeout))
        except subprocess.TimeoutExpired:
            code = "timeout"
        try:
            os.killpg(process.pid, signal.SIGKILL)  # the group this call started, nothing else
        except (ProcessLookupError, PermissionError):
            pass
        process.wait()
    result = "exit=%s seconds=%d program=%s" % (code, time.time() - started, sha)
    with open(os.path.join(folder, "out.txt"), "a", encoding="utf-8") as out:
        out.write("\n" + result + "\n")
    return result


def cmd_run(args):
    bad = 0
    for name in args.names:
        folder = os.path.join(args.dir, "repro", name)
        if not re.match(r"^\d+(-control-[\w.-]+)?$", name) or not program_of(folder):
            print("%s\tnot run: needs repro/<number> or repro/<number>-control-<version> with %s" % (
                name, " or ".join(PROGRAMS)))
            bad += 1
            continue
        for _ in range(60):
            free = free_mb()
            if free is None or free >= args.min_free_mb:
                break
            time.sleep(10)
        else:
            print("%s\tnot run: under %d MB of memory free for 10 minutes" % (name, args.min_free_mb))
            bad += 1
            continue
        print("%s\t%s" % (name, run_one(folder, args.timeout)), flush=True)
    return 1 if bad else 0


def run_problem(folder):
    """Why the folder does not count as a run, or None."""
    program = program_of(folder)
    if not program:
        return "no repro.scala or check.sh"
    try:
        with open(os.path.join(folder, "out.txt"), encoding="utf-8", errors="replace") as handle:
            last = handle.read().rstrip().rsplit("\n", 1)[-1]
    except OSError:
        return "never run"
    match = re.match(r"^exit=\S+ seconds=\d+ program=(\w+)$", last)
    if not match:
        return "out.txt was not written by `run`"
    if match.group(1) != digest(program):
        return "the program changed after its last run"
    return None


def controls(root, number):
    prefix = "%d-control-" % number
    names = sorted(os.listdir(root)) if os.path.isdir(root) else []
    return [n for n in names if n.startswith(prefix)]


def check_verdicts(snapshot, verdicts, root):
    if not isinstance(verdicts, list):
        return ["verdicts.json must hold a list of objects."]
    problems, seen = [], set()
    issues = {i["number"]: i for i in snapshot["issues"]}
    for index, entry in enumerate(verdicts):
        if not isinstance(entry, dict) or not isinstance(entry.get("number"), int):
            problems.append("entry %d: needs an integer 'number'" % (index + 1))
            continue
        number = entry["number"]
        say = lambda text: problems.append("#%d: %s" % (number, text))
        if number not in issues:
            say("not in this job")
            continue
        if number in seen:
            say("two verdicts")
            continue
        seen.add(number)
        status, step = entry.get("status"), entry.get("next")
        if status not in STATUSES:
            say("status %r is not one of %s" % (status, ", ".join(STATUSES)))
            continue
        if step not in ALLOWED[status]:
            say("status %r goes with next = %s" % (status, ", ".join(sorted(ALLOWED[status]))))
        if not str(entry.get("evidence") or "").strip():
            say("no evidence")
        if issues[number]["open"]:
            if step == "pr-open" and not issues[number]["prs"] and not entry.get("pr"):
                say("next 'pr-open', but no open pull request is linked; name it in 'pr'")
            if str(step).startswith("fix") and issues[number]["prs"]:
                say("next %r, but a pull request is open: %s" % (step, issues[number]["prs"][0]["url"]))
        if status == "duplicate" and (not isinstance(entry.get("duplicate_of"), int) or entry["duplicate_of"] == number):
            say("needs 'duplicate_of', the number of another issue")
        if status in ("valid", "fixed", "not-reproduced"):
            problem = run_problem(os.path.join(root, str(number)))
            if problem:
                say("status %r needs a run in repro/%d: %s" % (status, number, problem))
        names = controls(root, number)
        for name in names:
            problem = run_problem(os.path.join(root, name))
            if problem:
                say("repro/%s: %s" % (name, problem))
        if status == "fixed" and not names and not entry.get("fixed_by"):
            say("status 'fixed' needs a control run on an older version (repro/%d-control-<version>) "
                "or 'fixed_by', the pull request or release" % number)
    for number in issues:
        if number not in seen:
            problems.append("#%d: no verdict" % number)
    return problems


def quiet(text, public):
    """Text outside code marks cannot act as HTML nor, in public, notify anyone."""
    parts = re.split(r"(`[^`]*`)", text)
    for i in range(0, len(parts), 2):
        parts[i] = parts[i].replace("<", "&lt;")
        if public:
            parts[i] = re.sub(r"(?<![\w/`])@[\w-]+(?:/[\w-]+)?@?", lambda m: "`%s`" % m.group(0), parts[i])
    return "".join(parts)


def cell(text, public):
    return quiet(re.sub(r"\s+", " ", str(text)).strip(), public).replace("|", "\\|")


def render(snapshot, verdicts, tested, public, checked, root):
    issues = {i["number"]: i for i in snapshot["issues"]}
    gone = sorted(n for n, i in issues.items() if not i["open"])
    shown = sorted((v for v in verdicts if not (public and v["number"] in gone)), key=lambda v: v["number"])
    read = snapshot["refreshed_at"] or snapshot["read_at"]
    groups = [(title, [v for v in shown if v["next"] == key]) for key, title in NEXT]
    groups = [(title, rows) for title, rows in groups if rows]
    out = [] if public else ["# %s: open issues checked against %s" % (snapshot["repo"], tested), ""]
    out += ["%d open issues of %s were checked against %s. Issue and pull request state read %s." % (
                len(issues), snapshot["repo"], tested, read), "",
            "Nothing was closed or changed because of this check. The groups are proposals."]
    if snapshot.get("not_in_job"):
        out += ["", "%d other open issues were not part of this check." % snapshot["not_in_job"]]
    if gone:
        out += ["", "Closed meanwhile%s: %s." % (" and not listed" if public else "", ", ".join("#%d" % n for n in gone))]
    out += ["", "| Group | Issues |", "|---|---|"]
    out += ["| %s | %d |" % (title, len(rows)) for title, rows in groups]
    out += ["", "## How this was checked, and what was not verified", "", quiet(checked.strip(), public)]
    for title, rows in groups:
        out += [""] + (["<details><summary>%s (%d)</summary>" % (title, len(rows))] if public
                       else ["## %s (%d)" % (title, len(rows))]) + [""]
        out += ["| Issue | Title | Status | Result |%s" % ("" if public else " Reproducer | Note |"),
                "|---|---|---|---|%s" % ("" if public else "---|---|")]
        for v in rows:
            issue, result = issues[v["number"]], cell(v["evidence"], public)
            links = [p["url"] + (" (draft)" if p["draft"] else "") for p in issue["prs"]] or (
                [str(v["pr"])] if v.get("pr") else [])
            if v["next"] == "pr-open" and links:
                result += ". " + ", ".join(links)
            if v.get("fixed_by"):
                result += ". Fixed by " + cell(v["fixed_by"], public)
            if v.get("duplicate_of"):
                result += ". Same as #%d" % v["duplicate_of"]
            row = "| #%d | %s | %s | %s |" % (v["number"], cell(issue["title"], public), v["status"], result)
            if not public:
                folders = ["%d" % v["number"]] + controls(root, v["number"])
                row += " %s | %s |" % (", ".join("`repro/%s`" % f for f in folders), cell(v.get("note") or "", public))
            out.append(row)
        if public:
            out += ["", "</details>"]
    return "\n".join(out) + "\n"


def cmd_report(args):
    snapshot = load(os.path.join(args.dir, "snapshot.json"))
    verdicts = load(os.path.join(args.dir, "verdicts.json"))
    if not snapshot["refreshed_at"]:
        raise ValueError("Run refresh first: issues and pull requests move during the job")
    root = os.path.join(args.dir, "repro")
    problems = check_verdicts(snapshot, verdicts, root)
    checked, path = "", os.path.join(args.dir, "checked.md")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as handle:
            checked = handle.read()
    if not checked.strip():
        problems.append("%s is missing or empty: platform, Scala and JDK used, and what was not verified" % path)
    text = "" if problems else render(snapshot, verdicts, args.tested, args.public, checked, root)
    if args.public:
        for private in {os.path.expanduser("~"), os.path.abspath(args.dir)}:
            if private in text:
                problems.append("a local path (%s) is in the public text" % private)
    issues = {i["number"]: i for i in snapshot["issues"]}
    for entry in [] if problems else verdicts:
        for pr in issues[entry["number"]].get("mentioned_in") or []:
            if entry["next"].startswith("fix") and pr["state"] == "open":
                print("Look at this first: #%d is %r, but an open pull request mentions it: %s" % (
                    entry["number"], entry["next"], pr["url"]))
    if args.public and len(text) > PUBLIC_LIMIT - 1500:
        problems.append("%d characters: GitHub takes %d, and the text around the tables needs room" % (len(text), PUBLIC_LIMIT))
    if problems:
        print("%d problem(s); no report written:" % len(problems))
        for problem in problems:
            print("- " + problem)
        return 1
    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write(text)
    print("Wrote %s: %d verdicts, %d characters" % (args.out, len(verdicts), len(text)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("fetch", help="save the open issues of a repository")
    p.add_argument("--repo", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument("--only", help="issue numbers, comma separated")
    p.set_defaults(run=cmd_fetch)

    p = sub.add_parser("run", help="run reproducers one after another and save their output")
    p.add_argument("--dir", required=True)
    p.add_argument("--timeout", type=int, default=150, help="seconds per program")
    p.add_argument("--min-free-mb", type=int, default=2500, help="wait until this much memory is available")
    p.add_argument("names", nargs="+", help="<number> or <number>-control-<version>")
    p.set_defaults(run=cmd_run)

    p = sub.add_parser("refresh", help="read again what is open")
    p.add_argument("--dir", required=True)
    p.set_defaults(run=cmd_refresh)

    p = sub.add_parser("report", help="check verdicts.json and write the report")
    p.add_argument("--dir", required=True)
    p.add_argument("--tested", required=True, help="what was tested, e.g. 'ZIO 2.2.0'")
    p.add_argument("--out", required=True)
    p.add_argument("--public", action="store_true", help="text for a GitHub issue draft")
    p.set_defaults(run=cmd_report)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.TimeoutExpired) as problem:
        print("Stopped: %s" % problem, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
