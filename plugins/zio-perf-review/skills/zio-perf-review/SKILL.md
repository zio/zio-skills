---
name: zio-perf-review
description: >
  Use when asked to review a zio/zio pull request, branch or diff for performance: memory footprint,
  allocation, CPU cost, run-loop cost, contention, benchmark evidence, or whether an optimization is
  safe to merge. Also when a PR claims "faster", "allocates less", "optimize", "avoid allocation",
  or touches FiberRuntime, ZIO.scala, Chunk, ZStream, ZChannel, Queue, Promise, STM or the scheduler.
  Entry point: runs the whole review and calls the other zio-perf-* skills. Not for reviewing docs,
  and not a correctness review of a new feature.
argument-hint: "<PR number, branch, or base..head>"
allowed-tools: Read, Glob, Grep, Bash, Skill, Task, Write
---

# zio-perf-review

Perf review of one zio/zio change. Tests green + logic right ≠ done. Check cost, proof, and what the speed-up broke.

## Core rules

1. Every statement carries a mark: **[fact]** read or ran it · **[estimate]** reasoned, not measured · **[opinion]** judgement.
2. Number not measured in this review → not in report. Author's number → "PR reports X".
3. Source reading = estimate. JIT removes objects source shows (#11797: "optimization" cost +16 B/op; only `-prof gc` showed it).
4. Tests pass ≠ behaviour kept. Merged ZIO optimizations later undone: nearly all for behaviour, not speed.
5. Never post to GitHub. Output = report file + suggested comment. Human decides.
6. Review only. No fixes unless asked.

## Procedure

Order matters. Stop early where a step says stop.

1. **Pin.** PR number, head SHA, merge-base with `series/2.x`. Read body + every commit message.
   `gh pr view <n> -R zio/zio --json title,body,headRefOid,baseRefName,commits,files`
2. **Nothing to review?** Docs, comments, tests only, build metadata → one line, stop. No benchmark demand.
3. **First pass (cheap, 5 min).** Any "no" → short report, stop.
   - Diff contains the change body describes? (#10633: it did not)
   - Edited code reached? Method overridden in the only subclass → no effect (#10303, #10304).
   - Author shows tests/benchmarks ran? (#10573)
   - Tried before? Search closed PRs on same file / linked issue; read why ended. `references/history.md`.
4. **Hot or cold**, per changed method. Grep callers. Per effect / per element / per fiber = hot. Per stream start / layer build / error path / debug = cold. Write the reason. Cold → `zio-perf-patterns` `cold-paths.md`; do not optimize it.
5. **Risk tier** from files touched (table below). Sets minimum evidence.
6. **Claims table.** Each claim in body ("allocates less", "one step fewer", "2x") → row. Fill result later.
7. **Read diff for cost** → Skill `zio-perf-patterns`. Count run-loop steps + objects, base vs head. Answer:
   - Which case gets slower? Empty, size 1, large, contended, uncontended.
   - Does common path now pay for rare path? (#10092, #11197)
8. **What could it break** → Skill `zio-perf-safety`. Always for code changes.
9. **Allowed?** → Skill `zio-perf-compat`. Binary compat, Scala 2.12/2.13/3, JS/Native, compile time, changed defaults.
10. **Proof.** Judge author's evidence → Skill `zio-perf-measure` (job A). Measure yourself (job B) only when: path hot · claim unproven · reading and claim disagree · tier High+.
11. **Below source** → Skill `zio-perf-inspect` when a finding rests on "this boxes", "this allocates", "JIT inlines this", "object grows".
12. **Report** → `references/report-template.md`. Most severe first.

## Risk tier

| Tier | Files | Why | Minimum asked |
|---|---|---|---|
| Highest | `ZScheduler.scala`, executors | 83 attempts, 10 merged | numbers at several thread counts; argument work cannot stall |
| High | `FiberRuntime.scala`, `ZIO.scala` | every program pays | numbers; neighbours not slower; interruption tests |
| High | `ZStream.scala`, `ZChannel.scala`, `ZPipeline.scala`, `ChannelExecutor.scala` | retention fixes + reverts cluster here | retention + interruption tests |
| Medium | `Queue`, `Hub`, `Promise`, `Semaphore`, STM | fairness, ordering | contended + uncontended numbers |
| Lower | `Chunk.scala`, pure code | easy to measure | empty + small cases; binary compat |

Technique with low merge share in history (scheduler 10/83, lock↔atomics 11/59, contention 15/71, fusion 8/21) → raise one tier.

## Severity

- **Blocking**: measured regression on hot path · compatibility break · behaviour change tests do not catch.
- **Should fix**: hot-path claim without numbers · numbers not for this change alone · likely hot-path cost, unmeasured.
- **Nit**: cold-path cost · missing "why" comment · benchmark hygiene.
- **Info**: fine, worth knowing.

Calibration: "no numbers" = request, never sole reason to reject. Most merged ZIO perf PRs carried none. Word it as ask.

## Judgement calls

Reviewers of this codebase disagree on these. Report as "judgement call", give both sides + PRs. Never above nit alone.

- One allocation on path already using queue / promise / layer build (#6234 vs #4811, #2487).
- Rely on JIT to inline small method vs inline by hand (#9388).
- `lazy val` where Scala 2 and 3 differ (#10079).

## Era filter

Rule from 2018–2021 (old runtime) → check against today's source before use. Known reversals: `eq` for null checks (#10248) · `@inline` (no effect on Scala 3, #9393) · special fast branch in run loop (removed, #11197).

## No measured gain → no change

Numbers show no difference → say so, suggest dropping, unless code got simpler (#389, #8907, #11731).

## Must not

- Quote unmeasured number. Call source argument a fact.
- Demand benchmark for docs / tests / cold path.
- Suggest micro-optimization on cold path, or one costing correctness / clarity.
- Report speed from busy machine. Trust one fork.
- Flag cost known absent (`zio-perf-patterns` `false-alarms.md`).
- State rule without its risk. Suggest optimization history already rejected without linking it.
- Put finding that could harm users of a released version (never finishes, memory grows, lost item) in public text → private section only.
- Start sbt without checking free memory; leave sbt running.

## Report rules

- File: wherever user says; default `./perf-review-<n>.md`.
- Sections always present, even empty: "Could not verify", "What could this break".
- Suggested comment: short, polite, ends with a line saying an LLM wrote it. Not posted.
