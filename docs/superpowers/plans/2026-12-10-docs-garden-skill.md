# Plan: add `docs-garden`, one skill that tends an existing docs section

Date: 2026-12-10

## Problem

ZIO docs pages rot after they ship. The library changes under them, versions move on, pages are
added without a sidebar entry, and pictures stop matching the code. Manual audits of zio, zio-http
and zio-blocks (December 2026) found well over two hundred wrong statements, most of them by accident
while reading for something else (diagram opportunities).

The documentation plugin already has a check for almost every one of these problems, but each check
works on one page and is started by hand:

| Problem | Existing piece |
|---|---|
| Facts and signatures that drifted from the source | `docs-reviewer` agent, fact-check mode (one section per call) |
| Public types with no page | `docs-find-documentation-gaps` |
| Methods missing from a type's page | `docs-report-method-coverage` |
| Pages nothing links to | `docs-cross-linker` (its guide has a tree-wide orphan recipe) |
| Diagrams that disagree with the source | `docs-diagram` |
| Missing frontmatter | `docs-backfill-metadata` |
| Redundancy, style, mdoc conventions | `docs-reduce-redundancy`, `docs-check-compliance` |

Three checks exist nowhere as an audit: stale version pins, sidebar and index sync, and broken
internal links (today only the site build finds those, and only once someone runs it). Nothing runs
the checks in order across a section, ranks what they find, or turns the chosen findings into one
fix PR. The flowrite RFC `flowrite/docs/superpowers/specs/2026-07-16-docs-gardener-design.md` plans
an unattended Flue agent for part of this; it is still unbuilt.

## Goal

One plugin skill, `docs-garden`, that an agent runs on one docs section (a folder, or a list of
pages) of a ZIO library checkout. It:

1. runs the checks in a fixed order, cheapest first;
2. writes one ranked report, where every finding cites the docs line and the evidence (a source line
   or a command's output) — no evidence, no finding;
3. asks the user which findings to fix;
4. fixes the chosen ones through the existing skills and agents, one commit per group, verifies the
   build, and opens one fix PR after the user says yes.

## Decisions (made by the maintainer on 2026-12-10)

- A new orchestrating skill, not changes spread over existing skills and not the flowrite RFC.
- A run ends in a report and then a fix PR (the user picks which findings get fixed).
- No cron and no GitHub workflow.

Further decisions taken here, with the reason:

- **Plugin only, no flowrite twin.** The skill drives Claude Code's `Skill` and `Task` tools and asks
  the user questions; flowrite has no counterpart to generate it from (the RFC is that counterpart,
  unbuilt). `flowrite/AGENTS.md` lists plugin-only skills as standing exceptions; add `docs-garden`
  there so a later sync does not delete it.
- **One deterministic scanner script** (`scripts/garden_scan.mjs`, Node, no dependencies) for the
  checks that need no judgement: sidebar and index sync, broken internal links, missing frontmatter,
  and version-pin candidates. Node because `sidebars.js` is JavaScript and can be loaded as it is.
  The agent then judges each candidate (is `3.0.0-RC1` really stale? compare with the latest release).
- **Fact-checking is budgeted.** It is the most valuable check and the most expensive one. The skill
  fact-checks every page of a small section and asks before going past a stated budget.
- **No version bump.** `docs/VERSIONING.md`: only release PRs change version numbers.
- **README** gets one line in the documentation skill list.
- **The RFC** gets a short status update: `fact_checker` was merged into `reviewer` (409547a), and
  `docs-garden` now covers the interactive sweep.

## Steps

1. Baseline (the "failing test"): give a fresh agent, without `docs-garden`, the task "garden
   `docs/reference/aop` of zio-http, report only" on a shallow clone of zio/zio-http in a scratch
   folder. Record what it checks, what it misses, and the shape of its report. Known errors on that
   section at zio-http `f7a1173` serve as ground truth: `middleware.md:402` calls
   `forwardHeaders(Set(...))`, an overload that does not exist; `:228` names `updatePath` while the
   code uses `updateURL`; `:298` says "the `Routes` or `Routes`".
2. Write `scripts/garden_scan.mjs` and test it on the clone and on a small fixture with seeded faults
   (a page missing from the sidebar, a sidebar id with no file, a broken relative link, a page with no
   description, a literal `-RC` version).
3. Write `SKILL.md` (scope, check order, finding format, severity, budget, fix routing, PR step) and
   `references/` for the long parts (finding format and report template, fix routing table).
4. Wire it in: README skill list, `flowrite/AGENTS.md` exception list, RFC status note.
5. Dry run with the skill: a fresh agent runs `docs-garden` on the same section of the clone, report
   phase, and then the fix phase on a throwaway copy (nothing is pushed anywhere). Compare with the
   baseline; fix the skill where the run went wrong.
6. Self-review the diff, merge `origin/main`, push to the fork, open the PR, watch CI.
