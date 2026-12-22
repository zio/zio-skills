# Run-loop cost: what each effect step costs

Purpose: judge whether a diff makes ZIO execute more, or fewer, steps than needed.

Load this file when the diff adds or rewrites `flatMap`, `map`, `for`, `*>`, `zipRight`, `suspendSucceed`, `Promise.make`, `Ref.make`, `Queue.bounded`, `Semaphore.make`, `fork`, `yieldNow`, `FiberRef` or environment reads, inside library code.

A pattern match is an estimate. Finding one of these shapes in a diff is a reason to check, not a finding.

Terms. An *effect node* is one object that describes a step (`Sync`, `FlatMap`, ...). The *run loop* is `runLoop` in `core/shared/src/main/scala/zio/internal/FiberRuntime.scala`, which executes nodes one after another on a fiber.

## Quick scan

- Several `X.make` calls in a row in one `for`, inside an operator (R1)
- `for { ... } yield x`, `x = expr` lines in a `for`, `.map(...)` straight after `.flatMap(...)` (R2)
- `suspendSucceed` or `ZIO.succeed(...).flatMap` around code that is already deferred (R3)
- Work done for `ZIO.unit`, an empty collection or a finished fiber (R6)
- New `yieldNow`, or a recursive loop replaced by `whileLoop` (R7)
- `fork`, `forkDaemon`, `await` of a fiber that may be done (T18)
- `ZIO.fiberId`, `fiberIdWith`, `FiberRef#getWith`, `descriptorWith` before a branch that may not need it (T19)

## What one step costs (read from today's `runLoop`)

Each iteration of the loop does this, in order:

1. If the `OpSupervision` flag is on, calls the supervisor's `onEffect`.
2. `drainQueueWhileRunning`: polls the fiber's inbox for messages such as interrupt signals.
3. Increments an op counter. If it passes `MaxOperationsBeforeYield` (10240) and cooperative yielding is on, queues the current effect and leaves the loop.
4. Pattern matches on the node, in this order: `Exit.Success`, `Sync`, `FlatMap`, `FoldZIO`, `Mapped`, `Stateful`, `Async`, `UpdateRuntimeFlagsWithin`, `WhileLoop`, `YieldNow`, `Exit.Failure`, `UpdateRuntimeFlags`.

A `FlatMap`, `FoldZIO` or `Mapped` node pushes a frame on the fiber's stack and moves to its first effect. The frame is popped when that effect produces a value. A `FlatMap` whose first effect is a `Sync` is evaluated in the same iteration, with no frame ([#11197](https://github.com/zio/zio/pull/11197)). A `Mapped` frame is applied while popping, without a new effect node ([#10405](https://github.com/zio/zio/pull/10405)).

Review advice older than [#10405](https://github.com/zio/zio/pull/10405) says "a `map` is a `flatMap`". In today's source `map` is its own node and is cheaper, but it still costs a node, a closure and a frame.

## Rules

### R1  One unsafe block instead of many effects
**Rule.** In internal operators, create several primitives with their `unsafe` constructors inside one effect, not with one effect and one `flatMap` each.
**Why.** Each `make` effect costs a node, a continuation closure and at least one run-loop iteration.
**Before / after.** From [#9383](https://github.com/zio/zio/pull/9383) (`streams/shared/src/main/scala/zio/stream/ZChannel.scala`).
```scala
// before
errorSignal <- Promise.make[Nothing, Unit]
permits     <- Semaphore.make(n.toLong)
// after, inside one ZIO.fiberIdWith { fiberId => ... }
val errorSignal = Promise.unsafe.make[Nothing, Unit](fiberId)(Unsafe)
val permits     = Semaphore.unsafe.make(n0)(Unsafe)
```
**Support.** 19 comments / 10 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** The constructors must stay inside an effect that runs on every execution. Moved outside, one `Ref` or `Queue` is shared by all runs. Finalizers registered by the old steps must still be registered. A `Promise` takes a fiber id that shows in fiber dumps: check it is the right one.
**Confirm.** A test that runs the same effect value twice. JMH `-prof gc` for the gain.
**PRs.** [#9383](https://github.com/zio/zio/pull/9383), [#9556](https://github.com/zio/zio/pull/9556), [#10267](https://github.com/zio/zio/pull/10267).

### R2  Fewer `map` / `flatMap` steps
**Rule.** Drop steps that only repackage a value. Use an operator that does the job in one node (`scopeWith`, `fiberIdWith`, `environmentWithZIO`, `exitWith`). Use local `val`s, not `=` lines in a `for`.
**Why.** Each step is a node, a closure and a frame. Fewer run-loop steps is a common merged optimization (177 performance PRs tried it, 126 merged). A `for` ends in a `map` for its `yield`. An `=` line in a `for` adds a `map` that builds a tuple (asserted in review; check with `javap` on the Scala versions the build uses).
**Before / after.** From [#9401](https://github.com/zio/zio/pull/9401) (`streams/shared/src/main/scala/zio/stream/ZChannel.scala`).
```scala
// before
ZIO.scope.flatMap(scope => self.toPullIn(scope))
// after
ZIO.scopeWith(self.toPullIn(_))
```
**Support.** 13 comments / 11 PRs (strong).
**Confidence.** asserted.
**Era.** current. Re-judge advice about the cost of `map` (see above).
**Risk.** Fewer steps means fewer points where interruption and yielding happen. Collapsing loop steps can starve other fibers ([#9131](https://github.com/zio/zio/pull/9131)). A check and its action may no longer be separated, or may become newly separated: re-read the order.
**Confirm.** `javap -c -p` for `for` desugaring. JMH for the gain.
**PRs.** [#9383](https://github.com/zio/zio/pull/9383), [#9401](https://github.com/zio/zio/pull/9401), [#10693](https://github.com/zio/zio/pull/10693).

### R3  Do not suspend what is already suspended
**Rule.** Do not wrap code in `suspendSucceed` when it already runs inside a continuation (`flatMap`, `fiberIdWith`, `withFiberRuntime`, `uninterruptibleMask`) or inside another suspension. Share a private non-suspending method instead.
**Why.** `suspendSucceed` is a `FlatMap` node plus a closure, and one run-loop iteration.
**Before / after.** From [#9848](https://github.com/zio/zio/pull/9848) (`core/shared/src/main/scala/zio/internal/FiberRuntime.scala`). `interruptAs` already suspends, so it calls the unsuspended half of `await`.
```scala
def await(implicit trace: Trace): UIO[Exit[E, A]] =
  ZIO.suspendSucceed(awaitUnsafe)
// inside interruptAs, itself in ZIO.suspendSucceed:
awaitUnsafe(trace)
```
**Support.** 11 comments / 8 PRs (medium).
**Confidence.** asserted.
**Era.** current.
**Risk.** If the outer construct does not in fact defer the code, it now runs when the effect is built. Stream and channel constructors are not all lazy (raised in [#10060](https://github.com/zio/zio/pull/10060), closed unmerged). See L2 in `feature-cost.md`.
**Confirm.** A test that counts side effects at build time and at run time.
**PRs.** [#9848](https://github.com/zio/zio/pull/9848), [#9383](https://github.com/zio/zio/pull/9383).

### R7  A yield is not free
**Rule.** Do not add `yieldNow` where the runtime's own op counter is enough. The other half, "loops must still yield", belongs to the safety skill: here, only name it as the risk.
**Why.** A yield queues the effect, leaves the run loop and resubmits the fiber to the executor.
**Before / after.** From [#9131](https://github.com/zio/zio/pull/9131) (`core/shared/src/main/scala/zio/ZIO.scala`, `forever`).
```scala
// before
lazy val loop: ZIO[R, E, Nothing] = self *> ZIO.yieldNow *> loop
// after
ZIO.whileLoop(true)(self)(ZIO.unitFn)
```
The `WhileLoop` node counts each iteration toward the op limit ([#9289](https://github.com/zio/zio/pull/9289)), so long loops still yield.
**Support.** 8 comments / 6 PRs (medium).
**Confidence.** judgement call.
**Era.** current. Older threads about Scala.js yield cost predate today's scheduler.
**Risk.** Removing a yield can starve other fibers, above all for a loop whose body never suspends. A hand-written loop outside the run loop is not counted.
**Confirm.** A test with a second fiber that must make progress, on one thread and on Scala.js.
**PRs.** [#9131](https://github.com/zio/zio/pull/9131), [#9289](https://github.com/zio/zio/pull/9289).

### T18  Avoid a fiber fork or thread switch
**Rule.** Where the result can be had on the current fiber or thread (target already done, or idle and on the same executor), take that path instead of forking or suspending.
**Why.** A fork allocates a fiber. A switch queues work and resumes later.
**Before / after.** From [#9848](https://github.com/zio/zio/pull/9848) (`core/shared/src/main/scala/zio/internal/FiberRuntime.scala`, `interruptAs`), which runs the interrupted fiber on the caller's thread.
```scala
if (running.compareAndSet(false, true)) {
  val executor = getCurrentExecutor()
  if (executor.isCurrentThreadInExecutor) drainQueueOnCurrentThread(0)
  else drainQueueLaterOnExecutor(false)
}
```
**Support.** 82 PRs, 35 merged.
**Confidence.** measured (a gain of about 60% is reported in [#9848](https://github.com/zio/zio/pull/9848) for that change as a whole).
**Era.** current.
**Risk.** High. This change was followed by a fix for an observer memory leak ([#10199](https://github.com/zio/zio/pull/10199)). Running other work inline can also change stack depth, executor and clean-up order.
**Confirm.** JMH, plus interruption tests repeated many times (`nonFlaky`) and a retention check.
**PRs.** [#9848](https://github.com/zio/zio/pull/9848), [#10199](https://github.com/zio/zio/pull/10199).

### T19  Avoid `FiberRef`, fiber id and environment lookups
**Rule.** Read fiber state only on the branch that uses it. Read several values in one `withFiberRuntime` instead of chaining lookup effects.
**Why.** Reading through an effect costs a node, a closure and an iteration before any work.
**Before / after.** From [#11813](https://github.com/zio/zio/pull/11813) (`core/shared/src/main/scala/zio/Queue.scala`, `take`): the fiber id is read only when the queue is empty.
```scala
queue.poll(null.asInstanceOf[A]) match {
  case null =>
    ZIO.fiberIdWith { fiberId =>
```
Also [#10354](https://github.com/zio/zio/pull/10354) (`ZIO.blocking`): `getWith(zio.onExecutor(_))` became `onExecutorWith(_.getFiberRef(FiberRef.currentBlockingExecutor))(zio)`.
**Support.** 22 PRs, 19 merged.
**Confidence.** asserted (gains reported in [#10354](https://github.com/zio/zio/pull/10354) are the author's).
**Era.** current.
**Risk.** Moving a lookup moves a step between a check and its action. Executor locking and interruption behaviour must stay the same ([#10354](https://github.com/zio/zio/pull/10354)).
**Confirm.** Tests for shutdown, interruption and `blockingOn`. JMH for the gain.
**PRs.** [#10354](https://github.com/zio/zio/pull/10354), [#11813](https://github.com/zio/zio/pull/11813).

## See also: R6, short-circuit finished or empty work

A finished fiber, an empty chunk or a no-op finalizer should not build and run the general path. `happy-path.md` owns this rule. Note that `ZIO.unit` is a `Sync` node and `Exit.unit` is a different object, so a check for "no-op" may need both.

## When NOT to flag

- Code that runs once per application, layer or test suite, not per element or per operation.
- Tests, examples, and user-facing documentation code.
- A step that waits on real I/O, a lock or a fork: one extra `map` is lost in that cost.
- A `for` with a trailing `map` in a cold path where it reads better.
- A `yieldNow` that exists for fairness or ordering. Ask why it is there before suggesting removal.
- Effects the run loop must see separately, for interruption or finalizer registration.
