# Report format

One Markdown file per run. The user reads it top-down and picks findings by ID, so the most severe
come first and every ID is stable within the report.

## Severity

| Severity | Means | Examples |
|---|---|---|
| High | A reader who follows the page gets code that does not compile, or a wrong idea of what the code does. The build may fail. | A signature or overload that does not exist; behaviour described backwards; a diagram that shows the wrong order; a broken link with `onBrokenLinks: 'throw'`; a sidebar id with no page. |
| Medium | The reader is misled or cannot find the page, but nothing breaks. | A stale version pin; a page in no curated sidebar; a sidebar entry that jumps to another sidebar; an index that misses a page; a broken anchor; a dead external link; a page-internal contradiction; a page that no longer matches its embedded example file (routes, `curl` calls, output). |
| Low | Polish. | Missing frontmatter; typos and garbled sentences that are still understandable; rendering problems (an empty block, hidden output, a slow or random block at build time); code that compiles but misleads; a missing member on a reference page. |

Page-versus-example drift counts as a page-internal contradiction when the user picks by group.

## Template

````markdown
# Docs garden: <repo> <section>

Commit: <sha> (<branch>). Date: <YYYY-MM-DD>. Pages: <n>. Sections fact-checked: <n> of <n>.

| Severity | Findings |
|---|---|
| High | <n> |
| Medium | <n> |
| Low | <n> |

## High

### G1. <one-line statement of what is wrong>

- **Where:** `docs/reference/aop/middleware.md:402`
- **Says:** `routes @@ Middleware.forwardHeaders(Set("X-Request-ID", "Authorization"))`
- **Evidence:** `zio-http/shared/src/main/scala/zio/http/Middleware.scala:293,317,356`: the overloads
  take `Headers => Headers`, `(Header.HeaderType, Header.HeaderType*)` or `(String, String*)`; none
  takes a `Set`. The fence is plain ` ```scala `, so mdoc never compiled it.
- **Fix:** `routes @@ Middleware.forwardHeaders("X-Request-ID", "Authorization")`
- **Fixed by:** docs-fixer (statement above, verbatim)

## Medium

### G2. ...

## Low

### G7. ...

## Not confirmed

Candidates you could not confirm or refute, each with what you tried. They are not offered for fixing.

## Seen outside scope

Problems noticed in pages outside the section, unconfirmed, one line each with `path:line`.

## Checks run

One line per step: what ran, on how many pages, and the candidate counts from the scanner. Name any
step you skipped and why (budget, no source checkout, not a reference section).
````

Rules for a finding:

- **ID** `G<n>`, numbered in report order.
- **Where** is a `path:line` in the docs. Two lines when the finding is a contradiction inside a page.
- **Says** quotes the page, verbatim, short.
- **Evidence** is a source `path:line` you opened, a command with its output, or the other line of the
  same page. A finding without evidence does not go in the report.
- **Fix** is the literal replacement text when it is a text change. For a move or a block rewrite, it
  is the final text and where it goes. For a sidebar entry or a link target, one sentence.
- **Fixed by** names the skill or agent from [fix-routing.md](fix-routing.md).

## Fix PR body

```markdown
## Problem

A docs-garden pass over `<section>` at <sha> found <n> problems (<h> High, <m> Medium, <l> Low).

## What this PR fixes

- G1 <statement> (`path:line`)
- ...

## Left for later

- G5 <statement>: <why: not picked, belongs to another repo, needs a new page>

## How it was verified

- mdoc on every touched page: <result>
- site build: <result, or "not needed: no sidebar, link or file name changed">
- garden_scan.mjs on the section: <before> candidates before, <after> after
```
