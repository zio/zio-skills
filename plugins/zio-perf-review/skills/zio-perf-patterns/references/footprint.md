# Memory footprint

Purpose: check bytes that live as long as an object does.

Load this file when the diff adds, removes or retypes a `val`, `var` or `lazy val` in a class, adds a constructor parameter that a method reads, or changes a class that exists in large numbers (fiber, queue, promise, `FiberRefs`, chunk, scope).

A pattern match is an estimate: finding one of these shapes is a reason to check, not a finding.

Terms: *per instance* means paid once for every object created. *JOL* (Java Object Layout) is a tool that prints an object's real layout. *Header* is the JVM's bookkeeping at the start of each object, often 12 bytes.

## Quick scan

- New `val` or `var` in `FiberRuntime`, a queue, promise or chunk class: M1
- New `new AtomicInteger`, `AtomicLong` or `LongAdder` field: M1
- A constructor parameter newly read inside a method (it becomes a field): M1
- New `lazy val`, especially on a per-instance class: L1
- `val` in an object that is rarely read, where a `def` would do: M1, L1
- A field whose value follows from other fields: T13

### M1  Every field in a per-instance object costs
**Rule.** A field on an object that exists in large numbers needs a reason. Prefer deriving the value, a local in the method, or a plain `var` where only one thread writes.
**Why.** JVM object sizes grow in 8-byte steps (default settings). One new field can cost 8 bytes per instance, or nothing if it fits in unused padding. A field that points to a new object also pays for that object. Reading the source does not tell which: use JOL.

Worked case 1, a per-fiber field counted in bits (#8745). The first version added `private val nForkedFibers = new AtomicInteger(0)` to `FiberRuntime`. Review estimated 64 more bits on every fiber, plus at least 128 bits for the atomic object. Only the fiber's own run loop writes the counter, so no atomic was needed.

Worked case 2, the capacity-1 queue (#11731, open, not merged). Reading the constructor parameter `addMetrics` in methods would turn it into a field. The computed layout grows from 24 to 32 bytes per queue. The proposed code tests the already stored adder for `null` instead.

**Before / after.** From #8745 (`core/shared/src/main/scala/zio/internal/FiberRuntime.scala`):
```scala
private val nForkedFibers   = new AtomicInteger(0)  // first version
private var _forksSinceYield = 0                    // present today
```
From #9762 (`core/shared/src/main/scala/zio/internal/impls/LinkedQueue.scala`), no `addMetrics` field:
```scala
override def enqueuedCount(): Long = if (enqueuedCounter ne null) enqueuedCounter.get() else 0L
```
**Support.** 14 comments / 14 PRs (strong).
**Confidence.** asserted in most threads; some sizes computed or measured.
**Era.** current.
**Risk.** Replacing a field with a recomputation moves cost to every call. Dropping `volatile` or an atomic is wrong if another thread reads or writes the value. Safety question: which threads touch it.
**Confirm.** JOL on base and head; `javap -p` to list fields. Run JOL in more than one JVM mode and say which: default, compact object headers (`-XX:+UseCompactObjectHeaders`, a normal option from JDK 25, off by default) and, if large heaps matter, no compressed references (`-XX:-UseCompressedOops`). The answer can differ: in #11821 a removed field saved 8 bytes per object under the default layout and nothing with compact headers, where the freed bytes became padding. `object-layout.sh` takes the flags in `JOL_JAVA_OPTS`.
**PRs.** [#8745](https://github.com/zio/zio/pull/8745), [#11731](https://github.com/zio/zio/pull/11731), [#9762](https://github.com/zio/zio/pull/9762), [#9763](https://github.com/zio/zio/pull/9763), [#9042](https://github.com/zio/zio/pull/9042)

### L1  `lazy val` is not free
**Rule.** Do not add a `lazy val` to a per-instance class to save a small computation. Use a `val`, a `def`, or a `var` with a `def` that fills it.
**Why.** It adds a field whether or not it is ever read, plus initialization state. Scala 2 and 3 compile it differently: on Scala 2, reading involves a volatile read and first use takes a lock. Scala 3 has `@threadUnsafe` to drop that, which Scala 2 does not have.
**Before / after.** Proposed in the #9328 review, then replaced before merge:
```scala
private[this] lazy val needsTransformWhenForked: Boolean = ...   // rejected
private[this] def needsTransformWhenForked: Boolean = ...        // with a var cache
```
The cache has since changed (#10695). Today in `core/shared/src/main/scala/zio/FiberRefs.scala`:
```scala
private[this] var _needTransformWhenForked: List[FiberRef[_]] = null
private[this] def needTransformWhenForked: List[FiberRef[_]] =
```
**Support.** 14 comments / 10 PRs (strong).
**Confidence.** asserted in review, not measured.
**Era.** current. Check both Scala 2 and Scala 3 output.
**Risk.** A `var` cache without synchronization may compute twice and may be seen late by other threads: only safe for idempotent, immutable results. A `val` in place of a `lazy val` computes eagerly, which can slow construction or change initialization order. A plain `def` recomputes on each call. Safety question: lazy made eager, thread visibility.
**Confirm.** `javap -c -p` on each Scala version, JOL for size.
**PRs.** [#9328](https://github.com/zio/zio/pull/9328), [#10695](https://github.com/zio/zio/pull/10695), [#8746](https://github.com/zio/zio/pull/8746), [#10079](https://github.com/zio/zio/pull/10079)

## Techniques

Support here is "PRs using the technique / merged".

### T13  Remove or shrink a field
**Rule.** A field whose value can be derived from other state can be removed. State the invariant that makes the derivation right.
**Why.** Saves bytes on every instance and, for counters, a write per operation.
**Before / after.** From #485 (`OneElementConcurrentQueue.scala`, now under `core/shared/src/main/scala/zio/internal/`): the second adder was removed.
```scala
override def enqueuedCount(): Long =
  if (isEmpty()) dequeuedCount() else dequeuedCount() + 1
```
The PR reported the object going from 48 to 32 bytes.
**Support.** 21 PRs / 12 merged (strong).
**Confidence.** measured (object size, reported in #485).
**Era.** current.
**Risk.** The removed value must be derivable from other state. A derived value read without a lock can be briefly inaccurate under concurrency. Safety question: invariants, concurrent readers.
**Confirm.** JOL for size; a test that pins the derived value, including under concurrency.
**PRs.** [#485](https://github.com/zio/zio/pull/485), [#3343](https://github.com/zio/zio/pull/3343), [#9477](https://github.com/zio/zio/pull/9477)

## When NOT to flag

- Singletons and objects created once per application or layer.
- Short-lived objects that never outlive one call: that is allocation, see `allocation.md`.
- A new field that JOL shows fits in existing padding, in every JVM mode you report.
- A `lazy val` in an `object` or other single instance.
- A `def` turned into a `val` on a single instance.
