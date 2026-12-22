# False alarms: costs that are not there

Stop a reviewer from flagging code that does not cost what it seems to.

A pattern match is an estimate: finding one of these shapes in a diff is a reason to check, not a finding. The same holds here: an entry below covers the exact shape it names, not its neighbours.

Load this file when you are about to flag boxing, an `Option`, a small method call, a `null` comparison or a value class.

Terms: *specialized* means the compiler emits a variant that takes the primitive without boxing. The *JIT* is the JVM's run-time compiler. *Inlining* copies a method body into its caller.

## Quick scan

- "This by-name or `() => Boolean` boxes": B2-a
- "This `Double => Unit` boxes": B2-b
- "This value class allocates": B2-c
- "This `getOrElse` allocates an `Option`": HashMap entry
- "Use `eq null`, `== null` is slow": J5
- "Inline this small method" or "do not trust a one-line helper": J4

### B2-a  `() => Boolean` and by-name `Boolean`

**Suspected cost.** Calling the function boxes the `Boolean`.
**Why it is not there.** `Function0` is specialized on its result for all primitives. The call compiles to `apply$mcZ$sp()`, which returns a primitive.
**How established.** Bytecode (decompiled) in [#10404](https://github.com/zio/zio/pull/10404). The `@specialized(Specializable.Primitives)` annotation on `Function0` is in the Scala 2.13 library source.
**Limits.** The function object itself may still be allocated (see `closures.md`). A `Boolean` passed as a type parameter `A` elsewhere still boxes.
**PR.** [#10404](https://github.com/zio/zio/pull/10404).

### B2-b  `Double => Unit`

**Suspected cost.** A lambda taking a `Double` boxes each argument.
**Why it is not there.** `Function1` is specialized for arguments `Int`, `Long`, `Float`, `Double` and for results `Unit`, `Boolean`, `Int`, `Float`, `Long`, `Double`.
**How established.** Asserted in review on [#10709](https://github.com/zio/zio/pull/10709) (closed unmerged); the argument and result lists match `Function1` and `Specializable` in the Scala 2.13 library source.
**Limits.** `Boolean`, `Short`, `Byte` and `Char` *arguments* are not in the list, so they box. A tuple argument is a reference: `((Double, Instant)) => Unit` is not specialized. `Function3` and wider are not specialized ([#10042](https://github.com/zio/zio/pull/10042)).
**PR.** [#10709](https://github.com/zio/zio/pull/10709).

### B2-c  Value classes outside generic code

**Suspected cost.** An `extends AnyVal` wrapper allocates.
**Why it is not there.** In non-generic code the compiler passes the wrapped value itself.
**How established.** Asserted in review on [#9945](https://github.com/zio/zio/pull/9945), not measured.
**Limits.** It does allocate when used as a type argument, stored in a generic collection or array, or matched as a supertype. In the same thread, a method of the class forced a tuple at each call. Check the call sites, not only the class.
**PR.** [#9945](https://github.com/zio/zio/pull/9945).

**B2 support.** 6 comments / 4 PRs (weak). Era: current.

### HashMap: `getOrElse` on an immutable map

**Suspected cost.** `getOrElse` builds an `Option` and then unwraps it.
**Why it is not there.** `immutable.HashMap` overrides `getOrElse` and walks its nodes directly; the small immutable maps (`Map1` to `Map4`) override it too. No `Option` is created. The only possible cost is the by-name `default`: a function object when the default expression captures a local value. A constant such as `null` captures nothing.
**How established.** Reported as benchmarked in [#8745](https://github.com/zio/zio/pull/8745) (the thread compares it with `get`); the overrides without `Option` are visible in the Scala 2.13 library source (and for `HashMap` in 2.12).
**Limits.** This covers the default immutable maps, which `FiberRefs` uses. Check other `Map` types separately: the base-trait `getOrElse` in `scala.collection.Map` goes through `get`, which returns an `Option`. `map.get(k).fold(...)` does create the `Option` on a hit.
**PR.** [#8745](https://github.com/zio/zio/pull/8745).

### `getOrElseUpdate(key, thunk())` with a stored thunk

**Suspected cost.** The by-name second argument creates a closure on each call.
**Why it is not there.** When the argument is a call of a stored `() => A` value, the compiler passes that value as the thunk.
**How established.** Decompiled code, reported in [#9081](https://github.com/zio/zio/pull/9081).
**Limits.** Only for that shape. `getOrElseUpdate(k, Entry(self))` builds a closure.
**PR.** [#9081](https://github.com/zio/zio/pull/9081).

### J5  `x == null` is a reference comparison

**Suspected cost.** `== null` or `!= null` calls `equals`.
**Why it is not there.** When one side is the literal `null`, Scala emits the same reference test as `eq null` / `ne null`.
**How established.** Bytecode (decompiled) shown in [#10248](https://github.com/zio/zio/pull/10248). Older comments in [#8093](https://github.com/zio/zio/pull/8093) advise `eq null` as faster; the later decompilation contradicts them.
**Limits.** Only the literal `null`. `a == b` between two references still calls `equals`, which can be expensive for structural types. Asking to change `== null` to `eq null` is style, not performance.
**Support.** J5 as a whole: 10 comments / 8 PRs (medium). Era: current. Its other parts (cheap type tests) are real costs, not false alarms.
**PR.** [#10248](https://github.com/zio/zio/pull/10248).

### J4  Small methods and manual inlining (judgement call)

**Suspected cost.** A one-line helper or extra method call is slow, so it should be inlined by hand or special-cased.
**Why it is usually not there.** The JIT inlines small methods. Extra special cases add branches and size, and can make the caller harder to compile and maintain.
**How established.** Judgement call. Asserted in review, not measured, and reviewers disagreed: in [#9388](https://github.com/zio/zio/pull/9388) one view was that a tiny body will be inlined, the other that the lowest level of ZIO should not rely on the JIT. In [#11197](https://github.com/zio/zio/pull/11197) the preference was for less specialization.
**Where it can hurt.** Forced inlining is not free: inside `ZEnvironment.hashCode`, the `productHash` call keeps a `@noinline` annotation added in [#10363](https://github.com/zio/zio/pull/10363) (`core/shared/src/main/scala/zio/ZEnvironment.scala`).
**What to do.** Do not flag a small method call on its own. If a PR adds or removes manual inlining for speed, ask for a JMH run; do not argue it from reading the code.
**Support.** 8 comments / 6 PRs (medium). Era: current.
**PRs.** [#9388](https://github.com/zio/zio/pull/9388), [#11197](https://github.com/zio/zio/pull/11197), [#10212](https://github.com/zio/zio/pull/10212), [#10363](https://github.com/zio/zio/pull/10363).

## When NOT to flag

- Any shape listed above, inside the limits given.
- But do flag these neighbours: `Boolean` arguments to `Function1`, tuple arguments, `Function3` with primitives, value classes in generic containers, `get(k).fold` on hot paths.
- When unsure, check with `javap -c -p` (look for `boxTo`, `new`, `$sp`) or JMH `-prof gc` before writing a comment.
