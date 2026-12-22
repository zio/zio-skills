---
name: zio-perf-inspect
description: >
  Use when a zio/zio performance finding depends on what the compiler or JVM really does: "this
  boxes", "this allocates a closure", "this lazy val costs a field", "the JIT inlines this", "the
  object got bigger", "this match is a type switch". Looks below Scala source with javap, JOL,
  JIT logs and JFR to turn an estimate into a fact, or kill it.
allowed-tools: Read, Glob, Grep, Bash, Write
---

# zio-perf-inspect

Source = guess. Bytecode = what compiler wrote. JIT log / `-prof gc` = what runs. Use lowest tool that answers.

## Pick tool

| Question | Tool | Answers | Does not answer |
|---|---|---|---|
| Boxes? closure? captured `var`? tuple? `lazy val` shape? `for` desugaring? | `scripts/bytecode-diff.sh` (`javap -c -p`) | what compiler emitted, per Scala version | whether JIT removes it |
| Object size, field layout, padding | JOL | bytes per instance | total heap in real app |
| Allocated at run time? | JMH `-prof gc` → `zio-perf-measure` | B/op after JIT | which object |
| Inlined? call site mono/bi/megamorphic? | `-XX:+PrintInlining` | inline decisions | speed |
| Where time/allocation goes in real run | JFR | hot methods, allocation sites | micro differences < 5% |
| Race in lock-free code | jcstress (`sbt-jcstress` in build) | observed interleavings | absence of bugs |

Absent here unless installed: async-profiler, `perf`, hsdis (no assembly view). Say so in "Could not verify"; do not guess.

## Bytecode

```bash
# model: cut changed method into two small files
scripts/bytecode-diff.sh [--scala 3.3.9] [--opt] [--method name] before.scala after.scala
# real classes from two builds
scripts/bytecode-diff.sh --classes <base>/core/jvm/target/scala-2.13/classes <head>/... 'zio.Queue$Strategy'
```

Read counts table first: `new`, `box`, `invokedynamic`, `captured var`, `fields`.

- `invokedynamic` with captured args in descriptor `(L...;)` = allocates per call. `()` = cached, free.
- `scala/runtime/IntRef`, `ObjectRef` = local `var` captured by closure → heap object.
- `BoxesRunTime.boxToInteger` etc. = boxing in bytecode. Small ints/booleans come from cache: no allocation.
- `lazy val` Scala 2: field + `bitmap$` field + `$lzycompute` with `synchronized`. Scala 3: other scheme (CAS through `scala.runtime.LazyVals`, no monitor). Check both.
- Model ≠ real file. Optimizer (`--opt`, `CI_RELEASE_MODE=1`) changes result. Finding on model → say "model".
- Run on 2.13 **and** 3 when claim is about both. `@inline`, `@specialized`, `private[this]` differ or do nothing on 3.

## Object layout (JOL)

```bash
scripts/object-layout.sh '<classes-or-jar>:<scala-library.jar>' 'zio.Promise' 'zio.internal.OneShot'
```

Run on base build and on head build; diff output.

- Size claim → three modes, name each in report: default · `JOL_JAVA_OPTS=-XX:+UseCompactObjectHeaders` (JDK 25+) · `JOL_JAVA_OPTS=-XX:-UseCompressedOops`. Saving in one mode can be 0 in another (freed bytes → padding).

- Classpath must hold class + what it loads: zio classes or jar, `scala-library`, for Scala 3 also `scala3-library`.
- Anonymous or nested class: find real name first, `ls <classes>/zio/internal | grep 'ZScheduler\$'` (workers are `ZScheduler$$anon$N`).
- Script gives one object's layout. Retained size of whole structure (object + all it references) → JOL `GraphLayout.parseInstance(obj).totalSize()` in small scratch program on a built instance; state how instance was filled.

- Compare base vs head instance size. Sizes step by 8 B. Removing one `int` may free 0 B; adding one ref may cost 8.
- State JVM flags: compressed oops on/off, JDK version (compact headers change sizes).
- Multiply by live instances only with stated count, marked [estimate].

## JIT

```bash
java -XX:+UnlockDiagnosticVMOptions -XX:+PrintInlining -XX:+PrintCompilation -jar benchmarks.jar '<regex>' -f 1 -wi 5 -i 3 \
  -jvmArgsAppend '-XX:+UnlockDiagnosticVMOptions -XX:+PrintInlining' -o jit.txt
grep -n 'methodName' jit.txt
```

- `inline (hot)` good. `too big`, `callee is too large`, `hot method too big` = method over size budget (325 bytecodes hot, 35 trivial). Fix = split cold part out, not hand-inline.
- `not inlineable`, `no static binding`, `virtual call` = megamorphic site.
- Benchmark sees one subclass → monomorphic → inlines. Prod sees three → does not. Check benchmark variety before trusting.
- Type test against interface (secondary supertype) slow under contention before JDK 23. Prefer class or tag check on hot path.

## JFR (whole-program look)

```bash
java -XX:StartFlightRecording=filename=run.jfr,settings=profile -jar benchmarks.jar '<regex>' -f 0 -wi 3 -i 5
jfr print --events jdk.ObjectAllocationSample run.jfr | grep -A6 objectClass | head -80
jfr summary run.jfr
```

`-f 0` only for profiling, never for numbers.

## Output to report

Per check: command · Scala/JDK version · model or real class · what seen · mark **[fact]** with scope ("bytecode, 2.13.18, no optimizer").

## Must not

- Call bytecode allocation run-time allocation.
- Generalize one Scala version to others.
- Paste > 30 lines of javap; cut to changed instructions.
