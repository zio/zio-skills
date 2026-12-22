# Boxing

Find primitive values that a change wraps in objects.

A pattern match is an estimate: finding one of these shapes in a diff is a reason to check, not a finding.

Load this file when the diff moves `Int`, `Long`, `Boolean`, `Double` or other primitives through generics, tuples, `Option`, `Numeric`, `foldLeft`, `Ref` / `FiberRef` or multi-argument functions, or changes `==` to `eq`.

Terms: *boxing* is wrapping a primitive in an object (`Int` in `java.lang.Integer`). *Specialization* (`@specialized`) makes the compiler emit extra variants of a generic method or class that take primitives directly.

## Quick scan

- `(Int, Long, ...)` returned or passed as a tuple: B1
- `Option[Int]`, `FiberRef[Option[Int]]`, `Ref[Long]` on a hot path: B1
- `foldLeft` with a primitive accumulator: B1
- `Numeric[A]` / `Ordering[A]` used with primitives: B1
- A primitive passed to a `Function3` or wider, or to a generic parameter typed `A`: B1
- `ArrayBuffer`, `toArray[Any]` or a generic builder over primitives: B1
- `==` replaced by `eq` on values of a type parameter: B1 risk

### B1  Avoid boxing numbers and booleans

**Rule.** On hot paths keep primitives unboxed: return a small class instead of a tuple of primitives, use a `while` loop instead of `foldLeft`, use specialized builders and arrays, and pass primitives only to specialized shapes. Technique T07.

**Why.** Each box is an object (values outside the JVM's small cache are new ones), plus an unbox on the way out.

**Before / after.** A class instead of a tuple, from [#9416](https://github.com/zio/zio/pull/9416) (`stacktracer/src/main/scala/zio/internal/stacktracer/ParsedTrace.scala`). Before, `unapply` returned `Option[(String, String, Int)]`, which boxes the `Int`.

```scala
private[zio] final case class ParsedTrace(
  location: String,
  file: String,
  line: Int
)
```

A loop instead of `foldLeft`, from [#9129](https://github.com/zio/zio/pull/9129) (`core/shared/src/main/scala/zio/Config.scala`).

```scala
// before (a revision inside the PR)
(0 until selfLength).foldLeft(isEqual) { (b, i) =>
// after
var i = 0
while (i < selfLength) {
```

Also in today's source: `String.valueOf(int)` for primitive cases in `test/shared/src/main/scala/zio/test/PrettyPrint.scala` ([#9900](https://github.com/zio/zio/pull/9900)); primitive-specific `Chunk` arrays ([#3576](https://github.com/zio/zio/pull/3576)).

**Support.** 29 comments / 18 PRs (strong).
**Confidence.** asserted for these examples. Some specialization claims in other threads were checked in bytecode (see `false-alarms.md`).
**Era.** current.
**Risk.** Three.

1. *`eq` is not `==` for boxed numbers.* [#8989](https://github.com/zio/zio/pull/8989) replaced `==` with `eq` for `FiberRef` values. Two equal boxed numbers can be different objects, so "unchanged" was missed. [#9100](https://github.com/zio/zio/pull/9100) fixed it with a helper (`core/shared/src/main/scala/zio/FiberRefs.scala`):

```scala
x match {
  case x0: java.lang.Number => BoxesRunTime.equalsNumObject(x0, y)
  case _                    => x eq y
}
```

Safety question: *was `==` replaced by `eq`, and can the type be a boxed primitive?* The helper does not cover `Char` or `Boolean` by value equality, so check which types can reach it.

2. *Specialized code loses its specialization silently.* If the inner type is inferred as `Any`, a `@specialized` method boxes. `FiberRefs.getOrDefault` casts before reading `value` for this reason.
3. *Binary compatibility.* Changing a signature or adding specialized overloads changes the emitted methods. [#10042](https://github.com/zio/zio/pull/10042) passed `RuntimeFlags` (an `Int`) to a `Function3`, which boxed it and broke compatibility; it was closed.

**Confirm.** `javap -c -p`: look for `BoxesRunTime.boxToInteger`, `Integer.valueOf`, `$adapted` methods, and `$mc...$sp` calls (specialized). JMH `-prof gc`. MiMa for signatures.
**PRs.** [#9416](https://github.com/zio/zio/pull/9416), [#9129](https://github.com/zio/zio/pull/9129), [#9900](https://github.com/zio/zio/pull/9900), [#3576](https://github.com/zio/zio/pull/3576), [#8989](https://github.com/zio/zio/pull/8989), [#9100](https://github.com/zio/zio/pull/9100), [#10042](https://github.com/zio/zio/pull/10042).

## When NOT to flag

- A boxed `Boolean`: `BoxesRunTime.boxToBoolean` returns the shared `Boolean.TRUE` or `Boolean.FALSE`, so it never allocates. The same holds for `Byte`, and for `Int`, `Short`, `Long` and `Char` values in the small cached range. The call still costs an indirection.
- "Add `@specialized`" as the fix when the value then passes through a tuple, an `Option` or `PartialFunction#applyOrElse`: those take references, so the box moves rather than disappears. Check the bytecode of the specialized method first.

- `Function0[Boolean]`, `Double => Unit` and value classes outside generic code (see `false-alarms.md`).
- Scala.js: a `Double` is a JavaScript number there, so it is not boxed (asserted in [#10709](https://github.com/zio/zio/pull/10709), not measured). The JVM build may still box.
- A value that is already boxed, for example an element of a generic `Iterable[A]`.
- Public generic APIs where the type parameter forces a box and no compatible alternative exists.
- Cold paths.
