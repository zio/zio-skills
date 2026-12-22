# Closures, captured variables and loops

Find function objects and heap-moved variables created by code that looks allocation free.

A pattern match is an estimate: finding one of these shapes in a diff is a reason to check, not a finding.

Load this file when the diff adds lambdas, local `def`s or `var`s, `for` loops over ranges, or `foreach` / `map` / `forall` on collections in hot code.

Terms: a *closure* is a function object that *captures* (holds a reference to) variables from the enclosing scope. An *`ObjectRef` / `IntRef`* is a heap box the Scala compiler creates for a local `var` that a closure or nested function changes.

## Quick scan

- A lambda inside a method that runs per element, referring to local values or `this`: A4
- A `def` passed where a function is expected (`tap(f)`), on a per-call path: A4
- `var` declared in a method and used inside a lambda or nested `def`: A4
- `for (i <- 0 until n)` or `(0 until n).foreach` / `foldLeft`: C5
- `.foreach`, `.forall`, `.map(...).sum` over an array or collection in internals: C5
- By-name parameter (`=> A`) on a new internal hot method: A4

### A4  Closures and captured variables

**Rule.** On a hot path, create a function once (a `val` next to where it is used, or at class or object level) and reuse it. Keep mutable locals out of lambdas and nested functions.

**Why.** A lambda that captures state is a new object each time the enclosing code runs. A captured `var` becomes an `ObjectRef` or `IntRef`: one extra object, and every read and write goes through the heap. A lambda that captures nothing does not need a new object.

**Before / after.** A stored thunk, from [#9081](https://github.com/zio/zio/pull/9081) (`core/shared/src/main/scala/zio/stm/TRef.scala`). Passing `newEntry()` to the by-name parameter of `getOrElseUpdate` reuses `newEntry` itself.

```scala
private[this] val newEntry = () => Entry(self.asInstanceOf[TRef[A & AnyRef]])
// ...
journal.getOrElseUpdate(self, newEntry())
```

A captured `var` read and written less, from [#8819](https://github.com/zio/zio/pull/8819) (`core/shared/src/main/scala/zio/internal/FiberRuntime.scala`). The review form was adopted: loop on a local, assign the captured `curr` once.

```scala
def skip() = {
  var next: Fiber.Runtime[_, _] = null
  while (iterator.hasNext && (next eq null)) {
    next = iterator.next()
    if ((next ne null) && !next.isAlive()) next = null
  }
  curr = next
}
```

**Support.** 28 comments / 19 PRs (strong).
**Confidence.** checked in bytecode for the `getOrElseUpdate` thunk (reported in [#9081](https://github.com/zio/zio/pull/9081) from decompiled code); the rest asserted.
**Era.** current.
**Risk.** A function moved to a `val` in a class adds a field to every instance and keeps what it captures alive as long as the instance. A value read once at construction no longer sees later changes. Safety question: *is anything retained longer, or read earlier, than before?*
**Confirm.** `javap -c -p`: look for `invokedynamic` with captured arguments and for `scala/runtime/ObjectRef` or `IntRef`. JMH `-prof gc`.
**PRs.** [#9081](https://github.com/zio/zio/pull/9081), [#8819](https://github.com/zio/zio/pull/8819).

### C5  `while` loops in hot code (the closure side)

**Rule.** In hot internals, use a `while` loop with an index or iterator where `for`, `foreach` or `foldLeft` would create a closure or box a number.

**Why.** `for (i <- 0 until n)` is not a loop to the compiler. It is `(0 until n).foreach(closure)`. A `var` changed in the body is then moved to the heap, and `foldLeft` with an `Int` accumulator can box it (see `boxing.md`).

**Before / after.** From [#9129](https://github.com/zio/zio/pull/9129) (`core/shared/src/main/scala/zio/Config.scala`, `Secret.equals`). The "before" form was a revision inside that PR.

```scala
// before: var isEqual becomes a heap variable
for (i <- 0 until selfLength) {
// after
var i = 0
while (i < selfLength) {
  val char = if (i >= thatLength) 'a' else that.raw(i)
  isEqual = isEqual | (self.raw(i) ^ char)
  i += 1
}
```

From [#8093](https://github.com/zio/zio/pull/8093) (`core/shared/src/main/scala/zio/internal/ConcurrentWeakHashSet.scala`).

```scala
// before
this.segments.foreach(segment => segment.restructureIfNecessary(false))
// after
val iterator = this.segments.iterator
while (iterator.hasNext) iterator.next().restructureIfNecessary(false)
```

**Support.** 12 comments / 6 PRs (medium).
**Confidence.** asserted (the desugaring is standard Scala; the speed gain is not measured in these threads).
**Era.** current.
**Risk.** Off-by-one and lost early exit. Turning an effectful recursion into `ZIO.whileLoop` is a different change: it can remove yield points (places where a fiber gives up its thread) and so change fairness. [#9131](https://github.com/zio/zio/pull/9131) did such a rewrite; check single-threaded platforms (Scala.js, Native) and that retry loops still yield. Safety question: *was a pause point removed?*
**Confirm.** `javap -c -p`; JMH `-prof gc`; a fairness or interruption test for effect loops.
**PRs.** [#9129](https://github.com/zio/zio/pull/9129), [#8093](https://github.com/zio/zio/pull/8093), [#9131](https://github.com/zio/zio/pull/9131).

## When NOT to flag

- Code that runs once: construction, configuration, test setup, rendering.
- A lambda that captures nothing.
- A nested `def` on its own. It compiles to a private method, not a function object. Only captured `var`s and passing it as a function cost something.
- `foreach` on a user-facing path where the body does real work (I/O, effects) that dwarfs one object.
- `for` comprehensions over `ZIO`: that is a run-loop question, not this one.
