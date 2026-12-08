---
name: docs-diagram
description: How to find where a ZIO docs page needs a diagram, propose options, design it with the user, and build it as a light + dark SVG pair (an aligned ASCII diagram only when asked for), with every statement checked against the source. Use when a page needs a picture (a module reference's "How They Work Together" section, a fiber timeline, a state machine, a "which one do I need?" fan-out), when an existing diagram may be wrong, or when asked to audit docs for diagram opportunities.
allowed-tools: Read, Write, Bash(python3:*)
---

# Diagrams for ZIO docs

A diagram earns its place when the prose makes the reader simulate something in their head: fibers
waiting and waking, a value passing through stages, states changing over time. This skill covers
finding those places, choosing the kind of picture, keeping it small and true, and building it.

**Who is present decides which steps run.** Steps marked *(with a user)* need a person to choose:
skip them in an unattended run (an automated writer with no one to ask). An unattended run draws only
what its task asks for, applies the shape and truth rules, and lists in its result every statement it
could not confirm.

**SVG by default.** Build a light + dark SVG pair. Draw ASCII only when the user or the task asks for
ASCII by name, even on a page whose other diagrams are ASCII.

## 1. Find the places that need a picture

Read the whole page, then mark each comprehension bottleneck:

- prose that makes the reader play fibers: who waits, who wakes whom, in what order;
- behaviour over time, or a structure whose state changes between calls;
- a choice between several types with no guide to picking one;
- an existing diagram (ASCII, image or JSX widget) that is wrong. Check old pictures against the
  source like any other claim: merged docs had ASCII that put an htmx step in the wrong order, and a
  React widget that showed `isBroken = true` during `reset`, which the source never does. Propose an
  SVG pair to replace it.

Then, for each candidate: check it against the live page (an audit can be out of date), check its
claims against the source before you propose it (audits were wrong about which examples a page had,
and about which codec a type uses), and rank by reader value against effort. Propose the top few,
not all.

**No diagram is often the right answer.** Use a table (see `docs-markdown-table`) for options, flags
or a list of operations; a numbered list for three plain steps; better prose when the prose is
merely unclear. If two rounds of options all fail, say so and drop it: one maintainer rejected four
layouts of a routing diagram, and the answer was no diagram.

## 2. Pick the kind

| The reader asks | Kind | Merged example |
|---|---|---|
| Who waits, who wakes, in what order? | fiber timeline: one lane per fiber, time going right, state chips above | `reentrantlock-handoff`, `countdownlatch-open` |
| What states can it be in, and what moves it? | state machine, 2-5 states | `mvar-states`, `cyclicbarrier-break-reset` |
| Which one do I need? | decision fan-out: one question, 3-5 answers | `sync-overview`, `concurrency-primitives` |
| What happens to a request or value, stage by stage? | pipeline or chain | request handling, built-in codecs |
| What wraps what, and which runs first? | nested layers or a layer stack | middleware onion, "how zio-blocks thinks" |
| Why this call and not that one? | before/after: two panels, same scenario | `concurrentmap-compute`, pass vs short-circuit |
| Who sends what to whom? | sequence, 2-3 participants | TLS handshake, flash messages |
| How long does each thing live? | lifetime bars | `fiber-lifetimes`, sink run lifetime |
| What contains what? | tree | domain model overview |

A timeline beats a state machine when waiting time matters; a state machine beats a timeline when the
reader needs every transition. A box-and-arrow sketch that fits none of these is usually two diagrams
or none.

## 3. Shape

These come from the maintainer's answers on rejected drafts ("too busy, simplify"; an edge case drawn
as a branch: "footnote"; a title in the image: "drop it, use a caption"). When in doubt, smaller won:
twice the maintainer chose 4 boxes over a recommended 6.

- **One scenario** per diagram, told start to finish. A before/after pair shows one scenario twice.
- **4-6 boxes**, never more than about 8. Lanes, chips and arrows count toward the clutter too.
- **Edge cases are footnotes**, not branches: at most **3 one-line footnotes** inside the image.
- **No title inside the image.** The page gives a **one-sentence caption** under it; longer only if
  the user asks for it.
- **Plain labels** in the page's own words; real type and method names in code font (`` `take` ``).
  Show how the thing was made when the scenario depends on it, as a small code line at the top
  (`ReentrantLock.make(fairness = true)`).
- **Never colour alone.** Pair each colour with a second cue: waiting is amber *and* dashed *and*
  labelled "waits"; broken is red *and* a dashed border *and* the word "broken".
- **A colour means its role, everywhere.** Diagrams on related pages share one vocabulary: amber is
  "waiting", red is "broken", and so on. Never borrow a role colour to tell two panels apart (amber
  on fibers that are running is a lie the checks cannot catch); let the panel headers do that.

## 4. Check every statement

Each label, arrow and footnote is a claim. Back each one with a source line (`File.scala:120-131`)
or a small probe program, for example a scala-cli script that runs the scenario and prints what
happened (`scala-cli run Probe.scala --server=false -J -Xmx512m`, one at a time). Keep the probe and
its output out of the docs repo; quote the output in the PR.

- Draw only what you confirmed. Mark anything taken from Scaladoc alone, or that one run cannot prove
  (random choice, ordering), and word it carefully or leave it out.
- A sentence that names several methods is a claim about each one: check each. "A second `succeed`,
  `fail` or `complete` changes nothing" is false, because a second `complete` still runs its effect.
- No invented precision: no timings, sizes or counts the source does not give.
- Where the docs and the source disagree, change the page text in the same PR only where it
  contradicts the diagram. List every other disagreement (page, line, what it says, what the source
  does, evidence) and give the list to the repo owner; the fixes belong in a separate PR.
- A finding that might be a security problem never goes into a PR, commit, diagram or public
  comment: report it to the repo owner privately. In docs, state surprising behaviour as a plain fact;
  never write "bug", "known issue" or "workaround".

## 5. Propose and iterate *(with a user)*

1. **Round 1: two distinct, simple options**, recommendation first, each with the question it
   answers, the kind, where on the page it goes, and the caption. Offer more only if asked.
2. **Show them on a private design canvas**, one canvas per diagram. Draw both options as SVG pairs
   first (section 6), then, with the claude-artifacts tools: call `guide` with intent `design` and
   follow its answer to create the canvas; upload the SVGs as assets and give each option its own
   artboard: light and dark side by side, with the question, kind, placement and caption written
   above. The pictures follow the docs site's style, so no design system is needed. Each new round
   updates the **same** canvas (same URL), marking the option picked, so the history stays in one
   place.
3. **The user picks**, or picks none: "no diagram" ends the work. Only after a pick, finish the SVG
   pair and edit the page.

## 6. Build

**SVG pair** (zio.dev, ziohttp.com, zioblocks.com): generate both files from one script, never by
hand, so the two themes cannot drift apart. Start from `references/svg_pair.py`: copy it to a scratch
folder, replace the example in its `DIAGRAMS` table with your diagrams (both options in round 1),
keep the helpers (cards, arrows, timeline lanes, footnotes) and the checks, and run it with the site
profile: `python3 svg_pair.py <out-dir> <zio|zio-http|zio-blocks>`. Each `<name>` says what the
picture shows (`mvar-states`) and gives `<name>-light.svg` and `<name>-dark.svg`. Embed them the way
the target site does: `references/site-formats.md` has the paths, the snippet and the CSS for each
site. Write the alt text as full sentences that tell the whole picture, footnotes included; it is the
`<desc>` in the `DIAGRAMS` table, so copy it from there.

Mermaid only where the site enables it (zio.dev does; ziohttp.com and zioblocks.com do not), only if
the user asks for it, and never for a fiber timeline. A Mermaid sketch is fine as a draft in a
proposal.

**ASCII** (only when the user or the task asks for ASCII): generate it, never hand-draw. Hand-drawn
ASCII art is misaligned by a column or two almost every time, and a reviewer does not spot it by
reading.

1. Write a small Python script that builds the diagram from data, with a fixed inner width `W` and
   helpers that pad every line to it.
2. End it with an assertion that every box line is exactly `W + 2` characters, printing
   `WIDTH CHECK: all aligned` or the offending `(index, length)` pairs.
3. Run it; if the check fails, fix the **script**, never the rendered text.
4. Paste only the checked output into the page, in a fence with **no language tag**, and report the
   `WIDTH CHECK` line in your result.

`W = 64` is a good default; keep the total under 76 columns. Use box drawing `┌ ┐ └ ┘ ─ │ ├ ┤ ┬ ┴ ┼`
and arrows `▼ ▲ ◀ ▶`, single-width characters only (✅ `1.` ❌ `①`, emoji, CJK), one style throughout.

```python
W = 64  # inner width; every box line is W + 2 with the borders


def box(label, note=""):
    body = f" {label}".ljust(W) if not note else f" {label}".ljust(W - len(note) - 1) + note + " "
    return [f"┌{'─' * W}┐", f"│{body}│", f"└{'─' * W}┘"]


lines = box("Ledger", "counts only grow") + ["    │ record(name, by)", "    ▼"] + box("Window")
bad = [(i, len(l)) for i, l in enumerate(lines) if l.startswith(("┌", "│", "└")) and len(l) != W + 2]
print("WIDTH CHECK: all aligned" if not bad else f"WIDTH CHECK FAILED: {bad}")
print("\n".join(lines))
```

In both formats: label edges with what flows along them; annotate consequences, not mechanism (✅
`wait right here` ❌ `(park thread)`); put the fact readers most often get wrong on the main path.

## 7. Check the artwork

`svg_pair.py` checks each file as it writes it: XML parses, width at most 760 and equal to the
`viewBox`, `<title>` and `<desc>` present, no text estimated to run off the canvas. Then render both
themes on the site's page colours and **look** at the result: `references/render_pair.sh <dir>
<name>` writes one PNG with light on white and dark on zio.dev's dark page colour (for zioblocks.com
add `'#141a2e'` as a third argument). Fix overlaps, cramped
labels and arrows that cross text in the script, then generate and look again. Say in the PR exactly
what you checked and how.

## 8. Ship *(with a user)*

- **One PR per page**, carrying that page's diagrams: first commit the SVGs, then the page edit.
- A new branch for each PR needs the user's consent; never stack one diagram branch on another.
- Before pushing: mdoc on the changed page and the repo's format or lint check
  (`references/site-formats.md`). After pushing: wait for every CI check; never merge.
- PR body in plain English: Problem, Fix, Verification (sources and probe output that back each
  statement, what was rendered and looked at, what was not run). No session names, internal IDs or
  audit codes, in the body or in the branch name.

## Checklist

- [ ] The picture answers one reader question that the prose answers badly; a table or prose would not do
- [ ] An SVG pair, unless ASCII was asked for
- [ ] One scenario; 4-6 boxes (8 at most); at most 3 one-line footnotes; no title in the image
- [ ] Every label, arrow and footnote traced to a source line or a probe; unconfirmed ones marked or cut
- [ ] Colour is never the only cue; light and dark both rendered and looked at
- [ ] Width ≤ 760, `<title>` and `<desc>` present, alt text tells the whole picture
- [ ] Embedded the target site's way; one-sentence caption under it
- [ ] Page text changed only where it contradicts the diagram; other disagreements listed for the owner
- [ ] Nothing security-like in public text; no "bug", "known issue" or "workaround"
- [ ] *(with a user)* two options shown on a canvas, the user picked, one PR per page, CI waited for
