---
name: zio-maint-show-review
description: >
  Show the exact draft review comments for a zio pull request, rechecked against the live PR, ready
  for the maintainer to approve. Use when asked "show the review", "show me the comments you would
  post", "what would you post on #1234", or after zio-maint-review finishes. Read-only: posts nothing.
argument-hint: "[PR number or URL; default: the PR of this conversation or branch]"
allowed-tools: Read, Glob, Grep, Bash, Skill
---

# zio-maint-show-review

Show the maintainer the exact text you would post. Post nothing. Rules: `zio-maint-rules` §5 (public text).

1. **Find the findings.** The review in this conversation, else the report file for this PR. No review yet → say so and stop. Never invent findings.
2. **Read the live PR.** `gh pr view <pr> -R <owner/repo> --json state,isDraft,headRefOid,author,url` and the reviews and comments already on it.
   - Head differs from the reviewed commit → say so; recheck the affected findings before showing.
   - A point somebody already raised → drop it, say which.
3. **Write the drafts.**
   - One line comment per finding that belongs to a line. The line must be in the PR's diff, right side. Not in the diff → nearest related diff line, else the summary.
   - Summary: overall result and points with no line. Short. Minor points may be folded into it.
   - Each line comment starts with one bold label: `**Important:**`, `**Medium:**` or `**Minor:**`.
   - Small obvious fix → ` ```suggestion ` block replacing exactly the commented lines; outside the diff → plain code block. Say what was not tested.
   - Agent's voice. No header. Summary and every comment end with the line `Written by an LLM`.
   - Nothing private or security-like. Tell the maintainer about those separately, outside the drafts.
4. **Show**, most important first: number, `path:line`, full text in a quote block. Never shorten or paraphrase: this is the text being approved.
5. **Recommend** approve, comment or request changes, one sentence why. End with: `/zio-maintainer:zio-maint-post-review` posts these texts as a comment; add `approve` or `request-changes` to post with that verdict.
