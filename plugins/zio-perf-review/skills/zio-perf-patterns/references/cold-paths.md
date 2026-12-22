# Cold paths: when the right answer is "leave it"

Stop the review from asking for optimizations that will not matter.

**Load this file when the diff** optimizes, or you are about to flag, code in: layer construction, start-up, error or defect handling, finalizers, `toString` / `debug` / pretty printing, `zio-test`, metric or service creation, or any method with few callers. Also load it when a change makes code longer or harder to read for a claimed gain.

A matching code shape is an estimate. It is a reason to check, not a finding.

Terms: a path is *hot* when it runs for every effect, element or fiber, and *cold* when it runs rarely compared with the work around it.

## Quick scan

- An allocation inside `case Exit.Failure`, `catchAllCause`, or `Cause` code: W1
- A change to `toString`, `debug`, pretty printing, or `zio-test` internals: W1
- A change inside `ZLayer` construction, finalizers or shutdown: W1
- One saved object next to `Queue`, `Promise`, `Semaphore` or a layer build: W2
- A new special case, duplicated code or a cast for a small gain: W3
- A removed check, `suspend`, or case that "cannot happen": W3
- A claimed gain with no caller on a hot path: decide hot or cold below

## How to decide hot or cold

1. Find the callers: `grep -rn "\.methodName\b" --include='*.scala' */*/src/main`. Also search for the name used without a dot. Follow internal callers one or two levels up.
2. Ask how often the innermost caller runs.

| Runs | Verdict |
|---|---|
| per effect, per run-loop step | hot |
| per element or per chunk of a stream | hot |
| per fiber (fork, exit) | hot |
| per stream start | cold |
| per layer build, per application start | cold |
| on an error path | cold |
| no internal caller | ask what user code calls it, and how often |

3. A public method with no internal caller is not cold by itself. State the guess as a guess.
4. Write the reason in the report: "cold: only reached when a service is missing".

## Rules

### W1  Cold path: leave it
**Rule.** Do not ask for, or accept added complexity for, an optimization on start-up, error paths, finalization, debug output or the test framework.
**Why.** The saving happens rarely, and the extra code is read and maintained always.
**Before / after.** fenced scala, from [#10362](https://github.com/zio/zio/pull/10362) (`core/shared/src/main/scala/zio/ZEnvironment.scala`): the branch for missing services was not optimized further, because it serves a rare edge case.
```scala
missing.foreach { tag =>
  if (newTags.exists(taggedIsSubtype(_, tag))) missing.remove(tag)
}
```
**Support.** 20 comments / 18 PRs (strong).
**Confidence.** judgement call.
**Era.** current.
**Risk.** A path that looks cold can be hot: interruption is frequent in `race` and timeouts, and some programs use errors for control flow. Safety question: did you find the callers, or assume them?
**Confirm.** grep for callers; a counter or a profile when in doubt.
**PRs.** [#10362](https://github.com/zio/zio/pull/10362), [#9853](https://github.com/zio/zio/pull/9853), [#9254](https://github.com/zio/zio/pull/9254), [#9020](https://github.com/zio/zio/pull/9020), [#8179](https://github.com/zio/zio/pull/8179), [#7966](https://github.com/zio/zio/pull/7966), [#1220](https://github.com/zio/zio/pull/1220)

### W2  A saving lost under a bigger cost
**Rule.** One allocation next to a queue, a promise or a layer build is usually not worth extra code. This is a judgement call, and reviewers disagree.
**Why.** The larger work on the same path dominates the time, so the saving may not be measurable.
**Before / after.** fenced scala, from [#2487](https://github.com/zio/zio/pull/2487) (`core/shared/src/main/scala/zio/ZIO.scala`): the parallel partition reuses `foreachPar` and `either`, and accepts the intermediate values.
```scala
ZIO.foreachPar(in)(f(_).either).map(ZIO.partitionMap(_)(ZIO.identityFn))
```
(The method is `partitionPar`; the code has changed since the merge, the shape remains.)
The other side: [#9383](https://github.com/zio/zio/pull/9383) removed wrapper effects and objects in `mergeAllWith`, which already uses queues and promises.
**Support.** 8 comments / 7 PRs (medium).
**Confidence.** judgement call.
**Era.** current.
**Risk.** Small costs add up on per-element and per-fiber paths. Safety question: is the "bigger cost" paid as often as the small one? If it is paid once per setup and the small one per element, this rule does not apply.
**Confirm.** JMH `-prof gc` on base and head. Do not raise above a nit without a number.
**PRs.** [#4811](https://github.com/zio/zio/pull/4811), [#2492](https://github.com/zio/zio/pull/2492), [#2487](https://github.com/zio/zio/pull/2487), [#346](https://github.com/zio/zio/pull/346), [#388](https://github.com/zio/zio/pull/388), [#4443](https://github.com/zio/zio/pull/4443)

### W3  Correctness and clarity over a small gain
**Rule.** Keep the correct or clearer code when the gain is small or not shown.
**Why.** A lost check, a lost `suspend` or a narrow special case costs more than a few nanoseconds saved.
**Before / after.** fenced scala, from [#10512](https://github.com/zio/zio/pull/10512) (`streams/shared/src/main/scala/zio/stream/ZStream.scala`): one extra `suspend` was kept so that exceptions reach the error channel without `try` / `catch` in the body.
```scala
ZIO.suspend { // is0.available can throw an IOException, so we need to use `suspend`
```
**Support.** 15 comments / 13 PRs (strong).
**Confidence.** judgement call.
**Era.** current.
**Risk.** Applied too widely, it blocks real gains on hot paths. Safety question: what behaviour would the faster version change?
**Confirm.** A test for the case the simpler code protects (throwing argument, concurrent call, edge input).
**PRs.** [#10512](https://github.com/zio/zio/pull/10512), [#9895](https://github.com/zio/zio/pull/9895), [#8955](https://github.com/zio/zio/pull/8955), [#8999](https://github.com/zio/zio/pull/8999), [#9081](https://github.com/zio/zio/pull/9081), [#10092](https://github.com/zio/zio/pull/10092)

## Why performance PRs were turned down

Use these when the same shape comes back. Link the PR and state the technical reason only. The reasons are summaries of the review threads.

**Gain too small, or hidden under a bigger cost**
- A special run-loop case for `sleep`: the sleep dominates, and it lost error handling links ([#388](https://github.com/zio/zio/pull/388)).
- Keeping chunks in `distributedWithDynamic`: reported in the thread as slower ([#4302](https://github.com/zio/zio/pull/4302)).
- Skipping a synchronized snapshot: doubtful that it saves anything ([#5384](https://github.com/zio/zio/pull/5384)).
- Removing an unused function from `Scope` state: no real gain, and it broke binary compatibility ([#7848](https://github.com/zio/zio/pull/7848)).
- A new `Cause` method to avoid an `Either` on the error path: no benchmark showed it mattered ([#9587](https://github.com/zio/zio/pull/9587)).
- A faster rare path (`interrupt`) that made the common one (`fail`) slower and the code harder ([#10092](https://github.com/zio/zio/pull/10092)).

**Too complex for what it gives**
- A `Semaphore` micro-optimization that was harder to read and solved no stated problem ([#8657](https://github.com/zio/zio/pull/8657)).
- New stream structure terms that ordinary combinators such as `take(1)` could defeat ([#2008](https://github.com/zio/zio/pull/2008)).

**Fixed the symptom, not the cause**
- A test-only replacement for a slow operator, leaving the reported `zio-test` code slow ([#8666](https://github.com/zio/zio/pull/8666)).
- Specializing `Cause#foldLeft` to stop boxing, when the caller (`isEmpty`) could be fixed directly ([#7958](https://github.com/zio/zio/pull/7958)).

## When NOT to flag

- Cold-path allocations, boxing, extra `map` steps or `lazy val`s: say "cold path, no benchmark needed".
- Readable code in layer, config, macro-support, pretty-printing and test-framework code.
- But do flag on cold paths: a behaviour change, memory kept alive, or an algorithm whose cost grows badly with input size.
- Do not use "cold" to wave through a change that also touches a hot caller.
