# Collections and loops

Purpose: check that collections are built, sized and walked cheaply for the sizes ZIO really sees.

Load this file when the diff creates a builder, `Map`, `Set`, `StringBuilder` or array, calls `size` on an `Iterable`, prepends then reverses a `List`, or replaces a combinator, recursion or `for` with a loop.

A pattern match is an estimate: finding one of these shapes is a reason to check, not a finding.

Terms: *boxing* is wrapping a primitive such as `Int` in an object. A *builder* accumulates elements and produces a collection. Most collections inside ZIO are tiny (0, 1 or a few elements).

## Quick scan

- `new StringBuilder()`, `ChunkBuilder.make[A]()`, `new HashMap` where the size is known: C1, T17
- Buffer capacity computed from `n`, parallelism or user input: T17
- `.size` or `.length` on an `Iterable`, `Seq` or `List`: C2
- `x :: acc` followed by `.reverse`, or `acc ++ more` in a loop: C3, T22
- A new data structure with no special case for 0 or 1: C4, T05
- `for (i <- 0 until n)`, `foldLeft`, `foreach` on a hot path: C5, T06
- A full scan inside a repeatedly called method: T22

### C1  Give builders and maps a size
**Rule.** When the final size is known or well bounded, pass it to the builder, buffer or map.
**Why.** Growing copies the backing array or rehashes the table.
**Before / after.** From #9416 (`core/shared/src/main/scala/zio/ZLogger.scala`):
```scala
val sb = new StringBuilder()      // before
val sb = new StringBuilder(256)   // after
```
From #9081 (`core/shared/src/main/scala-2.13+/zio/stm/ZSTMUtils.scala`), for a map, capacity is not element count:
```scala
val size = if (expectedNumElements <= 3) 4 else Math.ceil(expectedNumElements / 0.75d).toInt
new mutable.HashMap[K, V](size, 0.75d)
```
**Support.** 15 comments / 9 PRs (medium).
**Confidence.** asserted.
**Era.** current.
**Risk.** A wrong hint wastes memory on every instance. See T17 for unbounded sizes.
**Confirm.** JMH `-prof gc`.
**PRs.** [#9416](https://github.com/zio/zio/pull/9416), [#9081](https://github.com/zio/zio/pull/9081), [#8819](https://github.com/zio/zio/pull/8819)

### C2  Do not walk a collection to learn its size
**Rule.** Use `isEmpty`, `sizeCompare` or `knownSize`, or pass the collection to `sizeHint`. If `size` is needed, compute it once.
**Why.** `size` on a `List` walks it. On a one-shot `Iterable` it consumes the elements.
**Before / after.** From #5836 (`core/shared/src/main/scala/zio/Chunk.scala`):
```scala
builder.sizeHint(iterable.size)   // before
builder.sizeHint(iterable)        // after: hints only if the size is known
```
**Support.** 6 comments / 3 PRs (weak).
**Confidence.** asserted.
**Era.** current. `sizeCompare` and `knownSize` are missing on Scala 2.12.
**Risk.** `knownSize` returns -1 for `List` and others: code that needs the real size cannot use it (#9365).
**Confirm.** Test with a `List` and a one-shot `Iterable`.
**PRs.** [#5836](https://github.com/zio/zio/pull/5836), [#9365](https://github.com/zio/zio/pull/9365), [#8718](https://github.com/zio/zio/pull/8718)

### C3  Pick the collection by the operation
**Rule.** To append and then read in order, use `ListBuffer`, not prepend and reverse. To build a `Chunk`, use `ChunkBuilder`. To iterate or index a known size, use an array.
**Why.** Reverse allocates a second list. Repeated concatenation allocates on each step. Arrays have the cheapest iteration.
**Before / after.** From #8990 (`core/shared/src/main/scala/zio/ZIO.scala`):
```scala
val builder = new ListBuffer[A]
...
if (cause eq null) builder.append(s.value)
```
Reported in the #8990 review: about half the time and allocation of prepend and reverse.
**Support.** 19 comments / 16 PRs (strong).
**Confidence.** measured for `ListBuffer` against reverse; other choices asserted.
**Era.** current.
**Risk.** Mutable structures must not escape or be shared between fibers or re-runs of the same effect. Create them inside the effect.
**Confirm.** JMH `-prof gc`; a test that runs the effect twice.
**PRs.** [#8990](https://github.com/zio/zio/pull/8990), [#10248](https://github.com/zio/zio/pull/10248), [#8904](https://github.com/zio/zio/pull/8904)

### C4  Tiny collections need simple code
**Rule.** Handle size 0 and 1 cheaply. Do not replace a small `List` or small map with a heavier structure.
**Why.** For a few elements, setup, hashing and resizing cost more than a linear walk.
**Before / after.** From #9365 (`core/shared/src/main/scala/zio/ZIO.scala`):
```scala
in.length match {
  case 0 => ZIO.succeed(Array.empty[B])
  case 1 => ZIO.suspendSucceed(f(in(0)).map(Array(_)))
```
**Support.** 5 comments / 4 PRs (weak).
**Confidence.** asserted.
**Era.** current.
**Risk.** A special case can behave differently from the general path (laziness, interruption, result type). Safety question: do 0, 1 and many behave the same.
**Confirm.** JMH with sizes 0, 1, 2 and many.
**PRs.** [#9365](https://github.com/zio/zio/pull/9365), [#3416](https://github.com/zio/zio/pull/3416), [#10695](https://github.com/zio/zio/pull/10695)

### C5  `while` loops in hot code
**Rule.** In hot code, use `while` with a local index or iterator, not `for` over a range, `foldLeft` or `foreach`.
**Why.** `for (i <- 0 until n)` compiles to `foreach` with a function. A `var` that the function writes is moved to the heap. `foldLeft` can box a primitive accumulator. For closure cost see `closures.md`.
**Before / after.** From #9129 (`core/shared/src/main/scala/zio/Config.scala`):
```scala
(0 until raw.length).foldLeft(true) { (b, i) =>   // before

while (i < selfLength) {                          // after
  val char = if (i >= thatLength) 'a' else that.raw(i)
  isEqual = isEqual | (self.raw(i) ^ char)
```
**Support.** 12 comments / 6 PRs (medium).
**Confidence.** asserted; the compiled shape of `for` was stated in review.
**Era.** current.
**Risk.** Off-by-one and early-exit errors. Index access on a `List` is linear: use an iterator. For loops over effects see T06.
**Confirm.** `javap -c -p` (look for `boxToInteger`, `IntRef`), JMH `-prof gc`.
**PRs.** [#9129](https://github.com/zio/zio/pull/9129), [#8093](https://github.com/zio/zio/pull/8093), [#2590](https://github.com/zio/zio/pull/2590)

## Techniques

Support here is "PRs using the technique / merged".

### T05  Replace a data structure
**Rule.** Accept a new structure only with numbers for the common small case as well as the large one.
**Why.** A better structure for large inputs often has more setup cost.
**Before / after.** From #8904 (`core/shared/src/main/scala/zio/Chunk.scala`): a builder became an array.
```scala
val builder  = ChunkBuilder.make[B]()                                  // before
val newArr = Array.ofDim[AnyRef](self.length).asInstanceOf[Array[B]]   // after
```
**Support.** 140 PRs / 62 merged (strong).
**Confidence.** judgement call: check each PR's own numbers.
**Era.** current.
**Risk.** The common small case gets slower (#4422, closed). Ordering or equality can differ.
**Confirm.** JMH at several sizes, including 0 and 1.
**PRs.** [#8904](https://github.com/zio/zio/pull/8904), [#4422](https://github.com/zio/zio/pull/4422)

### T06  `while` loop instead of recursion or combinators
**Rule.** Replacing recursive effects with a loop saves allocations, but must keep yielding and interruption.
**Why.** Each recursive step builds new effect objects.
**Before / after.** From #9131 (`core/shared/src/main/scala/zio/ZIO.scala`):
```scala
lazy val loop: ZIO[R, E, Nothing] = self *> ZIO.yieldNow *> loop   // before
ZIO                                                                // after
  .whileLoop(true)(self)(ZIO.unitFn)
```
**Support.** 35 PRs / 22 merged (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** Lost pause points: a fiber may never yield, which starves others, most visibly on a single thread (#9131). Safety question: pause point removed.
**Confirm.** A test with interruption and a second fiber on one thread.
**PRs.** [#9131](https://github.com/zio/zio/pull/9131), [#8904](https://github.com/zio/zio/pull/8904)

### T17  Pre-size buffers
**Rule.** Allocate the needed size up front, but never an unchecked size from parallelism or user input.
**Why.** Avoids resize copies.
**Before / after.** #9061 gave parallel stream operators a fixed default buffer (`streams/shared/src/main/scala/zio/stream/ZStream.scala`):
```scala
def mapZIOPar[R1 <: R, E1 >: E, A2](n: => Int, bufferSize: Int = 16)(f: A => ZIO[R1, E1, A2])
```
**Support.** 29 PRs / 23 merged (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** Sizing from a parallelism setting gives a huge buffer when parallelism is unbounded (#9061). Changing a default size can also cap parallelism: #9061 had a later fix for that. Safety question: bounded buffers.
**Confirm.** Test with very large and unbounded parallelism.
**PRs.** [#9061](https://github.com/zio/zio/pull/9061), [#8904](https://github.com/zio/zio/pull/8904), [#8991](https://github.com/zio/zio/pull/8991)

### T22  Better algorithmic complexity
**Rule.** Replace a repeated full scan with an index or sorted lookup when inputs can be large.
**Why.** Cost stops growing with the whole input on each call.
**Before / after.** From #8183 (`core/shared/src/main/scala/zio/ConfigProvider.scala`):
```scala
lazy val keyPaths = TreeSet.empty[String] ++ mapWithIndexSplit.keySet
keyPaths
  .iteratorFrom(pathString)
  .takeWhile(_.startsWith(pathString))
```
**Support.** 60 PRs / 31 merged (strong).
**Confidence.** measured where the PR says so: #8183 reported about 80 times faster at 1000 keys.
**Era.** current.
**Risk.** The large case improves while the common small case slows (#4422).
**Confirm.** JMH at small and large sizes.
**PRs.** [#8183](https://github.com/zio/zio/pull/8183), [#6376](https://github.com/zio/zio/pull/6376), [#4422](https://github.com/zio/zio/pull/4422)

## When NOT to flag

- Cold paths: configuration, layer construction, test reporting, error rendering.
- Combinators over a handful of elements that run once per program.
- A `StringBuilder` with no good size estimate: the default is acceptable.
- `size` on a `Chunk`, array or other constant-time type.
- A `size()` call used as a hint just before a full traversal of the same map.
- Tail-recursive methods over data: Scala already compiles them to loops.
