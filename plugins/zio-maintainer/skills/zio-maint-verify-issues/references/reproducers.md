# Reproducers: patterns and traps

## Header

```scala
//> using scala 2.13.18
//> using dep dev.zio::zio:2.2.0
import zio._

object Repro extends ZIOAppDefault {
  // Issue: <what it says happens>. Expected: <what it asks for>.
  def run = for {
    exit <- ZIO.attempt("1".toInt).exit.timeout(10.seconds)
    _    <- Console.printLine(s"got $exit, expected Some(Success(1))")
  } yield ()
}
```

- Fixed versions, never `latest`: a control run changes exactly one line. Other libraries can move with it (zio-json brings its own ZIO): when the result could come from those, pin them too.
- A control on another Scala version as well → `<n>-control-<version>-scala2.13`.
- `Exit.fold` returns an effect. To print a result, match on `Exit.Success` and `Exit.Failure`.
- Two main objects in one file → add `//> using mainClass Repro`.
- Use the Scala version of the report when it matters (macros, `derives`, variance). The report names none and needs Scala 3 → the `scala3-library_3` version in the POM of the tested release; an older compiler cannot read a newer library. Otherwise the current 2.13.

## By kind of issue

| Issue | Program |
|---|---|
| wrong result | print the result and the expected value |
| hang, deadlock | run it with a time limit **and** a watchdog that prints a thread or fiber dump |
| race | many rounds on real threads; print how many rounds failed. Zero failures = `not-reproduced`, not `fixed` |
| missing feature or method | a program that uses it; the compile error is the evidence |
| code that should be rejected, or accepted | compile it; in ZIO Test, `typeCheck` |
| test framework, runner, report format | a spec run through scala-cli; sbt behaviour needs a small sbt project (rules §7) |
| docs page, link, missing module or version | `check.sh` with `curl`, Maven Central or `gh api`; print the line that proves it |
| behaviour of the build or a workflow | `check.sh` that greps the source at a named commit: the default branch, because no release carries it. Control: the parent of the commit that changed it |
| speed | one run is an observation, not a benchmark: say so; `decide` unless there is JMH evidence |

## Traps that gave a wrong verdict

| What it looked like | What it was | Do |
|---|---|---|
| `None`, so "no elements" | the time limit had fired | give the time limit its own printed text |
| "class not found" or another error that makes no sense | the dependency was built with a newer Scala than the program (TASTy version) | read the whole compiler output; never run scala-cli with `-q` |
| Ctrl-C "does nothing" | background jobs ignore SIGINT and the JVM inherits that | use `V run`; it restores the default |
| the watchdog printed nothing | it lived in the object whose initializer was blocked | put it in another object, start it first |
| fixed, no control run | the program never tested the issue | control run on the version of the report |
| the whole batch ran as one name | zsh does not split an unquoted variable | pass names one by one, or use bash arrays |
| 0 results from `gh api ...?a=b` | zsh expanded `?` | quote the URL |
| works on JVM, reported for JS or Native | another platform | `//> using platform js` or `native`; the toolchain is missing or too old → not verified, say so |

## What the output does not prove

- One platform, one Scala version and one JDK were run. Name them in the report.
- A timing on a shared machine is not a number to publish.
- An issue whose cause you only read in the source → say "read in the source, not run" in `evidence`.
