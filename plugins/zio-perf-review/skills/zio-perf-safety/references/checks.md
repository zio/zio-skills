# Safety checks: did the faster code change what it does?

Questions that find a behaviour change in an optimization which the PR's own tests do not show. In this history, merged optimizations that were later undone or repaired mostly failed on behaviour or memory, not on speed.

Load this file when the diff moves, merges or removes work: clean-up code, a fork, a queue or lock, a `yield`, an effect wrapper, an equality test, an assertion, or an internal effect type.

A code shape matching a question is a reason to check, not a finding.

Quick scan:

| Shape in the diff | Ask |
|---|---|
| `ensuring`, `addFinalizer`, `onExit`, `close` moved or merged | S1, S2 |
| new `if` around clean-up, a new field or cache, `fork`, `forkIn`, a child scope | S2, S3, S13 |
| `Queue.unbounded`, a size taken from a parameter | S4 |
| recursion turned into `while` or `whileLoop`, `yieldNow` added or removed | S5 |
| `ZIO.succeed(x)` turned into `Exit`, `lazy val` or `=> A` turned strict | S6, S11 |
| wake-up, unpark or submit logic; `synchronized` turned into atomics | S7, S8 |
| `==` turned into `eq`; a new read-then-write | S9, S10 |
| `private[zio]` effect node reshaped; `assert` added, removed or disabled | S12, S14 |
| queue, mailbox or batching replaced | S15 |
| a collection swapped for one that compacts or drains on access | S16 |
| an effect stored for later, work moved to worker fibers, a captured value turned into a lookup | S17 |
| `size`, `sizeCompare`, `isEmpty`, `head` on an input in a method returning an effect | S18 |
| a new `Int` counter or index per element, a size taken from an argument | S19, S4 |
| a field added to, removed from or retyped in a `Serializable` class; a new field holding a helper object | S20 |

In the test sketches, `subject`, `resource` and `op` stand for the code under review. Run each sketch on base and head.
Terms: a *finalizer* is code that must run when an effect or scope ends. A *fiber* is ZIO's lightweight thread. The *run loop* is the interpreter that executes effect steps one by one. A *defect* is an unexpected error (`Cause.die`); a *failure* is a typed error (`Cause.fail`).

### S1  Does clean-up still run once, in the same order, on success, failure and interruption?
**Asked when the diff.** merges, chains, caches or skips finalizers or close effects (`a *> b` on a stored close, a `null` or `ZIO.unit` shortcut).
**What went wrong before.** [#10343](https://github.com/zio/zio/pull/10343) stopped chaining no-op finalizers in recursive stream `flatMap`. After the later [#10760](https://github.com/zio/zio/pull/10760) stream tests became flaky, and [#10855](https://github.com/zio/zio/pull/10855) reverted #10343.
**How to check by reading.** List every path to the finalizer in base and head: success, failure, interruption, early exit. Compare the count, the order, and whether each still runs uninterruptibly.
**Test recipe.** Modelled on the `ensuring` tests in `ZStreamSpec`. Repeat with `ZIO.unit` and `ZIO.fail("boom")` as the body.
```scala
test("finalizers run once, inner first, on interruption") {
  for {
    log     <- Ref.make(List.empty[String])
    started <- Promise.make[Nothing, Unit]
    body     = started.succeed(()) *> ZIO.never
    fiber   <- subject(body).ensuring(log.update(_ :+ "inner")).ensuring(log.update(_ :+ "outer")).fork
    _       <- started.await *> fiber.interrupt
    order   <- log.get
  } yield assertTrue(order == List("inner", "outer"))
} @@ TestAspect.nonFlaky
```
**PRs.** [#10343](https://github.com/zio/zio/pull/10343), [#10760](https://github.com/zio/zio/pull/10760), [#10855](https://github.com/zio/zio/pull/10855)

### S2  If clean-up is skipped as a shortcut, is the condition tested both ways?
**Asked when the diff.** adds `if (done) ... else remove/close`, or returns early before an unregister step.
**What went wrong before.** [#9848](https://github.com/zio/zio/pull/9848) sped up `race` and interruption. A null check was inverted, so observers of running fibers were never removed. [#10199](https://github.com/zio/zio/pull/10199) fixed it (`ne null` became `eq null`).
**How to check by reading.** Say in words when the skip applies, then match it against the condition. Check `eq`/`ne` and every negation.
**Test recipe.** Modelled on the "observers" suite in `FiberRuntimeSpec`. Test the case that must clean up, not only the one that may skip.
```scala
test("observer is removed from a fiber that is still running") {
  val called = Ref.unsafe.make(false)(Unsafe.unsafe)
  val obs: Exit[Nothing, Nothing] => Unit = _ => called.unsafe.set(true)(Unsafe.unsafe)
  for {
    fiber <- ZIO.never.fork
    _     <- ZIO.succeedUnsafe { implicit u => fiber.unsafe.addObserver(obs); fiber.unsafe.removeObserver(obs) }
    _     <- fiber.interrupt
    seen  <- called.get
  } yield assertTrue(!seen)
} @@ TestAspect.nonFlaky(100) // place in package zio
```
**PRs.** [#9848](https://github.com/zio/zio/pull/9848), [#10199](https://github.com/zio/zio/pull/10199)

### S3  Can anything now stay in memory longer?
**Asked when the diff.** adds a field, cache, pool, child scope or stored closure; stops nulling a slot; forks into a long-lived scope; captures a constructor parameter.
**What went wrong before.** [#8204](https://github.com/zio/zio/pull/8204) added child scopes on a scope that could live forever; [#8355](https://github.com/zio/zio/pull/8355) removed them. Faster stream operators ([#8819](https://github.com/zio/zio/pull/8819), [#8863](https://github.com/zio/zio/pull/8863), [#8908](https://github.com/zio/zio/pull/8908), [#8997](https://github.com/zio/zio/pull/8997)) were reverted by [#9054](https://github.com/zio/zio/pull/9054) after leak reports. A large async rework, [#7272](https://github.com/zio/zio/pull/7272), grew the heap and needed follow-ups ([#7553](https://github.com/zio/zio/pull/7553)).
**How to check by reading.** For each new reference: who holds it, who drops it, and how long does the holder live?
**Test recipe.** The reachability test of [#9733](https://github.com/zio/zio/pull/9733) (`RefSpec`). For stream loops, see "does not leak memory with long-running flatMap" in `ZStreamSpec` ([#10760](https://github.com/zio/zio/pull/10760)).
```scala
test("a removed value can be collected") {
  class Bar
  ZIO.succeedUnsafe { implicit u =>
    val pairs = Array.fill(1000) {
      val bar = new Bar
      val ref = Ref.unsafe.make(bar) // replace with the holder under review
      (ref, new scala.ref.WeakReference(bar), ref.unsafe.set(null))
    }
    java.lang.System.gc()
    assertTrue(pairs.forall(_._2.get.isEmpty))
  }
} @@ TestAspect.jvmOnly
```
**PRs.** [#8355](https://github.com/zio/zio/pull/8355), [#9054](https://github.com/zio/zio/pull/9054), [#9733](https://github.com/zio/zio/pull/9733)

### S4  Are buffers and queues still bounded?
**Asked when the diff.** uses `Queue.unbounded`, or sizes a queue, array or builder from parallelism or other user input.
**What went wrong before.** A stream operator's outgoing queue was sized by parallelism, which can be `Int.MaxValue`. [#9061](https://github.com/zio/zio/pull/9061) added a buffer size of 16. A bound also has a cost: [#11306](https://github.com/zio/zio/pull/11306) (still open on 2026-12-22) reports that parallelism above the buffer size is not honoured.
**How to check by reading.** Find each capacity. Ask what stops the producer when the consumer is slow, and what `Int.MaxValue` does.
**Test recipe.** Modelled on the `mapZIOPar` suite in `ZStreamSpec`.
```scala
test("a stalled consumer stops the producer; huge parallelism still works") {
  for {
    pulled <- Ref.make(0)
    source  = ZStream.range(0, 10000).rechunk(1).tap(_ => pulled.update(_ + 1))
    fiber  <- source.mapZIOPar(4)(ZIO.succeed(_)).mapZIO(_ => ZIO.never).runDrain.fork
    _      <- live(ZIO.sleep(500.millis))
    n      <- pulled.get
    _      <- fiber.interrupt
    all    <- ZStream.range(0, 100).mapZIOPar(Int.MaxValue)(ZIO.succeed(_)).runCollect
  } yield assertTrue(n < 100, all.size == 100)
}
```
**PRs.** [#9061](https://github.com/zio/zio/pull/9061), [#11306](https://github.com/zio/zio/pull/11306)

### S5  Was a pause point removed, or a needless one added?
**Asked when the diff.** replaces recursion with a loop, or adds or removes `ZIO.yieldNow`. A *pause point* is where a fiber lets other fibers run.
**What went wrong before.** [#9131](https://github.com/zio/zio/pull/9131) rewrote `forever`, `repeatN` and `retry` as loops. [#9289](https://github.com/zio/zio/pull/9289) then made the runtime auto-yield while evaluating loops.
**How to check by reading.** Does the new loop go through the run loop's operation count? A plain Scala `while` does not. An extra `yieldNow` costs a reschedule, so ask what needs it.
**Test recipe.** One thread, and a bounded loop so the test always ends.
```scala
test("a long loop lets another fiber run before it ends") {
  val one = Executor.fromJavaExecutor(java.util.concurrent.Executors.newSingleThreadExecutor())
  val program = for {
    count <- Ref.make(0)
    loop  <- subject(count.update(_ + 1)).fork // e.g. _.repeatN(100000)
    seen  <- count.get.fork.flatMap(_.join)
    _     <- loop.join
    total <- count.get
  } yield assertTrue(seen < total)
  program.onExecutor(one)
} @@ TestAspect.nonFlaky(20)
```
**PRs.** [#9131](https://github.com/zio/zio/pull/9131), [#9289](https://github.com/zio/zio/pull/9289)

### S6  Is an effect that was lazy now run early?
**Asked when the diff.** replaces `ZIO.succeed(x)` with a ready `Exit` value, caches an effect, or evaluates a by-name argument while building.
**What went wrong before.** [#11832](https://github.com/zio/zio/pull/11832) (not merged) returned `Exit.emptyChunk` from public methods; a public method returning `ZIO` promises a lazy description. [#8961](https://github.com/zio/zio/pull/8961) made `Exit` run `fold` eagerly; a stack trace difference was reported afterwards, link not confirmed.
**How to check by reading.** Is the ready value returned from a public method, or only nested inside another effect? Nested is usually fine.
**Test recipe.** Count side effects at build time and at run time.
```scala
test("building the effect runs nothing; each run runs it again") {
  var calls  = 0
  val effect = subject { calls += 1; 1 }
  val before = calls
  for {
    _ <- effect
    _ <- effect
  } yield assertTrue(before == 0, calls == 2)
}
```
**PRs.** [#11832](https://github.com/zio/zio/pull/11832), [#8961](https://github.com/zio/zio/pull/8961)

### S7  Can work end up waiting on a thread that may be blocked?
**Asked when the diff.** wakes fewer workers, delays an unpark, keeps work on the submitting worker, or runs another fiber's work on the current thread.
**What went wrong before.** [#11021](https://github.com/zio/zio/pull/11021) (not merged) delayed wake-ups until a local queue filled; it was turned down because queued work could wait behind a busy or blocking worker.
**How to check by reading.** For every submitted task, name the thread that will run it if the submitting thread never returns.
**Test recipe.** None here on purpose. Ask the question and ask the author for the argument. Anything found goes to "Private findings".
**PRs.** [#11021](https://github.com/zio/zio/pull/11021)

### S8  Does a lock-free rewrite keep fairness, ordering and permit counts?
**Asked when the diff.** replaces STM, `synchronized` or a lock with atomics and a waiter structure.
**What went wrong before.** [#9611](https://github.com/zio/zio/pull/9611) (not merged) rewrote `Semaphore`; review found it could stall waiters. [#3210](https://github.com/zio/zio/pull/3210) went the other way: a global lock after many STM retries, trading fairness for progress.
**How to check by reading.** Follow acquire, release and interrupt-while-waiting. Every taken permit needs one return on every path. Check who is served first.
**Test recipe.** Modelled on `SemaphoreSpec`.
```scala
test("permits are all returned when waiters are interrupted") {
  for {
    semaphore <- Semaphore.make(3) // replace with the primitive under review
    fibers    <- ZIO.foreach(1 to 100)(_ => semaphore.withPermit(ZIO.yieldNow).fork)
    _         <- ZIO.foreachDiscard(fibers.zipWithIndex.filter(_._2 % 2 == 0))(_._1.interrupt)
    _         <- ZIO.foreachDiscard(fibers)(_.await)
    free      <- semaphore.available
  } yield assertTrue(free == 3L)
} @@ TestAspect.nonFlaky
```
**PRs.** [#9611](https://github.com/zio/zio/pull/9611), [#3210](https://github.com/zio/zio/pull/3210)

### S9  Was `==` replaced by `eq` on values that may be boxed?
**Asked when the diff.** compares with `eq` or `ne` where the static type is a type parameter or `Any`.
**What went wrong before.** [#8989](https://github.com/zio/zio/pull/8989) used `eq` in `FiberRefs`; equal boxed numbers are often distinct objects. [#9100](https://github.com/zio/zio/pull/9100) added `eqWithBoxedNumericEquality`.
**How to check by reading.** Can the value be a number? What happens when `eq` is false but `==` is true: wasted work, or a wrong answer?
**Test recipe.** Use numbers outside the small boxed cache (above 127).
```scala
test("equal boxed numbers are treated as equal") {
  val a: AnyRef = java.lang.Long.valueOf(100000L)
  val b: AnyRef = java.lang.Long.valueOf(100000L)
  assertTrue(a ne b, a == b, subject(a, b) == oldImpl(a, b))
}
```
**PRs.** [#8989](https://github.com/zio/zio/pull/8989), [#9100](https://github.com/zio/zio/pull/9100)

### S10  Is there a new run-loop step between a check and the action that depends on it?
**Asked when the diff.** reads state, then acts in a later effect (`flatMap`, `async`, `yieldNow` between them). Interruption or another fiber can arrive in the gap.
**What went wrong before.** After [#9848](https://github.com/zio/zio/pull/9848), an interruption arriving just as `raceFibersWith` suspended could leave the effect unfinished. [#10258](https://github.com/zio/zio/pull/10258) fixed it.
**How to check by reading.** Write down the effect steps between the read and the act on base and head. Each new step is a new window.
**Test recipe.** Repeat many times with a timeout.
```scala
test("interrupting at any moment still completes and cleans up") {
  for {
    open  <- Ref.make(0)
    fiber <- subject(open.update(_ + 1), open.update(_ - 1)).fork // acquire, release
    _     <- fiber.interrupt
    n     <- open.get
  } yield assertTrue(n == 0)
} @@ TestAspect.nonFlaky(1000) @@ TestAspect.timeout(30.seconds)
```
**PRs.** [#9848](https://github.com/zio/zio/pull/9848), [#10258](https://github.com/zio/zio/pull/10258)

### S11  Does an error still arrive the same way, failure or defect?
**Asked when the diff.** replaces `ZIO.attempt` or `ZIO.suspend` with `succeed`, `suspendSucceed` or a ready `Exit`, or moves an expression out of an effect.
**What went wrong before.** [#7918](https://github.com/zio/zio/pull/7918) (not merged) replaced `attempt` with `succeed` in `ZIO.fromTry`; an exception thrown while evaluating the argument would have become a defect instead of a failure.
**How to check by reading.** Find every user expression that moved. Does it still run inside something that catches it, and catches it the same way?
**Test recipe.**
```scala
test("a throwing argument is still a typed failure") {
  val boom                  = new RuntimeException("boom")
  def arg: scala.util.Try[Int] = throw boom
  for {
    exit <- ZIO.fromTry(arg).exit // call the method under review
  } yield assert(exit)(Assertion.fails(Assertion.equalTo(boom)))
}
```
**PRs.** [#7918](https://github.com/zio/zio/pull/7918)

### S12  Does other code look inside the changed internals?
**Asked when the diff.** changes the shape, name or kind (case class or not) of an internal effect node or other `private[zio]` type.
**What went wrong before.** [#8866](https://github.com/zio/zio/pull/8866) (not merged) reshaped `ZIO.Sync`; `zio-profiling` pattern matches on it.
**How to check by reading.** `gh search code --owner zio 'ZIO.Sync'` (use the changed name). Also check the repo's own macros and tools.
**Test recipe.** Pin the shape that others match on. Place in package `zio`; a shape change stops it compiling.
```scala
test("Sync can still be matched and evaluated") {
  ZIO.succeed(1) match {
    case ZIO.Sync(_, eval) => assertTrue(eval() == 1)
    case _                 => assertTrue(false)
  }
}
```
**PRs.** [#8866](https://github.com/zio/zio/pull/8866)

### S13  Is the parent and child link between fibers kept?
**Asked when the diff.** starts work with `unsafe.run`, a raw executor submit or `forkDaemon` where the old code ran it in the same fiber or a child.
**What went wrong before.** [#388](https://github.com/zio/zio/pull/388) (not merged) ran the continuation of a sleep through `unsafeRunAsync`, which loses the fiber hierarchy.
**How to check by reading.** Follow interruption and fiber-local values from the caller to the new place where the work runs.
**Test recipe.**
```scala
test("interrupting the parent interrupts the work") {
  for {
    started <- Promise.make[Nothing, Unit]
    stopped <- Promise.make[Nothing, Unit]
    work     = (started.succeed(()) *> ZIO.never).onInterrupt(stopped.succeed(()))
    fiber   <- subject(work).fork
    _       <- started.await *> fiber.interrupt
    _       <- stopped.await
  } yield assertCompletes
} @@ TestAspect.timeout(30.seconds)
```
**PRs.** [#388](https://github.com/zio/zio/pull/388)

### S14  Can a build flag now drop an input check?
**Asked when the diff.** adds or changes `assert`, or elision flags (`-Xelide-below`, `-Xdisable-assertions`).
**What went wrong before.** Release builds remove `assert` calls (`BuildHelper.scala`). In [#8980](https://github.com/zio/zio/pull/8980), which disabled run-loop assertions, argument checks were kept by writing them as `require`.
**How to check by reading.** Each `assert` must guard an internal invariant. A check on user input must be `require` or an explicit `throw`.
**Test recipe.** Ordinary test builds keep assertions, so this test cannot replace the reading.
```scala
test("invalid input is rejected") {
  for {
    exit <- ZIO.attempt(subject(-1)).exit
  } yield assert(exit)(Assertion.fails(Assertion.isSubtype[IllegalArgumentException](Assertion.anything)))
}
```
**PRs.** [#8980](https://github.com/zio/zio/pull/8980), [#9021](https://github.com/zio/zio/pull/9021)

### S15  Is the order of items kept under contention?
**Asked when the diff.** replaces a queue or mailbox, adds a fast slot beside a queue, batches, or re-queues items.
**What went wrong before.** Two fiber mailbox rewrites, [#10427](https://github.com/zio/zio/pull/10427) and [#10523](https://github.com/zio/zio/pull/10523) (neither merged): review found that a newer message could pass older ones between the fast slot and the overflow queue.
**How to check by reading.** With two storage places, show that a new item cannot enter the first while older items wait in the second.
**Test recipe.** Modelled on the contention tests in `QueueSpec`.
```scala
test("each producer's items stay in order") {
  for {
    queue <- Queue.bounded[(Int, Int)](4) // replace with the structure under review
    ps    <- ZIO.foreach(1 to 4)(p => ZIO.foreachDiscard(1 to 100)(i => queue.offer((p, i))).fork)
    items <- ZIO.foreach(1 to 400)(_ => queue.take)
    _     <- ZIO.foreachDiscard(ps)(_.join)
  } yield assertTrue((1 to 4).forall(p => items.filter(_._1 == p).map(_._2) == (1 to 100)))
} @@ TestAspect.nonFlaky
```
**PRs.** [#10427](https://github.com/zio/zio/pull/10427), [#10523](https://github.com/zio/zio/pull/10523)

### S16  Does a read now change the structure it reads?
**Asked when the diff.** replaces a plain collection with one that compacts, drains, migrates or caches on access; makes `iterator`, `size`, `toChunk` or a getter move items between internal parts.
**What went wrong before.** [#10637](https://github.com/zio/zio/pull/10637) (not merged) stored a fiber's children in a structure whose `iterator` polls one part and inserts into another. A second reader on another thread could then see an item in neither part, so a parent could skip a child.
**How to check by reading.** List every reader and the thread it runs on. For each, ask what a second reader sees halfway through the first one's read.
**Test recipe.** Two threads read in a loop while a third checks that every item added is seen by a full read. Run it on the structure alone first, then through the real caller.
**PRs.** [#10637](https://github.com/zio/zio/pull/10637)

### S17  Does the work still run in the same fiber context?
**Asked when the diff.** stores an effect to run later or elsewhere; moves per-item work from a fresh fiber to a reused worker fiber; replaces a value captured at the call site with a lookup inside the effect (`fiberId`, `FiberRef`, executor, interruptibility).
**What went wrong before.** [#10092](https://github.com/zio/zio/pull/10092) (not merged) completed a promise with an effect that read the fiber id when run, so each waiter recorded itself and not the caller. [#8908](https://github.com/zio/zio/pull/8908) (merged, later reverted by [#9054](https://github.com/zio/zio/pull/9054)) ran each element's effect on long-lived worker fibers in place of one fiber per element.
**How to check by reading.** For each value the effect reads from its fiber, name the fiber that read it before and the fiber that reads it now. Check `FiberRef` values set by the caller, the interruptible or uninterruptible region, and what a `fork` inside the user function becomes a child of.
**Test recipe.**
```scala
test("user function sees the caller's fiber-local value and region") {
  for {
    ref  <- FiberRef.make(0)
    seen <- ref.locally(42)(subject(a => ref.get.zip(ZIO.checkInterruptible(ZIO.succeed(_)))))
  } yield assertTrue(seen.forall(_._1 == 42))
}
```
Run the same test inside `.uninterruptible`, with a failing element, under a watchdog: it must still end.
**PRs.** [#10092](https://github.com/zio/zio/pull/10092), [#8908](https://github.com/zio/zio/pull/8908), [#9054](https://github.com/zio/zio/pull/9054)

### S18  Is the input read once, and only when the effect runs?
**Asked when the diff.** adds `isEmpty`, `size`, `sizeCompare`, `knownSize`, `head` or `iterator` on an input collection in a method that returns an effect; adds a fast path chosen from the input's size.
**What can go wrong.** The size is decided when the effect is built, so a mutable collection changed before the run takes the wrong branch. A size test that pulls from an iterator consumes elements of a single-pass `Iterable`, and forces or re-evaluates a lazy one. Each extra traversal repeats any side effect of the collection. This is the collection form of S6.
**How to check by reading.** Mark where the effect value is built and where it runs. Every read of the input must be on the run side, and the fast path must use the same iterator as the general path. `knownSize` is the only size read that never touches elements.
**Test recipe.**
```scala
test("input is read when the effect runs, exactly once") {
  final class OneShot[A](it: Iterator[A]) extends Iterable[A] { def iterator: Iterator[A] = it }
  val buf = scala.collection.mutable.ListBuffer(1)
  val eff = subject(buf)            // build
  buf ++= List(2, 3)                // change before the run
  for {
    grown <- eff
    once  <- subject(new OneShot(Iterator(1, 2, 3)))
  } yield assertTrue(grown.size == 3, once.size == 3)
}
```
**PRs.** No merged example is cited for this question; it was added after a replay review showed the shape.

### S19  Can a new counter, index or size overflow?
**Asked when the diff.** adds an `Int` sequence number, index or permit count that grows with every element; multiplies or adds a user-supplied size; allocates from a parallelism or buffer parameter.
**What went wrong before.** [#8908](https://github.com/zio/zio/pull/8908) sized internal structures from the parallelism argument; with a very large value the operator failed where the old one worked, one of the reports behind the revert [#9054](https://github.com/zio/zio/pull/9054).
**How to check by reading.** For each new number: what is its largest value on a stream that never ends, and with `Int.MaxValue` as the argument? What happens one step past it?
**Test recipe.** Run with the argument at `Int.MaxValue`. For a running counter, start it near its limit in a scratch copy and push a few elements through.
**PRs.** [#8908](https://github.com/zio/zio/pull/8908), [#9054](https://github.com/zio/zio/pull/9054)

### S20  Did the serialized form of a `Serializable` class change?
**Asked when the diff.** adds, removes or retypes a field in a class that is `Serializable` (many zio data types are, `Chunk` among them), or stores a helper object in such a class.
**What can go wrong.** A class without an explicit `serialVersionUID` gets one computed from its shape, fields included. Change a field and the id changes: bytes written by the old version no longer load in the new one (`InvalidClassException`). A new field whose type is not `Serializable` makes writing fail (`NotSerializableException`).
**How to check by reading.** Does the class, or one it is nested in, declare `@SerialVersionUID`? If not, any field change changes the id. Is the type of every new field serializable?
**Test recipe.** Three runs, in this order:
1. Check first whether older releases could be read at all. Write an instance with an older release, read it with the base commit. If base already fails, the PR breaks nothing that worked: report as info, not as a finding.
2. Write with base, read with head, and the other way round.
3. Write and read with head alone (catches a new non-serializable field).
`serialver -classpath <cp> <class>` prints the id on each side without a run.
**Where it came up.** [#11821](https://github.com/zio/zio/pull/11821) removed a field from the primitive array chunks. The id changed, but step 1 showed that chunks written by two older releases already could not be read, so it was reported as info.
**PRs.** [#11821](https://github.com/zio/zio/pull/11821)

## Differential test

Run the old and new implementation on many random inputs and compare the result, the final state and the order of calls.

1. Get the old method: `git show <base>:<path>`, copy the body into a scratch spec as `oldImpl`. Do not commit it.
2. Generate inputs with `check(Gen...)`, including empty, one, many, failing and interrupted cases.
3. Record every user callback in a `Ref` and compare the two logs, not only the results.

## Mutation check

Break the new code on purpose, one small change at a time, and run the PR's tests. Examples: invert a condition, drop a finalizer, skip a `null` reset, change a bound by one, remove a `yieldNow`. A test that survives every mutation pins nothing. Say which mutations survived. Restore the code afterwards.

## Private findings

If a check turns up something that could harm users of a released version (work that never finishes, memory that grows without bound, a lost item), it does not go in the public review text. Put it in a private section for the maintainer.

## When NOT to flag

- The diff is on a cold path and only changes how a value is computed, with the same laziness, errors and clean-up.
- A ready `Exit` used only nested inside another effect.
- `eq` on values whose static type is a concrete reference class with no value equality.
- A changed serialized form (S20) when the base commit already cannot read what older releases wrote: info only.
