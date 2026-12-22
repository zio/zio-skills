# Streams, Chunk and STM

Check that stream code stays chunked, `Chunk` subtypes stay consistent, and transactions stay small.

**Load this file when the diff** touches `ZStream`, `ZChannel`, `ZPipeline`, `ZSink`, `Chunk.scala`, or `zio/stm`; or uses `mapZIO`, `rechunk`, `Chunk.single`, `toPull`, `flattenChunks`, or new `ZSTM` / `TRef` / `TMap` operations.

A matching code shape is an estimate. It is a reason to check, not a finding.

Terms: a *chunk* is a batch of elements (`Chunk[A]`) moved as one value. The *run loop* is the interpreter that executes effects one step at a time. *Operator fusion* is merging two operators, or removing one that does nothing, so there are fewer layers. The STM *journal* records, for each `TRef` a transaction touches, the value first read and the new value.

## Quick scan

- `mapZIO`, `ZStream.fromZIO` or `Chunk.single` inside a library operator: S1
- An operator that reads a chunk and writes its elements one by one: S1
- `.rechunk(1)` or a per-element `uncons` loop: S1
- A new `class ... extends Chunk` or `extends Arr`: S2
- An override in one `Chunk` subtype but not in its siblings: S2
- `map`, `drop`, `take`, `slice` or `++` on a specialized chunk: S2
- `flatMap` chains over many `TRef`s inside one transaction: T1
- `toList` followed by `Chunk.fromIterable` inside `ZSTM`: T1
- A new stream layer around an identity or no-op step: fusion (see Techniques)

## Rules

### S1  Keep chunking
**Rule.** Do not fall to one element per run-loop step unless correctness needs it.
**Why.** Per-element processing costs channel and run-loop steps and a small chunk for every element, instead of once per batch.
**Before / after.** fenced scala, from [#8558](https://github.com/zio/zio/pull/8558) (`streams/shared/src/main/scala/zio/stream/ZStream.scala`).
```scala
// before
xs.mapZIO(ZIO.fromEither(_))
// after
val mapped = in.collectWhile { case Right(o) => o }
if (mapped.size == in.size) ZChannel.write(mapped) *> loop
```
Counter-case: `ZStream#mapZIO` itself emits `Chunk.single` per element on purpose. Keeping chunks there would hold back the first result until the whole chunk is processed, so [#7439](https://github.com/zio/zio/pull/7439) was not merged. Users who accept weaker ordering of effects have `mapZIOChunked` ([#9697](https://github.com/zio/zio/pull/9697)).
**Support.** 13 comments / 13 PRs (strong).
**Confidence.** asserted.
**Era.** current.
**Risk.** Chunking an effectful operator delays earlier elements, changes the interleaving of effects, and can change what is emitted before an error. Safety question: are emission time, effect order and error position the same?
**Confirm.** A test with input rechunked to several sizes, a slow or never-ending element, and a failure mid-chunk; JMH on chunk size 1 and large.
**PRs.** [#8558](https://github.com/zio/zio/pull/8558), [#9757](https://github.com/zio/zio/pull/9757), [#9697](https://github.com/zio/zio/pull/9697), [#9383](https://github.com/zio/zio/pull/9383), [#7439](https://github.com/zio/zio/pull/7439)

### S2  Specialized chunks stay specialized and simple
**Rule.** A `Chunk` subtype overrides the hot operations so it does not turn into a generic chunk. Each new subtype is a case that every method must handle, so add one only when it pays.
**Why.** Falling back to a generic path boxes primitives or materializes an array. Deep `Concat` trees cost indirection on each access.
**Before / after.** fenced scala, from [#8427](https://github.com/zio/zio/pull/8427) (`core/shared/src/main/scala/zio/Chunk.scala`): the subtypes that wrap another chunk report their depth, so deep chunks are materialized.
```scala
override val depth: Int =
  start.depth + 1
```
Today `Chunk.scala` has these subtypes: the `Arr` family (`AnyRefArray` and one array class per primitive), `AppendN`, `PrependN`, `Update`, `Concat`, `Singleton`, `Slice`, `VectorChunk`, the `BitChunk` family, `ChunkPackedBoolean` and `Empty`.
**Support.** 17 comments / 13 PRs (strong).
**Confidence.** asserted; mixed.
**Era.** check first (old runtime): most comments date from 2020 and 2021. Check the current class hierarchy and whether the method is already overridden or inherited.
**Risk.** A subtype that misses an override gives wrong indices or silently loses its specialization. Safety question: does the new path agree with the generic one on empty, size one, offset and nested input?
**Confirm.** A differential test against `List` on random operation sequences; `javap -c -p` for boxing; JMH.
**PRs.** [#3318](https://github.com/zio/zio/pull/3318), [#3376](https://github.com/zio/zio/pull/3376), [#5943](https://github.com/zio/zio/pull/5943), [#7941](https://github.com/zio/zio/pull/7941), [#8427](https://github.com/zio/zio/pull/8427)

### T1  Do less inside a transaction
**Rule.** Use as few STM operations and journal entries as the semantics allow. Prefer one operation that works on the journal to a chain of `flatMap`s, and avoid building throw-away collections.
**Why.** Each step is one more closure to run. Each touched `TRef` is a journal entry that commit must check and lock (`Journal` in `core/shared/src/main/scala/zio/stm/ZSTM.scala`). On conflict the whole transaction runs again.
**Before / after.** fenced scala, from [#3382](https://github.com/zio/zio/pull/3382) (`core/shared/src/main/scala/zio/stm/TMap.scala`).
```scala
// before
tBuckets.get.flatMap { buckets =>
  buckets.toList.flatMap { data => ... } }
// after
ZSTM.Effect { (journal, _, _) =>
  val buckets = tBuckets.unsafeGet(journal)
  ...
```
**Support.** 15 comments / 8 PRs (medium).
**Confidence.** asserted.
**Era.** check first (old runtime): no comment after 2021. Commit was rewritten in [#9081](https://github.com/zio/zio/pull/9081) (per-`TRef` locks, a fast path for a single-entry journal). Check that the cost being removed still exists.
**Risk.** Code that reads or writes the journal directly can skip a `TRef`, so conflicts go unnoticed, or break `orElse` rollback. Safety question: is every value the result depends on still in the journal?
**Confirm.** STM tests with concurrent writers; JMH with and without contention.
**PRs.** [#2017](https://github.com/zio/zio/pull/2017), [#2829](https://github.com/zio/zio/pull/2829), [#3354](https://github.com/zio/zio/pull/3354), [#3382](https://github.com/zio/zio/pull/3382), [#3756](https://github.com/zio/zio/pull/3756)

## Techniques

### Batching and chunking
Same idea as S1, applied to IO and internal queues: handle many items per step.
- Example: [#9795](https://github.com/zio/zio/pull/9795) queues test results in memory and writes the file once at close (`test/jvm-native/src/main/scala/zio/test/results/ResultFileOps.scala`).
- Risk: later delivery. Earlier elements or writes now wait for the batch, and a buffer needs a bound.
- Ask: what is lost or delayed on failure or interruption? Is a default size or chunking behaviour changed for users?

### Operator fusion
Return an existing operand, or one combined operator, in place of two layers. Only 8 of 21 such PRs were merged, so it raises the review's risk level.
- Example, from [#10329](https://github.com/zio/zio/pull/10329) (`streams/shared/src/main/scala/zio/stream/ZChannel.scala`):
```scala
if (self eq ZChannel.identityAny)
  ZChannel.suspend(that.asInstanceOf[...])
else ZChannel.PipeTo(() => self, () => that)
```
- Why: one fewer pipe layer for every element passing through.
- Risk: the fused code duplicates behaviour. It can change finalizer order, laziness of by-name arguments, or how errors pass through.
- Ask: do clean-up, order, errors and interruption match the unfused form? Test both.

## When NOT to flag

- Per-element processing where each element has its own effect and results must appear as they are ready (`mapZIO`, [#7439](https://github.com/zio/zio/pull/7439)).
- Per-element work at stream start or end, or in an error path (see `cold-paths.md`).
- A missing override on a chunk operation that is rarely called, with no measured gain.
- Fewer STM operations when the only gain is small and the direct-journal code is much harder to read.
- A generic chunk result after `map`: the element type changed, so keeping a primitive array is not always possible.
