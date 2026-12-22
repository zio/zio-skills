# Contention: cost when threads share state

Check what a change costs when several threads or fibers use the same state.

**Load this file when the diff** adds or removes any of: `synchronized`, `ReentrantLock`, `Semaphore`, `Ref.Synchronized`, `Atomic*`, `compareAndSet`, `lazySet`, `@volatile`, a `while` retry loop, `ConcurrentHashMap` or another concurrent collection, padding fields, a thread pool, or any code in `ZScheduler.scala`.

A matching code shape is an estimate. It is a reason to check, not a finding.

Terms: *contention* is threads waiting for, or retrying on, one shared thing. *CAS* (compare-and-swap) writes a value only if it did not change since it was read. *False sharing* is two cores slowing each other by writing to one cache line. *Padding* adds unused fields to prevent that.

## Quick scan

- `synchronized` or `.lock()` added around a small state change: N1
- `Ref.Synchronized` or `Semaphore` guarding an update that runs no effect: N1
- `new Atomic...` or `@volatile` on a field that one thread writes: N2
- `@volatile` removed from, or missing on, a field another thread reads: N2
- One lock, one counter or one `computeIfAbsent` on a path used by many threads: N3
- Several locks taken in one operation: N3
- A change in ordering, FIFO behaviour or id allocation: N4
- A new executor or thread pool, or blocking calls on the default executor: N5

## Warning sign: how often such changes get merged

Share of performance PRs using each technique that were merged:

| Technique | Merged | Known risk |
|---|---|---|
| Lock to atomics, or back | 11 of 59 | permit counts and stalls ([#9611](https://github.com/zio/zio/pull/9611)) |
| Reduce contention or false sharing | 15 of 71 | memory per instance; lock changes can stall ([#8907](https://github.com/zio/zio/pull/8907), [#9611](https://github.com/zio/zio/pull/9611)) |
| Scheduler and thread-pool behaviour | 10 of 83 | delayed wake-ups can stall work ([#11021](https://github.com/zio/zio/pull/11021)) |

The open scheduler issue [#9878](https://github.com/zio/zio/issues/9878) had 36 PRs mentioning it and none merged (counted December 2026).

**A change in any of these three areas raises the risk level of the review by one step.** Treat `ZScheduler.scala` and executors as the highest level: ask for numbers on several thread counts, and for an argument that work cannot be left waiting.

## Rules

### N1  Atomics and CAS before locks and spinning
**Rule.** For a plain state change, prefer an atomic update or a concurrent collection to a lock or a busy loop. Keep a lock (or `Semaphore`) when effects run inside the update.
**Why.** A lock makes other threads wait. A spin loop burns CPU while waiting. CAS retries only when two writers collide, and the update function may then run more than once.
**Before / after.** fenced scala, from [#10219](https://github.com/zio/zio/pull/10219) (`core/shared/src/main/scala/zio/ZLayer.scala`).
```scala
// before
private[this] val ref = Ref.Synchronized.unsafe.make(Map.empty[...])
ref.modifyZIO { map => ... }
// after
private[this] val map = new ConcurrentHashMap[...]
map.computeIfAbsent(layer, ...) // builds the effects, runs none of them
```
Counter-case: `Ref.Synchronized` still guards updates with `Semaphore.unsafe.make(1)` (`core/shared/src/main/scala/zio/Ref.scala`), because its update function is an effect and cannot be retried with CAS.
**Support.** 14 comments / 12 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** Lost permits, lost wake-ups or a stall ([#9611](https://github.com/zio/zio/pull/9611), not merged). Safety question: does the new code keep permit counts, ordering and interruption?
**Confirm.** A contended test that checks totals; jcstress; JMH with several threads and with one.
**PRs.** [#10219](https://github.com/zio/zio/pull/10219), [#152](https://github.com/zio/zio/pull/152), [#391](https://github.com/zio/zio/pull/391), [#1338](https://github.com/zio/zio/pull/1338), [#9500](https://github.com/zio/zio/pull/9500)

### N2  `@volatile` and atomics only where threads really share
**Rule.** A field written and read only by the owning fiber's thread can be a plain `var`. Use `@volatile` or an atomic when another thread reads or writes it.
**Why.** A volatile or atomic access limits reordering and caching. An atomic is also one more object.
**Before / after.** fenced scala, from [#8745](https://github.com/zio/zio/pull/8745) (`core/shared/src/main/scala/zio/internal/FiberRuntime.scala`): a counter that only the fiber itself updates.
```scala
// proposed in the PR
private val nForkedFibers = new AtomicInteger(0)
// as merged
private var _forksSinceYield = 0
```
**Support.** 14 comments / 11 PRs (strong).
**Confidence.** asserted in review, not measured.
**Era.** current.
**Risk.** A plain field read from another thread can be stale. Status read from outside the fiber needed a thread-safe variable ([#9945](https://github.com/zio/zio/pull/9945)). Safety question: list every reader and writer; which threads are they?
**Confirm.** grep for all uses; `javap -p -v` shows the volatile flag; jcstress for a race argument.
**PRs.** [#8745](https://github.com/zio/zio/pull/8745), [#9945](https://github.com/zio/zio/pull/9945), [#462](https://github.com/zio/zio/pull/462)

### N3  Reduce contention
**Rule.** Hold a lock only while state changes. When taking several locks, take them in one fixed order. Split a hot shared structure so threads do not all meet on it.
**Why.** Time under a lock, and writes to one shared location, make cores wait for each other.
**Before / after.** fenced scala, from [#9081](https://github.com/zio/zio/pull/9081) (`core/shared/src/main/scala/zio/stm/ZSTM.scala`): one global lock became one lock per `TRef`, taken in `TRef` id order.
```scala
// before
Sync(globalLock) { ... }
// after
ZSTMLockSupport.lock(tRefs) { ... } // tRefs is a sorted set
```
A second shape: read with `get` and publish with `putIfAbsent` in place of `computeIfAbsent`, so reads do not lock ([#9296](https://github.com/zio/zio/pull/9296), `core/shared/src/main/scala/zio/VersionSpecific.scala`). The value may then be computed more than once.
**Support.** 13 comments / 11 PRs (strong).
**Confidence.** measured in one case (about 20% under contention, reported in [#9081](https://github.com/zio/zio/pull/9081)); otherwise asserted.
**Era.** current.
**Risk.** Deadlock from unordered locks; duplicate computation; padding adds memory to every instance. Safety question: is every multi-lock path ordered, and does correctness rely on "computed exactly once"?
**Confirm.** JMH at 1, 4 and many threads; read every row ([#10637](https://github.com/zio/zio/pull/10637) was slower at several thread counts). JOL for object size.
**PRs.** [#9081](https://github.com/zio/zio/pull/9081), [#9296](https://github.com/zio/zio/pull/9296), [#721](https://github.com/zio/zio/pull/721), [#863](https://github.com/zio/zio/pull/863), [#10378](https://github.com/zio/zio/pull/10378)

### N4  Speed against fairness and ordering is a choice
**Rule.** When a change gives up ordering or fairness for speed, or keeps them at a cost, the PR should say which. This is a judgement call.
**Why.** Ordering needs shared state or queueing. Dropping it removes that cost but changes what users can rely on.
**Before / after.** fenced scala, from [#8745](https://github.com/zio/zio/pull/8745) (`core/shared/src/main/scala/zio/FiberId.scala`): sequential fiber ids were given up to avoid a shared counter.
```scala
// before
FiberId.Runtime(_fiberCounter.getAndIncrement(), java.lang.System.currentTimeMillis(), location)
// after
val id = ThreadLocalRandom.current().nextInt(Int.MaxValue)
FiberId.Runtime(id, java.lang.System.currentTimeMillis(), location)
```
**Support.** 11 comments / 7 PRs (medium).
**Confidence.** judgement call.
**Era.** current.
**Risk.** Items or wake-ups arrive in a new order; a waiter can be overtaken. Safety question: which order or fairness guarantee did callers have, and is it still true?
**Confirm.** An ordering test under contention; the docs of the changed type.
**PRs.** [#8745](https://github.com/zio/zio/pull/8745), [#834](https://github.com/zio/zio/pull/834), [#3216](https://github.com/zio/zio/pull/3216), [#9131](https://github.com/zio/zio/pull/9131)

### N5  Right thread pool, no idle threads (check first)
**Rule.** Blocking work goes to the blocking executor; CPU work stays on the default executor. Do not keep threads that have nothing to do.
**Why.** A blocked thread on the default executor cannot run other fibers. An idle thread costs memory.
**Before / after.** No merged example found for today's code.
**Support.** 6 comments / 5 PRs (medium).
**Confidence.** asserted.
**Era.** check first (old runtime). The 2018 advice names a "main" or "unyielding" pool and a very short keep-alive. Today's JVM code differs: the default executor is `ZScheduler` (`Executor.makeDefault` in `core/jvm-native/src/main/scala/zio/internal/DefaultExecutors.scala`), and `Blocking.blockingExecutor` (`core/jvm-native/src/main/scala/zio/internal/Blocking.scala`) is a `ThreadPoolExecutor` with core size 0 and a 60 second keep-alive. Scala.js has one thread and uses the default executor for blocking work.
**Risk.** Changes to wake-up or pool behaviour can leave work waiting ([#11021](https://github.com/zio/zio/pull/11021)). Safety question: can work now wait for a thread that is blocked or busy?
**Confirm.** A test with blocking and CPU-heavy tasks; scheduler benchmarks at several thread counts.
**PRs.** [#439](https://github.com/zio/zio/pull/439), [#295](https://github.com/zio/zio/pull/295), [#8955](https://github.com/zio/zio/pull/8955), [#11021](https://github.com/zio/zio/pull/11021)

## When NOT to flag

- Locks or atomics on start-up, shutdown or metric-creation paths (see `cold-paths.md`).
- A lock around an update that runs effects, or where CAS cannot express the change.
- A `computeIfAbsent` whose key set fills once and is then only read, unless a benchmark shows contention.
- A volatile read on a path that already goes through a queue or a promise: judgement call, not above a nit.
- A kept ordering guarantee that costs some speed, when the PR says so.
