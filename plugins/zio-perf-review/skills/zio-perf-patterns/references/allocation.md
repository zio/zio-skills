# Allocation patterns

Find objects that a change creates per call or per element, when an existing one would do.

A pattern match is an estimate: finding one of these shapes in a diff is a reason to check, not a finding.

Load this file when the diff creates effects, `Exit`s, tuples, `Option`s, wrappers or empty values in code that runs per call, per element or per fiber.

Terms: the *run loop* is the interpreter in `FiberRuntime` that executes effects one node at a time. A *suspended* effect (`ZIO.succeed(x)`) runs its code later, when the effect runs. An *`Exit`* is a finished result that is also an effect.

## Quick scan

- `ZIO.unit`, `ZIO.succeed(constant)`, `ZIO.succeed(Chunk.empty)`, `ZIO.fail(None)` inside a `flatMap` or branch: A1
- `_ => ()`, `a => a`, `a => Exit.succeed(a)` written inline: A1
- `(a, b) match`, `case (x, y) =>` over a tuple built on the spot: A2
- `.get(k).fold`, `.get(k).getOrElse`, `Option(x)` then immediate match: A3
- `whenZIO` whose `Some` result is thrown away: A3
- A new wrapper case class put around each queue element or result: A3

### A1  Reuse constant instances

**Rule.** Where the same value is rebuilt on each call, use a cached one: `Exit.unit`, `Exit.none`, `Exit.failNone`, `Exit.emptyChunk`, `Exit.boolean(b)`, `ZIO.unitFn`, `ZIO.identityFn`, `ZIO.successFn`, `Cause.unit`, `promise.succeedUnit`. Several are `private[zio]`. Technique T03 (avoid an allocation) and T04 (cache a constant or instance).

**Why.** Each `ZIO.succeed(...)` is a new suspended node plus, often, a function object. An `Exit` constant is one object for the whole program.

**Before / after.** From [#9797](https://github.com/zio/zio/pull/9797) (`streams/shared/src/main/scala/zio/stream/internal/ChannelExecutor.scala`).

```scala
// before
if (currInput ne null) currInput.close(exit) else ZIO.unit
// after
if (currInput ne null) currInput.close(exit) else Exit.unit
```

A cached completion, from [#9571](https://github.com/zio/zio/pull/9571) (`core/shared/src/main/scala/zio/Promise.scala`, `streams/shared/src/main/scala/zio/stream/ZChannel.scala`).

```scala
// before
latch.succeed(()) *> f(outElem)
// after
latch.succeedUnit *> f(outElem)
```

**Support.** 27 comments / 22 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** Two, and both matter more than the saving.

1. *Laziness in public methods.* A public method that returns `ZIO` promises a lazy description. `Exit.succeed(x)` takes `x` by value, so `x` is evaluated when the method is called, not when the effect runs. A throw then escapes to the caller instead of becoming a failure of the fiber. [#11832](https://github.com/zio/zio/pull/11832) swapped `ZIO.succeed(Chunk.empty)` for `Exit.emptyChunk` at six sites and was closed for this reason: most of them were returned straight from public methods. The safe case is an `Exit` used where it is already wrapped in another effect (inside `flatMap`, `suspend`, a run-time branch), as limited in [#9360](https://github.com/zio/zio/pull/9360). Safety question: *did something lazy become eager?*
2. *Boxing and binary compatibility.* Removing an object by changing a signature can box a primitive instead, and can break libraries compiled against the old signature. [#10042](https://github.com/zio/zio/pull/10042) was closed for both. Safety question: *does this compile to the same public and `private[zio]` signatures, and what gets boxed?*

A cache also keeps its value alive. Do not cache anything that references a large or per-fiber object in a global `val`.

**Confirm.** JMH `-prof gc` for bytes per operation. `javap -c -p` for the `new` instructions and for signatures. A test that builds the effect and does not run it, for laziness. MiMa for compatibility.
**PRs.** [#9797](https://github.com/zio/zio/pull/9797), [#9571](https://github.com/zio/zio/pull/9571), [#9360](https://github.com/zio/zio/pull/9360), [#11832](https://github.com/zio/zio/pull/11832), [#10042](https://github.com/zio/zio/pull/10042).

### A2  No throw-away tuples in pattern matches

**Rule.** Do not build a tuple only to match on it. Match one value, then the other.

**Why.** `(a, b) match` creates a `Tuple2` that is dropped at once. The JIT may remove it, but this is not guaranteed.

**Before / after.** From [#8746](https://github.com/zio/zio/pull/8746) (`core/shared/src/main/scala/zio/FiberId.scala`, `combine`).

```scala
// before
(self, that) match {
// after
self match {
  case None =>
    that match {
      case None => None
      case _    => that
```

**Support.** 14 comments / 12 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** Nested matches repeat branches and are easy to get wrong. Check that every pair of cases is still covered, including order of precedence. Not worth it on a cold path. A tuple that is stored (a map entry, a queue element) is not throw-away: in [#10362](https://github.com/zio/zio/pull/10362) the tuple stayed because the alternative allocated as much.
**Confirm.** `javap -c -p` and look for `new scala/Tuple2`; JMH `-prof gc`.
**PRs.** [#8746](https://github.com/zio/zio/pull/8746), [#10362](https://github.com/zio/zio/pull/10362).

### A3  No `Option` or wrapper on hot internal paths

**Rule.** Inside ZIO, return `null` or the value itself from hot internal lookups instead of `Option`, a tuple or a one-field wrapper. Keep `Option` in the public API. Technique T03.

**Why.** Each `Some`, wrapper or result tuple is one object per call. A `.map`, `.fold` or `.whenZIO` on the way often adds another, or a run-loop step.

**Before / after.** From [#10067](https://github.com/zio/zio/pull/10067) (`core/shared/src/main/scala/zio/Chunk.scala`).

```scala
// before
toArrayOption.fold("Chunk()")(_.mkString("Chunk(", ",", ")"))
// after
toArrayOrNull match {
  case null  => "Chunk()"
  case array => array.mkString("Chunk(", ",", ")")
}
```

The same move for a parser, from [#9416](https://github.com/zio/zio/pull/9416): `Trace.parseOrNull` returns a `ParsedTrace` or `null` instead of `Option[(String, String, Int)]` (`core/shared/src/main/scala/zio/Trace.scala`).

**Support.** 27 comments / 20 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** `null` is ambiguous when `null` is itself a legal value: a review on [#9131](https://github.com/zio/zio/pull/9131) raised that a loop waiting for a non-null result never ends if the effect's value is `null`. Use a private sentinel object when values may be `null`. Never leak `null` through a public signature. A sealed wrapper replaced by an unchecked cast loses type safety. Safety question: *can the value legitimately be `null`?*
**Confirm.** JMH `-prof gc`; a test with a `null` value.
**PRs.** [#10067](https://github.com/zio/zio/pull/10067), [#9416](https://github.com/zio/zio/pull/9416), [#9131](https://github.com/zio/zio/pull/9131).

## When NOT to flag

- Cold paths: layer construction, one-time setup, error rendering, shutdown.
- A suspended effect returned directly by a public method. `ZIO.succeed` there is correct.
- `map.getOrElse(key, null)`: no `Option` is created (see `false-alarms.md`).
- Value classes outside generic code (see `false-alarms.md`).
- A tuple the data structure needs anyway.
