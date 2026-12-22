# JIT friendliness

Purpose: keep hot code in a shape that the JIT (the JVM's just-in-time compiler, which turns hot bytecode into machine code and decides what to inline) can optimize.

Load this file when the diff changes the type of a field or return value on a hot path, adds a subclass or override, edits a `match` in a hot loop, adds `new Trait { ... }`, or reads `length` or a field inside a loop.

A pattern match is an estimate: finding one of these shapes is a reason to check, not a finding.

Terms: *hot path* is code that runs per effect, element or fiber. *Interface call* (`invokeinterface`) is a method call through a trait, resolved at run time. *Megamorphic* is a call site that sees too many implementing classes for the JIT to inline it.

## Quick scan

- `.nonEmpty` on a `Chunk` in a hot path: J3
- A field or `def` typed as an interface when one concrete class is always used: J3, T08
- A stored field replaced by a method that subclasses override (to save the field): J3, benchmark with several receiver types
- `case None =>`, `case Empty =>` or a case-object match in a hot `match`: J5
- `isInstanceOf[SomeTrait]` on a class that also extends another class: J5
- `while (i < x.length)` or repeated reads of one field: J6
- `new SomeTrait[...] { ... }` in library code: O1
- A longer method or new special-case branch in a run loop: T09
- Reordered `case` clauses claimed as a speed-up: T10

### J3  Avoid interface and many-target calls
**Rule.** Type hot fields and calls as the concrete class, and prefer `final` methods. On `Chunk`, write `!c.isEmpty`, not `c.nonEmpty`.
**Why.** An interface call is harder to inline, and a megamorphic one is not inlined. `Chunk#isEmpty` is `final` on `Chunk`; `nonEmpty` comes from a collection trait.
**Before / after.** From #9770 (`core/shared/src/main/scala/zio/Queue.scala`):
```scala
if (as.nonEmpty) {   // before
if (!as.isEmpty) {   // after
```
From #9404 (`core/jvm-native/src/main/scala/zio/ClockPlatformSpecific.scala`), so later `schedule` calls are not interface calls:
```scala
private[this] def makeService(): ScheduledExecutorService = {     // before
private[this] def makeService(): ScheduledThreadPoolExecutor = {  // after
```
**Support.** 14 comments / 11 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** Narrowing or hiding a type that is visible outside can break binary compatibility (see T08). Adding overrides to widely used collection types was suspected, not shown, to make other dispatches slower (#9868). Safety question: compatibility.
**Field read turned into an overridden method.** Dropping a stored field and returning the value from a method that each subclass overrides saves memory (M1 in `footprint.md`), but the read becomes a call whose target depends on the receiver's class. The JIT inlines such a call when the call site has seen one or two classes; with three or more it makes a real virtual call. A benchmark that only ever uses one subclass cannot show this. Ask for, or run, the same benchmark with 1, 2, 3 and many receiver types at the same call site. In #11821 (open when this was written) the one-type benchmark showed only gains; a run mixing nine chunk classes at one `++` call site was about 20 to 25 percent slower than base, and a run with two classes showed no difference (timed on a loaded machine: direction clear, figures approximate).
**Confirm.** `javap -c -p` (look for `invokeinterface` against `invokevirtual`), then JMH if a speed gain is claimed. For an overridden method that replaced a field: JMH with 1, 2, 3 and many receiver types.
**PRs.** [#9770](https://github.com/zio/zio/pull/9770), [#9868](https://github.com/zio/zio/pull/9868), [#9404](https://github.com/zio/zio/pull/9404), [#9848](https://github.com/zio/zio/pull/9848)

### J5  Cheap checks in matches
**Rule.** For the last case of a two-way match, use `case _` rather than `case None`. To match a case object, use a singleton-type pattern (`case _: Empty.type`) rather than `case Empty`. Check the JDK version before adding a type test against a trait.
**Why.** `case Empty` calls `equals`, which can be costly when the class overrides it. `case _: Empty.type` compiles to a reference comparison (`if_acmpne`, the same as `eq`), not to `instanceof` and not to `equals` (seen with `javap` on Scala 2.12, 2.13 and 3.3). Without a wildcard, the compiler still adds a failure branch, which grows the method. On JDKs before 23, a type test against a trait that is a *secondary supertype* (not on the superclass chain) scaled badly across threads, so the JDK version is part of the finding.
**Before / after.** Suggested in review and adopted in #9853 (`core/shared/src/main/scala/zio/Cause.scala`):
```scala
case Empty =>          // before: equals
case (_: Empty.type)   // after: reference comparison
```
As merged in #10371 (`core/shared/src/main/scala/zio/internal/FiberRuntime.scala`):
```scala
case FiberMessage.YieldNow =>   // before
case _ =>                       // after
```
#7396 made the same type-test change in `Chunk.scala`; that code has since changed.
**Support.** 10 comments / 8 PRs (medium).
**Confidence.** asserted.
**Era.** current. The trait type-test point applies to JDK 22 and older only.
**Risk.** A wildcard removes the compiler's exhaustiveness warning: a new subtype falls into it silently. Changing a class hierarchy to save a wrapper object can add a secondary-supertype test (kept as is in #9372).
**Confirm.** `javap -c -p` (a call to `equals` against `if_acmpne` or `instanceof`), JMH with several threads for type tests.
**PRs.** [#9853](https://github.com/zio/zio/pull/9853), [#10371](https://github.com/zio/zio/pull/10371), [#7396](https://github.com/zio/zio/pull/7396), [#9372](https://github.com/zio/zio/pull/9372), [#10082](https://github.com/zio/zio/pull/10082)

For `x == null` checks see `false-alarms.md`. Do not flag them from this rule.

### J6  Keep repeated reads in a local value
**Rule.** In a loop, copy a field or `length` that is read repeatedly into a local `val`.
**Why.** A `val` that is not `private[this]` is read through a method call on each access. The JIT may already remove that cost.
**Before / after.** From #9129 (`core/shared/src/main/scala/zio/Config.scala`):
```scala
val selfLength = self.raw.length
var i          = 0
while (i < selfLength) {
```
**Support.** 6 comments / 6 PRs (medium).
**Confidence.** asserted, never measured.
**Era.** check first (old runtime): most support is from 2018-2021. Check that the read is not already a `private[this]` field or a plain array length, and that the loop is hot.
**Risk.** The local goes stale if the loop, or another thread, changes the field.
**Confirm.** `javap -c -p`, then JMH. Without a number, report as a nit.
**PRs.** [#9129](https://github.com/zio/zio/pull/9129), [#1825](https://github.com/zio/zio/pull/1825), [#5554](https://github.com/zio/zio/pull/5554), [#374](https://github.com/zio/zio/pull/374)

### O1  Keep code profileable
**Rule.** Prefer a named class to an anonymous one for library types that show up on hot paths.
**Why.** Profiles and stack traces show generated names for anonymous classes, which are hard to read. This is about diagnosis, not speed.
**Before / after.** From #9763 (`core/shared/src/main/scala/zio/Queue.scala`):
```scala
): Queue[A] = new Queue[A] {                       // before
private final class QueueImpl[A](                  // after
```
**Support.** 2 comments / 1 PR (weak).
**Confidence.** judgement call.
**Era.** current.
**Risk.** A new class that is public or package-visible becomes part of binary compatibility.
**Confirm.** Read a profile or stack trace.
**PRs.** [#8779](https://github.com/zio/zio/pull/8779), [#9763](https://github.com/zio/zio/pull/9763)

## Techniques

Support here is "PRs using the technique / merged".

### T08  Concrete, final or private types
**Rule.** Making a type concrete, or a member `final` or `private`, can let the JIT see the target. Check visibility first.
**Why.** Fewer virtual and interface calls on hot paths.
**Before / after.** See the #9404 example under J3.
**Support.** 22 PRs / 17 merged (strong).
**Confidence.** asserted. Gains in PR bodies are author claims.
**Era.** current.
**Risk.** Binary incompatibility. #8660 narrowed a type and was undone by #8773 and #8777. Safety question: compatibility, including other zio libraries.
**Confirm.** MiMa (`sbt mimaChecks`), `javap -c -p`.
**PRs.** [#9033](https://github.com/zio/zio/pull/9033), [#8671](https://github.com/zio/zio/pull/8671), [#8660](https://github.com/zio/zio/pull/8660), [#8773](https://github.com/zio/zio/pull/8773)

### T09  Smaller method or fewer branches
**Rule.** In very hot methods, remove cases that cannot happen and move rare work out, so the method stays small enough to compile well.
**Why.** The JIT limits inlining by bytecode size, and each branch adds bytes.
**Before / after.** As merged in #10371 (`FiberRuntime.scala`): a guarded case plus a catch-all became one case.
```scala
case update =>
  val updateFlags = update.asInstanceOf[ZIO.UpdateRuntimeFlags]
  if (!ignoreFlagsUpdate(updateFlags.update, stackIndex)) {
```
**Support.** 26 PRs / 21 merged (strong).
**Confidence.** judgement call.
**Era.** current.
**Risk.** An unchecked cast and a catch-all weaken match safety, and code gets harder to read.
**Confirm.** `javap -c -p` for bytecode size, `-XX:+PrintInlining`, JMH.
**PRs.** [#10371](https://github.com/zio/zio/pull/10371), [#7396](https://github.com/zio/zio/pull/7396), [#8800](https://github.com/zio/zio/pull/8800)

### T10  Reorder cases by frequency
**Rule.** Put the most frequent type tests first. Accept it as a speed-up only with numbers.
**Why.** Type tests in a `match` run in order. A `@switch` on constants compiles to a jump table, so order does not matter there.
**Before / after.** From #8775 (`streams/shared/src/main/scala/zio/stream/internal/ChannelExecutor.scala`): `Bridge` was first, now these lead:
```scala
case ZChannel.Fold(value, k) =>
case ZChannel.Emit(out) =>
case ZChannel.SucceedNow(terminal) =>
```
**Support.** 6 PRs / 5 merged (medium).
**Confidence.** asserted.
**Era.** current.
**Risk.** The gain depends on the JVM and is hard to prove. Overlapping patterns change behaviour when reordered.
**Confirm.** JMH on more than one JDK.
**PRs.** [#8775](https://github.com/zio/zio/pull/8775), [#9900](https://github.com/zio/zio/pull/9900)

## When NOT to flag

- Cold paths: construction, configuration, layer building, error reporting.
- `x == null` checks and small methods the JIT inlines anyway (see `false-alarms.md`).
- Interface calls on a type the caller chooses, such as a user-supplied `Iterable`.
- A missing local copy (J6) or case order (T10) with no measurement: at most a nit.
- `nonEmpty` on types that override it (`Cause` defines its own `final def nonEmpty`).
