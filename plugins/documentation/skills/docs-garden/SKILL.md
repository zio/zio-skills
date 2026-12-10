---
name: docs-garden
description: >
  Use when asked to garden, tend, audit, health-check or "do upkeep on" an existing section of a ZIO
  library's documentation, or to find what has rotted in published docs: statements that drifted from
  the source, stale version pins, broken links or anchors, pages missing from the sidebar or index,
  diagrams that disagree with the code, missing frontmatter. Works on one docs folder or a list of
  pages; not for writing a new page.
argument-hint: "<docs folder or page paths, e.g. docs/reference/stm>"
allowed-tools: Read, Glob, Grep, Edit, Bash, Skill, Task, AskUserQuestion
---

# Gardening a documentation section

A run has two halves. The **report half** is read-only: run every check on the section, confirm each
candidate, and write one ranked report in which every finding carries its evidence. The **fix half**
starts only after the user picks findings from that report: fix them through the existing skills and
agents, verify, and open one fix PR once the user says yes.

Most of the checks already exist as per-page skills. This skill decides the order, the budget, what
counts as a finding, and who fixes what.

## Scope and budget

The request names the section: a folder under `docs/`, or a list of pages. **If it names none, ask**
and suggest one folder of 3 to 10 pages. Do not survey the whole tree and pick for the user: every
page fact-checked costs reading its source, and a whole tree does not fit one run.

The scanner may read the whole tree (links and sidebars need it). The judgement steps stay inside the
section. Problems you notice outside it go in the report's "Seen outside scope" list, unconfirmed.

Fact-check budget: **10 pages or 40 sections per run.** Above that, say how many there are and ask
which pages go first.

Before step 1, record the commit (`git rev-parse --short HEAD`) and check `git status --short` is
clean. The report names that commit, and the fix half must start from it.

**Answers given up front count.** If the request already says which findings to fix, which branch to
use, or whether to push, use those answers and do not ask again. If the user is not there to pick
findings, stop after the report: the fix half never starts without a pick.

## The report half

Run the steps in this order. The cheap, deterministic ones come first, and their output tells the
expensive ones where to look.

1. **Scan.** From the repo root:
   ```bash
   node ${CLAUDE_PLUGIN_ROOT}/skills/docs-garden/scripts/garden_scan.mjs <section>
   ```
   It prints candidates (sidebar and index sync, broken links and anchors, missing images, missing
   frontmatter, version pins), the external links, and an inventory of diagrams and plain ` ```scala `
   fences. `--format json` for the same data as JSON; `--help` for the options. It never writes.
2. **Confirm every candidate.** A candidate is not a finding. The
   [checks table](references/checks.md) says how to confirm each kind, including how to tell a stale
   pin from a deliberate one and which sidebar gaps are on purpose.
3. **Check external links**, at most 50 per run, with the command in [checks.md](references/checks.md).
   Only 404 and 410 are findings; a timeout or a 403 is a note.
4. **Fact-check the pages against the source.** For each page, split it at its `##` headings (the
   text before the first `##` is a section too; a `###` stays with its `##`). Send the sections to the
   `docs-reviewer` agent in its fact-check mode, adjacent short sections batched into one call of up to
   about 150 page lines, up to 6 calls in parallel:
   ```
   Task(subagent_type: "docs-reviewer", prompt: "Fact-check. Page: <path>. Sections: \"<heading>\", ....
     Subject: <type or module>. Library sources: <source root(s)>.")
   ```
   Sections first that hold a plain ` ```scala ` fence or a diagram from the scanner's inventory:
   nothing compiles those, so that is where wrong signatures and wrong pictures survive. For a diagram,
   add to the prompt: "Check the diagram too: every arrow, order and label it shows is a claim." For
   an SVG, give the reviewer the SVG path; its labels are in `<text>` elements, or in `foreignObject`
   and the `content` attribute in draw.io exports.

   Treat what comes back as a draft, and check three things before a drift goes in the report:
   - **The line.** Find the quoted text in the page yourself; reviewers sometimes cite a nearby line.
   - **Sample output.** A corrected output block comes from running the code or reading the example
     that prints it, never from the reviewer's guess. If neither is possible, the fix says "remove
     the output" or the finding goes under "Not confirmed".
   - **Severity.** The report's severity comes from the
     [severity table](references/report-format.md), not from the reviewer.

   A reviewer note that something "is not a drift" because the page contradicts only itself is a
   step 5 candidate, not a dismissal.
5. **Read each page once yourself**, for what the reviewer does not look at. It checks claims about
   the code, one section at a time; it does not compare the page with itself or with its example
   files. Look for:
   - **contradictions inside the page**: prose names one method, the code next to it calls another; a
     count that does not match its list; a sample output the code cannot print;
   - **drift from the embedded example files** (`SourceFile.print`, `mdoc:embed`, `//> using` files):
     curl commands, routes, output and versions the page shows next to an example file that no
     longer has them;
   - **rendering problems**: an empty `mdoc:reset` block that renders as an empty box, `mdoc:silent`
     hiding the output the text promises, a block that sleeps or prints random output at build time,
     an admonition that never closes;
   - **typos and garbled sentences**, as one Low finding per page;
   - **code that compiles but misleads**, such as a type alias where the real type is meant.

   The [checks table](references/checks.md) lists the patterns real audits found.
6. **Coverage, only when the user asks for it.** Coverage findings are Low and need writing, so a
   garden run rarely fixes them. Missing types in a whole module: `docs-find-documentation-gaps` on that
   module's root. Missing members of one type's reference page: `docs-report-method-coverage` (if
   scala-cli fails on its Bloop server, add `--server=false`). Leave out members that are private,
   `private[...]`, deprecated or plainly internal helpers.
7. **Write the report** in the [report format](references/report-format.md), most severe first, and
   give the user its path. It goes under `target/docs-garden/` when
   `git check-ignore -q target/docs-garden/report.md` succeeds, otherwise in the system temp folder.
   Ask git about the file path: `git check-ignore target` answers "not ignored" for a `target/` rule
   while the folder does not exist yet. The report is never committed.

**No evidence, no finding.** Every finding cites the docs line and its evidence: a source
`path:line` you opened, a command and its output, or another line of the same page. When you are not
sure, leave it out or put it under "Not confirmed". A false finding costs more than a missed one: the
user fixes it, and the page gets worse.

## The fix half

8. **Ask which findings to fix.** Offer the groups from the report (all High, all Medium, one row per
   group) with AskUserQuestion, recommendation first: every confirmed High and Medium. The user may also
   answer with finding IDs.
9. **Choose the branch.** Never fix on the default branch. If the current branch is not the default
   one, ask whether to use it; otherwise ask before creating `docs-garden/<section>` from the commit
   the report names.
10. **Fix each group through the skill or agent the [routing table](references/fix-routing.md) names**,
    one commit per group, the finding IDs in the commit message. For a fact finding, give `docs-fixer`
    the reviewer's corrected statement exactly as the reviewer wrote it. When a fix moves or rewrites a
    block rather than replacing a span, give `docs-fixer` the exact final text and where it goes.
11. **Verify.** Compile with mdoc, one page at a time, every touched page whose `mdoc` blocks
    changed (the command and its caveats are in the [routing table](references/fix-routing.md)). If a
    sidebar, a link or a file name changed, build the site too. Re-run the scanner on the section: each
    fixed candidate is gone and no new one appears. A fixed `version-pin` of another library stays a
    candidate (the scanner flags every literal version); check that it now shows the version you set.
12. **Show the result and ask before pushing.** Show the commits and the scanner counts before and
    after, then ask: "Push branch `<branch>` to `<remote>` and open a PR against `<base>`?" On yes, push
    and open the PR with the body from the [report format](references/report-format.md). Never merge.

## What this skill does not do

- **It does not edit during the report half.** Not even an obvious typo: put it in the report.
- **It does not create pages or files to make a finding go away.** A link to a missing page is fixed
  by changing or dropping the link, never by creating the target.
- **It does not fix what the user did not pick**, and it does not rewrite a page. A section that needs
  rewriting is one finding, routed to `docs-enrich-section` or a new page, and that is a later run.
- **It does not judge prose style.** `docs-check-compliance` does that; offer it as a follow-up.
- **It adds no cron job and no workflow.** A scheduled run is a separate decision for the maintainers.

## Common mistakes

| Mistake | Instead |
|---|---|
| Reporting every scanner candidate as a finding | Confirm each one with [checks.md](references/checks.md); `frontmatter-missing` on 40 pages is one Low finding, not 40 |
| Fact-checking only the runnable `mdoc` blocks | Those compiled already. The plain ` ```scala ` fences and the diagrams are where drift survives |
| Trusting the name of a method instead of opening it | The reviewer opens the source; so do you for a page-internal finding that names the code |
| One giant reviewer call per page | One section per call; a page and its source do not fit one context |
| "Fixing" a stale pin to the newest version without reading why it is pinned | Read the lines around it; a pin may be there on purpose (a migration page, a minimum version) |
| Pushing straight after the last fix | Verify, show the scanner counts, then ask |
