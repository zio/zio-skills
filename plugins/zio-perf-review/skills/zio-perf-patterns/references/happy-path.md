# Happy path and short-circuits

Find work done on the normal path that only a change, an error or a slow path needs.

A pattern match is an estimate: finding one of these shapes in a diff is a reason to check, not a finding.

Load this file when the diff rebuilds values that may be unchanged, sets up state before a branch, or adds an early return, size check or `eq` check.

Terms: the *happy path* is the case that succeeds without contention, errors or waiting. A *fast path* or *short-circuit* is an early branch that skips the general code. `eq` compares references (the same object), `==` compares values.

## Quick scan

- A new copy, `map`, `transform`, `-` or `updated` result wrapped without comparing to the old one: A5
- `equals` or join on large structures with no `eq` check first: A5
- `AtomicReference`, `Promise`, `FiberId` lookup or buffer created before the branch that needs it: A6
- `var x: Option[...]` for an error that is usually absent: A6
- `extends Throwable` used for control flow: A6
- `ZIO.foreach`-like code with no empty or one-element case: R6
- A new early branch testing `Exit.Success`, `ZIO.unit`, `isDone`, `isEmpty`, `size == 1`: R6 and T11

### A5  Return what you already have

**Rule.** When an operation changes nothing, return the same instance. Test cheap identity (`eq`) before structural work.

**Why.** A rebuilt but equal value costs the object, and it also hides "unchanged" from callers that test with `eq`.

**Before / after.** From [#8745](https://github.com/zio/zio/pull/8745) (`core/shared/src/main/scala/zio/FiberRefs.scala`).

```scala
// before
def delete(fiberRef: FiberRef[_]): FiberRefs =
  FiberRefs(fiberRefLocals - fiberRef)
// after
val newMap = fiberRefLocals - fiberRef
if (newMap eq fiberRefLocals) self
else FiberRefs(newMap)
```

[#9100](https://github.com/zio/zio/pull/9100) added `if (self eq that) true` to `ZEnvironment.equals` (`core/shared/src/main/scala/zio/ZEnvironment.scala`).

**Support.** 28 comments / 16 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** The shortcut relies on the collection returning the same object when nothing changes. That is a library detail: in [#8745](https://github.com/zio/zio/pull/8745) `HashMap#transform` did so on 2.13 but not on 2.12. Ask for a test that pins the behaviour on every Scala version. `eq` on boxed numbers is wrong (see `boxing.md`).
**Confirm.** A test asserting `eq` on the unchanged case, cross-built; JMH `-prof gc`.
**PRs.** [#8745](https://github.com/zio/zio/pull/8745), [#9100](https://github.com/zio/zio/pull/9100).

### A6  The normal path allocates nothing

**Rule.** Create state, look up context and box errors only in the branch that needs them. Control-flow exceptions should not collect a stack trace (`NoStackTrace`).

**Why.** Setup before a branch is paid by every call, including the ones that never use it.

**Before / after.** From [#11813](https://github.com/zio/zio/pull/11813) (`core/shared/src/main/scala/zio/Queue.scala`, `take`).

```scala
// before: fiber id read on every take
ZIO.fiberIdWith { fiberId =>
  if (shutdownFlag.get) ZIO.interrupt
// after: only when the queue is empty
queue.poll(null.asInstanceOf[A]) match {
  case null =>
    ZIO.fiberIdWith { fiberId =>
```

From [#9372](https://github.com/zio/zio/pull/9372) (`core/shared/src/main/scala/zio/Scope.scala`): the accumulated error starts as `null` and is built only on failure.

```scala
case Exit.Failure(c) => error = if (error eq null) c else error ++ c
```

For stack-trace-free control exceptions: No merged example found.

**Support.** 10 comments / 9 PRs (medium).
**Confidence.** asserted.
**Era.** current.
**Risk.** Moving a step into a branch changes what happens between a check and an action. Interruption and shutdown behaviour must be re-tested, as for [#11813](https://github.com/zio/zio/pull/11813). Safety question: *is there a new or missing step between check and action?*
**Confirm.** JMH `-prof gc` on the happy path; interruption and shutdown tests.
**PRs.** [#11813](https://github.com/zio/zio/pull/11813), [#9372](https://github.com/zio/zio/pull/9372).

### R6  Short-circuit finished or empty work

**Rule.** If the input is empty, has one element, or the result already exists, skip the general machinery (loop, fork, promise, queue). Technique T11 (fast path or short-circuit).

**Why.** The general code allocates iterators, builders, atomics or fibers and adds run-loop steps.

**Before / after.** From [#11813](https://github.com/zio/zio/pull/11813) (`core/shared/src/main/scala/zio/Queue.scala`, `take`). "Before" read the fiber id and built a promise before looking at the queue. "After" polls first and builds the waiting machinery only when the queue is empty.

```scala
queue.poll(null.asInstanceOf[A]) match {
  case null =>
    ZIO.fiberIdWith { fiberId =>
```

For collections, `knownSize` is the only size test that never touches elements. `isEmpty`, `sizeCompare` and `head` may take an iterator, which consumes a single-pass `Iterable` and forces a lazy one. Do the test inside the effect, on the iterator the general path will use (safety question S18).

**Support.** 16 comments / 15 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** See T11 below. Also: an empty-case branch that returns a ready value from a public method can make lazy work eager (`allocation.md`, A1). A size test done when the effect is built fixes the branch too early, and one that reads elements changes what the general path sees (S18).
**Confirm.** Tests for empty, one and many, for a collection changed between building and running the effect, and for a single-pass `Iterable`; a JMH run for each size.
**PRs.** [#11813](https://github.com/zio/zio/pull/11813).

## T11  Fast paths: two known risks

Fast paths are often not merged: 187 performance PRs used one, 90 merged.

**Risk 1: the fast path skips clean-up.** [#9848](https://github.com/zio/zio/pull/9848) added a check so `removeObserver` could skip work, with the condition inverted. Observers were not removed from running fibers, and memory leaked. [#10199](https://github.com/zio/zio/pull/10199) fixed it (`core/shared/src/main/scala/zio/internal/FiberRuntime.scala`).

```scala
// #9848
if (self._exitValue ne null)
// #10199
if (self._exitValue eq null)
```

Ask: what does the general path do besides return the result (finalizers, observers, parent links, interrupt status)? Does the fast path do all of it? Is there a test for the clean-up itself?

**Risk 2: the rare case gets faster and the common case slower.** Every new test runs for all callers. [#10092](https://github.com/zio/zio/pull/10092) was closed: a marginal gain for `interrupt`, which is rarely used, while `fail` got slower and the code harder. [#508](https://github.com/zio/zio/pull/508) added a failure short-circuit to `flatMap`; it was merged, and a follow-up issue questioned its cost on the success path.

Ask: how often is the new branch taken? Is there a benchmark for the case that does *not* take it?

**Safety questions this file triggers.** Clean-up skipped? Which case gets slower?

## When NOT to flag

- A missing fast path in cold code, or for a case nothing calls.
- A rebuild that is needed to publish a new immutable value.
- Missing `eq` shortcut where the structures are tiny and compared rarely.
- Special cases that only duplicate what the general code already does cheaply. Fewer branches is a valid choice (see `false-alarms.md`, J4).
