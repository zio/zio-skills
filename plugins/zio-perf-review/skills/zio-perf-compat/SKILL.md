---
name: zio-perf-compat
description: >
  Use when a zio/zio performance change alters a signature, visibility, class shape, by-name
  parameter, default value, annotation (@inline, @specialized, inline, private[this]), or uses a
  standard-library method that may not exist on Scala 2.12, Scala.js or Scala Native. Checks that
  an optimization is allowed: binary compatibility (MiMa), every Scala version and platform the
  build targets, compile time, and changed defaults.
allowed-tools: Read, Glob, Grep, Bash
---

# zio-perf-compat

Fast but not shippable = not done. Four gates. Any fail → finding.

Build targets today (check `project/BuildHelper.scala`, values drift): Scala 2.12.21, 2.13.18, 3.3.9 · JVM, JS, Native · JDK release 11.

## Gate 1: binary compatibility

Public or `protected` member, or anything not under MiMa exclusion, changed shape → break. Speed never buys a break (#7848, #10042).

Breaks often hidden inside optimizations:

| Change | Why it breaks |
|---|---|
| `=> A` ↔ `A` parameter | different erased signature (#9061 kept `Int` for this) |
| `def` → `val`, `val` → `def`, `lazy val` ↔ `val` on non-private member | accessor / field shape |
| `inline def`, `inline val` (Scala 3) replacing normal member | method vanishes from class file; Scala 3 only (#9047) |
| Added `@specialized` | new public `$mc..$sp` methods; removing later = break (#7958) |
| Class → `final`, sealed hierarchy reshaped, case class field added | subclassing, `copy`, `unapply` |
| Parameter added with default | new method signature; old one gone |
| `private[zio]` member changed | not public, but sibling libraries call it → ecosystem break (#9569). `zio-profiling` matches on effect nodes (#8866) |
| Type param or result type narrowed/widened | bridge methods differ |

Check:

```bash
grep -n 'exclude\[' project/MimaSettings.scala        # what is already exempt: zio.internal.*, zio.stream.internal*, ...
sbt -J-Xmx3g mimaChecks                               # CI runs exactly this; ≥ 4 GB free, one sbt
```

- PR adds line to `MimaSettings.scala` → finding unless symbol truly unreachable by users. Ask why.
- No sbt → reason from table, mark [estimate], say "MiMa not run". Partial check without sbt: compile changed file against published jar (`scala-cli compile --dep dev.zio::zio:<v>`), then `javap -p` old and new class, diff member lists. `scala-cli compile` takes no `-J` ("Unrecognized argument: -J"; `run` only) → use `--server=false`, no heap flag.
- Prefer: new `private` member + old one kept and forwarding.

## Gate 2: every Scala version

Same source, different bytecode. Claim proven on one version ≠ proven.

| Construct | 2.12 / 2.13 | 3 |
|---|---|---|
| `@inline` | needs optimizer flags (release build only) | no effect (#9393, #10058) |
| `@specialized` | generates variants | ignored |
| `private` field | accessor method generated | plain field |
| `private[this]` field | plain field | same as `private` (#9762, #9081) |
| `given` without params / `implicit lazy val` | n/a / lazy | lazy: extra bytecode + init check → prefer `implicit val` (#9281, #8905) |
| `final val X = 1` (no type ascription) | constant-folded at use | folded | 
| `final val X: Int = 1` | **not** folded (#8093) | not folded |
| `lazy val` | field + bitmap + monitor | CAS scheme |

Standard library gaps, 2.12: no `knownSize`, `sizeCompare`, `LazyList`, `scala.jdk.CollectionConverters` without compat lib (#8718, #9773); `Map#transform` returns new instance even when unchanged (#8745). Grep diff for these.

Version-specific fix → `scala-2/` and `scala-3/` source dirs, not runtime check.

Check: `sbt "++2.12.21; coreJVM/compile" "++3.3.9; coreJVM/compile"`. No sbt → `scala-cli compile -S <v> --dep dev.zio::zio:<v>` on changed file for each version, or `zio-perf-inspect` `bytecode-diff.sh --scala <v>` on model; say which.

## Gate 3: every platform

- JS, Native: single thread (JS) → no parallel speed-up; a blocking wait or spin loop never ends. Loop without yield starves everything.
- `core/jvm`, `core/js`, `core/native`, `core/jvm-native`, `core/js-native`: change in one → siblings need same or deliberate difference.
- Never slow JVM path to help other platform, or reverse (#9117). Split by platform dir.
- JDK API newer than 11 → not allowed in shared code.
- Boxing differs on JS (`Double` unboxed there). JVM numbers do not transfer.

## Gate 4: compile time and defaults

- Macro, `inline`, implicit search change → user compile time. Ask for before/after on large layer graph or derivation.
- Changed default (buffer size, parallelism, executor, chunk size) = behaviour change for every user. Needs own justification + release note, not buried in perf PR (#9061).
- New public API added only to make internal path faster → question it; public surface is forever.

## Report

Row per gate: pass / fail / not checked + how. "Not checked" allowed; silent skip not.

## Must not

- Wave through `private[zio]` change without grep of sibling repos' usage (at least say not checked).
- Trust Scala 2 bytecode for Scala 3 claim.
- Run sbt under 4 GB free.
