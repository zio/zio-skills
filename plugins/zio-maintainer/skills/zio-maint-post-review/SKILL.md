---
name: zio-maint-post-review
description: >
  Post the review drafts that were already shown to the maintainer, as one GitHub review pinned to
  the reviewed commit, then read it back. Only the maintainer starts this, by typing the command;
  typing it is the approval for the exact texts last shown and nothing else.
argument-hint: "[approve | comment | request-changes] [PR number or URL] [which drafts, e.g. 1,3]; default: comment, all drafts"
disable-model-invocation: true
allowed-tools: Read, Bash, Write, Skill
---

# zio-maint-post-review

Post the shown drafts as one GitHub review. Rules: `zio-maint-rules` §1, §5.

Arguments: $ARGUMENTS
- Verdict: `approve`, `comment`, `request-changes`. Default `comment`. Never approve or request changes unless the maintainer typed it.
  - A bare "post" or "yes, post it" is a yes for the text, not for a verdict → post as `comment`, and say in the report line that it is not an approval and how to approve (the Approve button with an empty body, so the text is not posted twice on one commit).
  - You recommended `approve` and they answered only "post" → still `comment`.
- PR: default = the PR of the drafts shown in this conversation.
- Drafts: default all; numbers select some.

1. **Approval covers the text?** No drafts shown in this conversation, or they changed since → run `zio-maint-show-review`, stop, wait.
2. **Live PR.** `gh pr view <pr> -R <owner/repo> --json state,headRefOid,author,url`; `gh api user --jq .login`; existing reviews and comments.
   - Merged or closed → stop, ask.
   - Head ≠ reviewed commit → stop, say what changed, ask.
   - Same drafts already posted → stop, say so.
   - The maintainer is the PR author → GitHub allows only `comment`; another verdict asked → ask.
3. **Build and check the payload** with the script, never by hand. Write the drafts to `<scratch>/drafts.json`:
   `{"summary": "...", "comments": [{"path": "...", "line": N, "start_line": M, "body": "..."}]}` (`start_line` only for several lines), save the diff, then:
   ```bash
   gh pr diff <n> -R <owner/repo> > <scratch>/pr.diff
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/zio-maint-post-review/scripts/build_review_payload.py" \
     --drafts <scratch>/drafts.json --commit <head sha> --event COMMENT --diff <scratch>/pr.diff \
     --out <scratch>/payload.json
   ```
   It refuses (exit 1, reasons listed) when a comment lacks its bold label, a text lacks the `Written by an LLM` last line, a line is not on the right side of the diff, or a text holds a private marker. A text that needs any change → show the new text, wait for a yes.
4. **Post once.** `gh api -X POST repos/<owner>/<repo>/pulls/<n>/reviews --input <scratch>/payload.json`
   Failure → do not retry blindly: list the reviews first (`gh api repos/<owner>/<repo>/pulls/<n>/reviews`). None of yours on this commit with this text → retry once. One is there → go to step 5; never post a second.
5. **Verify.** Read back the review (`gh api repos/<owner>/<repo>/pulls/<n>/reviews`) and `gh api --paginate repos/<owner>/<repo>/pulls/<n>/comments`. Compare count, lines and text with the drafts.
6. **Record and report.** Set "Posted on GitHub: <url>, <verdict>, <date>" in the report file if there is one. If another session assigned this review, send it one `[DECISION]` line with the link. Tell the maintainer: verdict, number of comments, link.

Never merge, push, label, re-run or resolve threads here.
