# Review report template

Copy the skeleton. Keep every section, in this order, even when empty (write "none"). Plain English, short sentences. Each statement ends with [fact], [estimate] or [opinion].

```markdown
# Review: <owner/repo>#<n> "<title>"

- Head: <sha> · Base: <branch> @ <merge-base sha> · Author: <login> · Reviewed: <YYYY-MM-DD>
- Posted on GitHub: no
- Trial merge with <base>: clean | conflicts in <files>
- CI at review time: <pass>/<fail>/<pending>/<skipped>

## What this PR does, in plain English

10–15 short sentences for a reader who does not know the internals: the problem, the change,
why the result is the same or better, what the tests and any numbers claim. Define terms in passing.

## Verdict

approve | approve with nits | request changes | comment | close. One sentence why.

## Findings, most severe first

### 1. Important: <one line>
- Where: `path/File.scala:123` (head)
- What: ...
- Evidence: <command run and its result, or "by reading: ...">
- Suggested fix: ... (tried: yes/no)

### 2. Medium: ...
### 3. Minor: ...

## Claims in the PR body

| Claim | Result | How checked |
|---|---|---|
| "..." | holds / does not hold / not verified | ran X / read Y |

## Tests and mutation check

- New tests fail on base: yes/no/not applicable (how checked)
- Mutations: <k> of <n> survive: <which branches>
- Stability: ...

## Compatibility

Public API / binary (MiMa), Scala versions, platforms, defaults, docs.

## Overlap and merge order

Other open PRs touching the same lines; stacked on; which merges first.

## Could not verify

- <what> : <why> (no memory for sbt, platform not available, ...)

## Suggested review comments (not posted)

Summary:
> <overall result in 2–4 sentences>
>
> Written by an LLM

1. `path/File.scala:123`
> **Important:** ...
>
> Written by an LLM

## Notes on the skills

What in zio-maint-* (or zio-perf-*) helped, was wrong, or was missing during this review. Suggested fix.

## Evidence

Folder: `<report name>-evidence/` : list of probes, logs, commands.

## PRIVATE (do not post; do not commit)

Security-like findings, pre-existing bugs, anything not for public text. "none" if empty.
```

Rules:
- Summary-only form: when every point is Minor or off the diff, the section holds the summary (points as a short list inside it) and the line "No line comments: <why>". The summary has no severity label.
- "Posted on GitHub" is updated by `zio-maint-post-review` with the review URL and verdict.
- The draft comments in the report are the text the maintainer approves. Change one → it must be shown again.
- The PRIVATE section never goes into a draft, a message to another session beyond one `[URGENT] SECURITY` line, or a pushed file.
