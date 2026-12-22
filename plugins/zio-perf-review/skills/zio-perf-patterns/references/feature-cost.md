# Feature cost and laziness: what everyone pays for

Purpose: catch changes that make all users pay for a rare case or a disabled feature, or that trade laziness for speed.

Load this file when the diff adds a branch or check in `FiberRuntime`, reorders its `match`, adds a flag, hook, metric, trace or supervisor call, swaps one finalizer operator for another, or changes `=> A` / `A`, `ZIO.succeed` / `Exit.succeed`, or `suspendSucceed`.

A pattern match is an estimate. Finding one of these shapes in a diff is a reason to check, not a finding.

Terms. The *run loop* is `runLoop` in `FiberRuntime`, which executes every effect node. A *by-name* parameter (`a: => A`) is evaluated each time it is used, not at the call. *Lazy* means nothing happens until the effect runs. *Strict* (eager) means it happens when the effect is built. *JIT* is the JVM's runtime compiler.

## Quick scan

- New `if`, `case` or special subtype inside `runLoop` (R4)
- Changed order of the `match` cases in `runLoop` (R4)
- `ensuring`, `onExit`, `onInterrupt`, `exitWith`, `acquireRelease` swapped in internals (R5)
- New counter, timestamp, trace or supervisor call with no flag around it (R8)
- `ZIO.succeed(v)` replaced by `Exit.succeed(v)` (L2)
- `=> A` changed to `A`, or `suspendSucceed` removed or added (L2)
- A by-name parameter referenced twice (L2)

## Rules

### R4  Protect the run loop
**Rule.** Do not add a check that every effect pays for in order to speed up one shape. Order cases by how common they are. Prefer removing a special branch when an existing case already covers it.
**Why.** An extra branch or type test runs for effects that gain nothing from it, and more specialization makes the loop harder for the JIT to optimize.
**Before / after.** From [#11197](https://github.com/zio/zio/pull/11197) (`core/shared/src/main/scala/zio/internal/FiberRuntime.scala`). The `ZIO.unit` special case was dropped because the `Sync` case covers it, accepting a slightly slower `suspendSucceed`.
```scala
// before
if (first eq ZIO.unit) cur = flatmap.successK(())
// after
first match {
  case sync: Sync[Any] =>
```
**Support.** 16 comments / 11 PRs (strong).
**Confidence.** measured for one case (an A/B run in [#11197](https://github.com/zio/zio/pull/11197)); otherwise asserted.
**Era.** current.
**Risk.** The measured shape improves while other shapes slow down. A shortcut can skip error attribution or trace updates that the general case did. A rarely hit shortcut was dropped for this reason in [#9393](https://github.com/zio/zio/pull/9393), and a faster rare path with a slower common path was turned down in [#10092](https://github.com/zio/zio/pull/10092) (closed).
**Confirm.** JMH on the targeted shape and on unrelated ones. Count how often the new branch is taken. Stack trace tests.
**PRs.** [#11197](https://github.com/zio/zio/pull/11197), [#10405](https://github.com/zio/zio/pull/10405), [#9393](https://github.com/zio/zio/pull/9393).

### R5  Cheapest primitive in internals (check first)
**Rule.** In internal code, use the lightest operator that gives the guarantees needed. Do not rank two operators from memory: open both definitions in today's source.
**Why.** Composite operators add nodes, closures and runtime-flag changes.
**Check first.** Much of this advice dates from older runtimes. In today's `ZIO.scala`:
- `ensuring` is `onExit(_ => finalizer)`, so "one is cheaper than the other" has little left to measure.
- `onInterrupt` is `onExit` with a pattern match. An older claim that it costs far more than `ensuring` ([#4949](https://github.com/zio/zio/pull/4949)) does not follow from today's code.
- `onExit` is `uninterruptibleMask` plus `foldCauseZIO`. `exitWith` is `foldCauseZIO` alone, with no interruption protection.

**Before / after.** As merged in [#9105](https://github.com/zio/zio/pull/9105) (`core/shared/src/main/scala/zio/FiberRef.scala`, `locally`); since changed to `uninterruptibleMask` with `exitWith`.
```scala
// before
zio.ensuring(ZIO.succeed { /* restore the old value */ })
// after
zio.onExit { _ => /* restore */ Exit.unit }
```
**Support.** 21 comments / 20 PRs (strong in count, mixed in content).
**Confidence.** asserted. The later measurement in [#9105](https://github.com/zio/zio/pull/9105) favoured `onExit` over `ensuring`, against earlier advice. A reported gain of about 40% there covers the whole change.
**Era.** check first (old runtime): the two definitions, and whether the named operator still exists.
**Risk.** `exitWith` or `foldCauseZIO` in place of a finalizer operator can skip clean-up on interruption.
**Confirm.** Interruption tests. JMH comparing both operators on today's code.
**PRs.** [#9105](https://github.com/zio/zio/pull/9105), [#4949](https://github.com/zio/zio/pull/4949).

### R8  A feature that is off costs nothing
**Rule.** Tracing, supervision, metrics and similar work must sit behind a flag or a null check, so that users who did not ask for it allocate and compute nothing.
**Why.** An unguarded hook costs time on every operation or fiber, and often an object per instance.
**Before / after.** From [#9762](https://github.com/zio/zio/pull/9762) (`core/shared/src/main/scala/zio/internal/MutableConcurrentQueue.scala`). Unbounded queues stopped updating two atomic counters.
```scala
// before
new LinkedQueue[A]
// after
LinkedQueue[A](addMetrics = false)
// in impls/LinkedQueue.scala
private[this] val enqueuedCounter = if (addMetrics) new AtomicLong(0) else null
```
In the run loop the same shape is `if (RuntimeFlags.opSupervision(_runtimeFlags))`. Fiber start and exit guard metrics with `RuntimeFlags.runtimeMetrics`.
**Support.** 16 comments / 11 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** Whatever reads the disabled data now gets nothing (here the counts return 0). Changing a constructor can break binary compatibility: [#9762](https://github.com/zio/zio/pull/9762) kept the public one. A guard is still a check on a hot path, see R4.
**Confirm.** JMH with the feature off against the base branch, `-prof gc`. A test with the feature on.
**PRs.** [#9762](https://github.com/zio/zio/pull/9762), [#8745](https://github.com/zio/zio/pull/8745), [#9653](https://github.com/zio/zio/pull/9653).

### L2  Lazy for users, strict inside
**Rule.** A public method that returns an effect does nothing until the effect runs. Inside an effect that is already suspended, use ready values (`Exit.succeed`, `ZIO.successFn`, `Exit.unit`) and strict parameters.
**Why.** `ZIO.succeed(v)` allocates a `Sync` node. Its by-name argument also allocates a closure when it captures something; one that captures nothing is a cached instance. `Exit.succeed(v)` is already a value.
**Before / after.** From [#8961](https://github.com/zio/zio/pull/8961) (`core/shared/src/main/scala/zio/ZIO.scala`): the value is already computed when the lambda runs.
```scala
// before
case v => ZIO.succeed(v)
self.foldZIO[R1, E2, A1](h, a => ZIO.succeed(a))
// after
case v => Exit.succeed(v)
self.foldZIO[R1, E2, A1](h, ZIO.successFn)
```
The reverse case, by-name used more than once, needs one evaluation. From [#10083](https://github.com/zio/zio/pull/10083) (`streams/shared/src/main/scala/zio/stream/ZStream.scala`): `val maxChunkSize0 = maxChunkSize`, inside `ZChannel.suspend`.
**Support.** 14 comments / 12 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** This is the main trap. `map` and `flatMap` on an `Exit` run the function at once, so replacing `ZIO.succeed(x)` with `Exit.succeed(x)` can make user code run, or throw, while the effect is being built. [#11832](https://github.com/zio/zio/pull/11832) was closed by its author because most sites returned the value from public methods. After [#8961](https://github.com/zio/zio/pull/8961) a stack trace difference was reported.
**Confirm.** For each replaced site: is it inside a continuation or suspension? If it is a method's return value, reject. A test that builds the effect and does not run it.
**PRs.** [#8961](https://github.com/zio/zio/pull/8961), [#9418](https://github.com/zio/zio/pull/9418), [#10083](https://github.com/zio/zio/pull/10083), [#11832](https://github.com/zio/zio/pull/11832) (closed).

## Technique: lazy to strict, or back (T12)

23 performance PRs used it, 17 merged. It changes when side effects, exceptions and traces happen ([#8961](https://github.com/zio/zio/pull/8961)). For every changed signature or constructor, answer three questions:

1. Can the argument have a side effect or throw? If yes, it must stay deferred.
2. Is it used zero times, once, or many times? Zero favours by-name. Many times needs a local `val`.
3. Is the method public? Then changing `=> A` to `A` changes behaviour and the binary signature (`compat` skill).

The strict variant for internal callers should be `private[zio]`.

## When NOT to flag

- `Exit.succeed` inside a `flatMap`, `foldZIO` or `suspendSucceed` body, with an argument already computed.
- A by-name parameter on a public constructor such as `ZIO.succeed`. It is the point of the API.
- A runtime-flag or null check that already existed, or one outside per-operation paths.
- A finalizer operator chosen for its guarantees in code that runs once per resource.
- `case` order changes in ordinary code outside the run loop, where the gain cannot be measured.
