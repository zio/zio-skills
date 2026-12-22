# Report template

Copy, fill, delete nothing. Empty section → write "None." Marks: **[fact]** read or ran it, **[estimate]** reasoned
not measured, **[opinion]** judgement.

```markdown
# Performance review: zio/zio#<n> "<title>"

- Head `<sha>`, merge-base `<sha>` with `series/2.x` (or "not given: reviewed from a diff file"). Date. Nothing posted on GitHub.
- Machine: JDK <version>, <cores> cores, load average <x> when measuring. "Not measured" if no run.
- Marks: [fact] [estimate] [opinion].

## What changed, in plain English
1. ... (numbered, short; define each term the first time)

## Verdict
**approve | approve with nits | request changes** [opinion]. One sentence why.

## Hot or cold
| Method | Called from | How often | Hot/cold | Why |
|---|---|---|---|---|

Risk tier: <Highest | High | Medium | Lower>, because <files>.

## Claims checked
| Claim in the PR | Result | How checked |
|---|---|---|

## What could this break
| Question (zio-perf-safety id) | Answer | How checked |
|---|---|---|

## Tests and mutation check
- Scratch tests run (base / head, how many repeats, result). Or "none run" and why.
- Mutations tried on the PR's tests: which were caught, which survived. Or "not run".

## Compatibility gates
| Gate | pass / fail / not checked | How checked |
|---|---|---|
| Binary compatibility | | |
| Scala 2.12 / 2.13 / 3 | | |
| JVM / JS / Native | | |
| Compile time, defaults | | |

## Findings, most severe first
### F1 (<blocking | should fix | nit | info>): <one line>
- Where: `path:line` on the PR head.
- What: ...
- Evidence: ... [fact | estimate]
- Rule: <pattern id such as A4, or safety id such as S6, or compat gate> (confidence: <measured | asserted | judgement call>)
- Suggested fix: ... [opinion]

## Measurements
Flags: `<exact JMH command>`. Build: `CI_RELEASE_MODE=1`, Scala <version>.

| Benchmark, metric, Scala version | Base | Compared (commit or head) | Change | Verdict |
|---|---|---|---|---|

One row per commit measured and per Scala version; paste the `jmh-compare.py --md` table as is.

"Verdict" is one of: better, worse, inconclusive (ranges overlap).

## Could not verify
- ...

## Earlier attempts
- #<n>: what it tried, how it ended. Or "None found" with the search used.

## Suggested review comment (not posted)
> ...
>
> Written by an LLM

## PRIVATE (do not post; do not commit)
Findings that could harm users of a released version, including a bug that was there before this PR. Otherwise "Empty."
```

## Rules for filling it

- A row in "Claims checked" with no check → result is "not verified", never "true".
- A finding from a pattern match alone is [estimate] until `javap`, `-prof gc` or JOL confirms it.
- Numbers from the PR body are "PR reports ...". Numbers of your own carry the command that produced them.
- Two ranges that overlap → "inconclusive". No percentage.
- No length limit on the report. When space is short, cut prose, never a section or a table row.
- "Earlier attempts" not searched (no network, or told not to) → write "not searched" and why.
- Keep the suggested comment under about 150 words: what was checked, the one or two things asked for, nits as a list.
