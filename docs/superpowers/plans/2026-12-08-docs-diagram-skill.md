# Plan: grow `docs-ascii-diagram` into `docs-diagram`

Date: 2026-12-08

## Problem

ZIO docs pages explain concurrent behaviour, data flow and architecture mostly in prose. Readers have
to play fibers in their heads. Recent work on zio/zio, zio-http and zio-blocks added about 40 diagrams
(light and dark SVG pairs) and learned a lot on the way: what shape the maintainer approves, how to
check every statement in a picture against the source, how each docs site embeds an SVG, and what went
wrong. None of that is written down as a skill. The only diagram skill, `docs-ascii-diagram`, covers
ASCII box art and nothing else. An older SVG workflow (`design-diagram`, PR #21) was dropped when
`writer-assistant` became flowrite.

## Goal

One skill that tells an agent how to (1) find where a page needs a diagram, (2) propose options,
(3) design the picture with the user, optionally on a private Claude design canvas, and (4) build it
as a light and dark SVG pair (or ASCII, where that is the right output) that lands in a docs PR, with
every statement checked against the source.

## Decisions (made by the maintainer on 2026-12-08)

- Extend the existing skill; do not add a sibling. Rename it: plugin `docs-ascii-diagram` becomes
  `docs-diagram`, flowrite `ascii-diagram` becomes `diagram`.
- Both copies keep a byte-identical body below the frontmatter. Steps that need a person (choosing
  between options, the canvas, the PR) are marked as such; an unattended flowrite run uses only the
  shape, truth and drawing rules.
- Long reference material lives in `references/` in both copies. Flue packages the whole skill
  directory and serves those files through `read_skill_resource`, so a mounted skill can read them.

## Steps

1. Rename the two skill folders and update every reference: `plugins/documentation/agents/docs-drafter.md`
   (`skills:` line), `flowrite/scripts/generate-plugin-skill.mjs` (the `docs-drafter` manifest entry),
   `flowrite/src/agent.ts` and `flowrite/src/subagents/drafter.ts` (imports), `flowrite/AGENTS.md`
   (the list of hand-mirrored skills), and the README skill list.
2. Write the new `SKILL.md` body: when a diagram helps and when a table or better prose is the answer;
   how to find and rank candidates; which kind of diagram fits which question; the approved shape;
   the truth rules; the propose-and-iterate loop (user present only); the output format per docs site;
   how to check the artwork; how to ship (user present only); a checklist. Keep the ASCII method as one
   output.
3. Add `references/`: SVG style (palette by role, fonts, sizes, skeleton), the per-site embedding
   formats, and a small runnable generator that writes one example light and dark pair and checks it.
4. Dry run the procedure once on a small example and fix the skill where it falls short.
5. Check: flowrite `tsc --noEmit` and tests, the two copies identical below the frontmatter, the
   frontmatter valid (name matches folder), the generator runs. Then open one PR. No version bump:
   `docs/VERSIONING.md` says only release PRs change version numbers.
