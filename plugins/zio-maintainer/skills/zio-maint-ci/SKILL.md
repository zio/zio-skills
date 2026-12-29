---
name: zio-maint-ci
description: >
  Wait until every CI check on a zio pull request (or a default branch) has finished, then report
  pass/fail counts and, for each failure, whether the change caused it or it matches a known flaky
  check or infrastructure problem. Use for "watch CI", "is CI green?", "why did CI fail on #1234",
  "is this failure flaky?". Read-only: it never re-runs, fixes, pushes or comments.
argument-hint: "[PR number or URL; default: PR of the current branch]"
allowed-tools: Read, Grep, Bash
---

# zio-maint-ci

Rules: `zio-maint-rules` §4 (pending ≠ green).

1. **Resolve the PR and its repo.**
   - URL → repo and number from it. Bare number → the repo the PR lives in, not the fork: in a fork checkout use `zio/<repo>` (`gh pr checks <n>` without `-R` looks in the wrong place).
   - No argument → `gh pr view --json number,url`; nothing → `gh pr list -R <owner/repo> --head <branch> --state all`.
   - Note the head: `gh pr view <n> -R <owner/repo> --json headRefOid -q .headRefOid`.
2. **Wait for checks to appear.** Just after a push `gh pr checks` can say "no checks reported" and exit 1. Not a failure: look again after a minute, up to 5 minutes, before reporting that no CI ran. No foreground `sleep` loops; use a background watcher.
3. **Watch in the background** so the session is notified at the end:
   `gh pr checks <n> -R <owner/repo> --watch --interval 60 > <scratch>/ci-<n>.txt 2>&1; echo "exit $?" >> <scratch>/ci-<n>.txt`
   Exit codes: 0 all passed, 1 a check failed (or none), 8 still pending.
4. **When it ends, read live state again**, not the watcher's file:
   - `headRefOid` changed → new watcher, wait again.
   - `gh pr checks <n> -R <owner/repo> --json bucket -q '.[].bucket' | sort | uniq -c`
   - Anything `pending` → back to step 3.
5. **Classify each failed or cancelled check.**
   `gh pr checks <n> -R <owner/repo> --json name,bucket,link -q '.[] | select(.bucket=="fail" or .bucket=="cancel")'`
   `gh run view <run-id> -R <owner/repo> --log-failed | tail -80`
   Compare with `references/known-flakes.md` and with the diff:

   | Verdict | When | Say |
   |---|---|---|
   | caused by the change | failing test or file is touched by the diff, or the error names changed code | the failing line and why |
   | known flake / infra | signature matches `known-flakes.md` | which entry; "one re-run is reasonable" |
   | unknown | neither | the last log lines; does the same job fail on the default branch? (`gh run list -R <owner/repo> -b <default> -L 5`) |

   "Lint" failing right after a zio-sbt bump → workflows need regenerating (`sbt ciGenerateGithubWorkflow`), caused by the change.
6. **Report in 2–6 lines:** counts per bucket, head short SHA, each failure with name, link and verdict, PR URL last.
7. **Read-only.** A re-run is the maintainer's yes, once: `gh run rerun <id> --failed`. The same flake twice → report it, do not re-run again. Never re-run publish or release jobs.

New flake signature seen twice on unrelated PRs → write it under "Notes on the skills" in your report with repo, job, signature and run ids, so it can be added to `known-flakes.md`.
