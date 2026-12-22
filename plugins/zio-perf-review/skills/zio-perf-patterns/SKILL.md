---
name: zio-perf-patterns
description: >
  Use when reading a zio/zio diff for performance cost: extra run-loop steps, allocation, closures,
  boxing, object size, collection choice, contention, stream chunking, STM retries, or cold-path
  micro-optimization. Catalogue of rules that reviewers of this codebase apply, each with a real
  before/after, its risk, and how to confirm it. Also use before flagging boxing, an Option, or a
  null check, to rule out known false alarms.
allowed-tools: Read, Glob, Grep, Bash
---

# zio-perf-patterns

Rule catalogue. Load only files the diff triggers. Each rule: Rule · Why · Before/after · Support · Confidence · Era · Risk · Confirm · PRs.

## Use

1. Hot or cold first (`cold-paths.md` has procedure). Cold → read `cold-paths.md` only.
2. Match diff against trigger table. Load matching files. Usually 2–4.
3. Per hit: read rule's **Risk** and **Confidence** before writing anything.
4. Before flagging boxing / `Option` / small call / null check → `false-alarms.md`.
5. Hit = **[estimate]**. Becomes fact only after its **Confirm** step (`zio-perf-inspect`, `zio-perf-measure`).
6. Cite rule id + one PR in finding.

## Trigger table

| Diff shows | File | Rules |
|---|---|---|
| `flatMap`/`map`/`for`/`*>`, `suspendSucceed`, several `X.make`, `fork`, `yieldNow`, `FiberRef`/fiber-id/env read | `references/run-loop.md` | R1 R2 R3 R7 T18 T19 |
| New branch/check/flag/hook/metric in `FiberRuntime`; reordered `match`; finalizer operator swap; `=> A`↔`A`; `ZIO.succeed`↔`Exit.succeed` | `references/feature-cost.md` | R4 R5 R8 L2 |
| Effects, `Exit`, tuple, `Option`, wrapper, empty value built per call/element/fiber | `references/allocation.md` | A1 A2 A3 |
| Lambda, local `def`, captured `var`, `for` over range, `foreach`/`map`/`forall` in hot code | `references/closures.md` | A4 C5 |
| Value rebuilt though unchanged; state set up before branch; early return, size or `eq` check | `references/happy-path.md` | A5 A6 R6 |
| Primitive through generic, tuple, `Option`, `Numeric`, `foldLeft`, `Ref`, multi-arg fn; `==`→`eq` | `references/boxing.md` | B1 |
| About to flag boxing, `Option`, small method call, null compare, value class | `references/false-alarms.md` | B2 J4 J5 |
| Field/return type change on hot path; new subclass/override; `match` in hot loop; `new Trait {}`; `length`/field read in loop | `references/jit.md` | J3 J5 J6 O1 |
| `val`/`var`/`lazy val` added/removed in class; ctor param read by method; class with many instances | `references/footprint.md` | M1 L1 |
| Builder, `Map`, `Set`, `StringBuilder`, array; `size` on `Iterable`; prepend+reverse; combinator↔loop | `references/collections.md` | C1–C5 |
| `synchronized`, `Atomic*`, CAS loop, `volatile`, padding, lock, thread pool, scheduler, executor | `references/contention.md` | N1–N5 |
| `ZStream`/`ZChannel`/`ZPipeline`/`ZSink` operator; chunk in/out; `mapZIO`; STM `retry`, `TRef`, journal | `references/streams-stm.md` | S1 S2 T1 |
| Change on error path, start-up, layer build, debug, test code; "optimization" with no stated problem | `references/cold-paths.md` | W1 W2 W3 |

## Confidence words

- **measured**: numbers or bytecode exist in cited PR. Still re-confirm for this diff.
- **asserted**: reviewer said so, nobody measured. Phrase finding as question.
- **judgement call**: reviewers disagree. Nit at most; show both sides.
- **check first**: rule from old runtime or weak support. Verify in today's source before use.

## Must not

- Flag from pattern alone as fact.
- Cite rule without risk line.
- Apply hot-path rule to cold code.
- Suggest change listed in `cold-paths.md` "turned down before" without linking it.

## Keep catalogue true

Rule contradicted by today's source or by measurement → fix reference file in same session. Add PR + date.
