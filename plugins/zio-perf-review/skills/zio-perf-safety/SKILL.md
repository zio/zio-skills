---
name: zio-perf-safety
description: >
  Use when a zio/zio optimization passes its tests and you must decide whether it changed
  behaviour: finalizers, interruption, memory retention, bounded buffers, laziness, fairness,
  ordering, yielding, error channel. Use for any performance PR touching FiberRuntime, ZIO.scala,
  streams, channels, Queue, Promise, Semaphore, STM or the scheduler, and whenever a diff moves,
  merges or removes work to go faster.
allowed-tools: Read, Glob, Grep, Bash, Write
---

# zio-perf-safety

Faster code that does something else = regression. History: merged ZIO optimizations later reverted or repaired failed on behaviour or memory, almost never on speed. Green tests proved nothing there.

## Procedure

1. Read `references/checks.md` quick-scan table. Map diff shapes → question ids S1–S20.
2. Each matched question: do **How to check by reading**. Write answer + how checked.
3. Question matched but cannot answer by reading → propose its test recipe in report.
4. Who runs tests: High / Highest tier file (see `zio-perf-review` risk table) → write + run in scratch, base and head. Lower tiers → write the test in report as suggestion; run only if cheap.
5. Which test: rewrite of existing method → differential test (old vs new, random inputs, compare result + callback order). New code path → recipe of matched question.
6. PR adds tests → mutation check on 2–3 obvious mutations. All survive → should fix "tests pin nothing". Some survive → nit naming each survivor. Cannot run specs → list mutations you would try, mark not run.
7. Fill report table "What could this break": every matched question gets row. Unmatched → omit.

## Questions (detail in checks.md)

| Id | Question |
|---|---|
| S1 | Clean-up runs once, same order, on success / failure / interruption? |
| S2 | Clean-up skipped by shortcut: condition tested both ways? |
| S3 | Anything stays in memory longer? |
| S4 | Buffers, queues still bounded? |
| S5 | Pause point removed, or needless one added? |
| S6 | Lazy effect now runs early? |
| S7 | Work can wait on thread that may be blocked? |
| S8 | Lock-free rewrite keeps fairness, ordering, permit counts? |
| S9 | `==` → `eq` on values that may be boxed? |
| S10 | New run-loop step between check and dependent action? |
| S11 | Error arrives same way: failure vs defect? |
| S12 | Other code looks inside changed internals? |
| S13 | Parent / child fiber link kept? |
| S14 | Build flag can now drop input check? |
| S15 | Item order kept under contention? |
| S16 | Does a read now change the structure it reads? |
| S17 | Does the work still run in the same fiber context? |
| S18 | Is the input read once, and only when the effect runs? |
| S19 | Can a new counter, index or size overflow? |
| S20 | Serialized form of a `Serializable` class changed? |

## Running scratch tests

- Never edit PR branch. Copy spec to scratch dir. Three ways, cheapest first:
  1. Model: copy old and new method bodies into one scratch file as `oldImpl` / `newImpl`, run against published zio. Works when method uses only public API. Say "model" in report.
  2. Shadow: `scala-cli compile -d out --dep dev.zio::zio:<v> <changed files>`, then run test with `out` first on classpath, published jar after. Works when changed files compile alone against the jar. `--dep` zio brings zio's own dependencies (incl. `scala-collection-compat`, checked on 2.1.28) → no extra `--dep`; add one only when compile error names missing package. No `-J` on `compile`.
  3. Real build: `sbt "coreTestsJVM/testOnly <Spec>"` in throwaway worktree. Needed when change spans many internal files.
- Memory rule: sbt only with ≥ 4 GB free, `-J-Xmx3g`, one at a time, exit after.
- Concurrency tests: `@@ TestAspect.nonFlaky(100)` minimum. One pass = no evidence.
- Probe that may hang: ZIO `timeout` cannot stop an uninterruptible effect. Start a plain watchdog thread that prints the stage and calls `java.lang.Runtime.getRuntime.halt`. Kill only your own JVM, by pid.
- Result goes in report with command + count of runs. Scratch test not committed.

## Severity

- Behaviour change proven by failing test → blocking.
- Behaviour change argued by reading, public API → should fix; say "by reading".
- Shape matches, no difference found → info line "checked S<n>: same".
- S6 on public method returning `ZIO` → never rate "contrived". PR #11832 closed for exactly this.

## Private findings

Check reveals harm in **released** version (never finishes, unbounded growth, lost item, wrong result) → PRIVATE section of report only. Not in suggested comment, not in committed files. Tell human.

Released? `git tag --contains <commit>` in zio checkout, or run probe against latest published version. Covers both cases: code under review already merged and released, and old bug in base that the PR keeps. Unknown → treat as released.

## Must not

- Accept "tests pass" as answer to any question.
- Post, comment, or push.
- Leave mutation in tree. `git status` clean after.
- Flag S-question on cold path where laziness, errors, clean-up unchanged.
