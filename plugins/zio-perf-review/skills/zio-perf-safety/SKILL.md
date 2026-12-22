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

1. Read `references/checks.md` quick-scan table. Map diff shapes → question ids S1–S15.
2. Each matched question: do **How to check by reading**. Write answer + how checked.
3. Question matched but cannot answer by reading → propose its test recipe in report.
4. High / Highest tier file (see `zio-perf-review` risk table) → write + run test in scratch, base and head. Else suggest only.
5. Optimization rewrites existing method → differential test (old vs new, random inputs, compare result + callback order).
6. PR adds tests → mutation check on 2–3 obvious mutations. Tests survive all → finding "tests pin nothing".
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

## Running scratch tests

- Never edit PR branch. Copy spec to scratch dir; run with scala-cli against published zio + changed file, or `sbt "coreTestsJVM/testOnly <Spec>"` in throwaway worktree.
- Memory rule: sbt only with ≥ 4 GB free, `-J-Xmx3g`, one at a time, exit after.
- Concurrency tests: `@@ TestAspect.nonFlaky(100)` minimum. One pass = no evidence.
- Probe that may hang: set timeout; kill own JVM by pid.
- Result goes in report with command + count of runs. Scratch test not committed.

## Severity

- Behaviour change proven by failing test → blocking.
- Behaviour change argued by reading, public API → should fix; say "by reading".
- Shape matches, no difference found → info line "checked S<n>: same".
- S6 on public method returning `ZIO` → never rate "contrived". PR #11832 closed for exactly this.

## Private findings

Check reveals harm in **released** version (never finishes, unbounded growth, lost item) → PRIVATE section of report only. Not in suggested comment, not in committed files. Tell human.

## Must not

- Accept "tests pass" as answer to any question.
- Post, comment, or push.
- Leave mutation in tree. `git status` clean after.
- Flag S-question on cold path where laziness, errors, clean-up unchanged.
