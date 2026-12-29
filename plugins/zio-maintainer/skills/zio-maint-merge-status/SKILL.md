---
name: zio-maint-merge-status
description: >
  Say whether a pull request is merged, closed or still open, and what it waits for, from the live
  GitHub state. Use for "is it merged?", "did #1234 land?", "what is blocking this PR?". Read-only.
argument-hint: "[PR number or URL; default: PR of the current branch]"
allowed-tools: Bash
---

# zio-maint-merge-status

1. **Resolve the PR.**
   - Number or URL → use it. Bare number → repo from the checkout (`gh repo view --json nameWithOwner`); in a fork checkout also try the upstream repo (`zio/<repo>`).
   - No argument → `gh pr view`. Nothing found → `gh pr list -R <owner/repo> --head <branch> --state all`. Always `--state all`, or merged and closed PRs are missed.
2. **Read live state, never memory:**
   `gh pr view <pr> -R <owner/repo> --json number,title,state,isDraft,mergedAt,mergedBy,mergeCommit,closedAt,baseRefName,mergeStateStatus,reviewDecision,url`
3. **Report in 2–4 lines:**
   - **MERGED**: when, by whom, merge commit short SHA, base branch.
   - **CLOSED (not merged)**: when, and the last comment if it says why.
   - **OPEN**: draft or ready, review decision, merge state (clean, blocked, behind, conflicting), the one thing it waits for.
   - End with the PR URL.
4. Read-only. No merge, comment, push or change. `mergeStateStatus` from a list call can be stale; trust the single-PR read.
