# Benchmark map: which JMH class covers which code

Classes under `benchmarks/src/main/scala/` of zio/zio, as of 2026-12-22 (86 benchmark classes). The list drifts:
regenerate with `scripts/bench-lint.py --list benchmarks/src/main/scala` and fix this file when a class is missing or gone.

Run one: `sbt "benchmarks/Jmh/run <flags> <regex>"`, or build once with `sbt benchmarks/assembly` and run
`java -jar benchmarks/target/scala-2.13/benchmarks.jar <regex> <flags>`. `scripts/jmh-ab.sh` does the second for two commits.

Most methods come in pairs or groups: `zio*` is the one to compare; `cats*`, `future*`, `fs2*`, `akka*`, `monix*`,
`twitter*`, `rx*`, `mono*` measure other libraries and only cost time. Filter them out with a regex such as
`'zio.MapBenchmark.zio.*'`.

36 of the 86 files carry `@Fork(1)`. Always pass `-f` yourself.

## By changed file

| Changed code | Benchmark classes | Notes |
|---|---|---|
| `FiberRuntime.scala` run loop, `flatMap` / `map` nodes | `zio.BroadFlatMapBenchmark`, `zio.NarrowFlatMapBenchmark`, `zio.LeftBindBenchmark`, `zio.MapBenchmark`, `zio.NewEncodingBenchmark` | run all five first for any run-loop change: a win in one often costs another |
| Error handling, `fold`, `attempt`, `catchAll` | `zio.DeepAttemptBenchmark`, `zio.ShallowAttemptBenchmark` | |
| `async`, resumption, `Promise`-backed suspension | `zio.AsyncResumptionBenchmark`, `zio.DeepAsyncBenchmark`, `zio.AsyncConcurrentBenchmarks`, `zio.AwaitBenchmark` | |
| `fork`, `join`, children, fiber roots | `zio.ForkJoinBenchmark`, `zio.ForkAllBenchmark`, `zio.ForkAllDiscardBenchmark`, `zio.ForEachBenchmark`, `zio.CollectAllBenchmark`, `zio.internal.ForeachPar_Benchmark`, `zio.internal.MergeAllParBenchmark`, `zio.internal.ReduceAllParBenchmark` | `ForkAll*` has sizes 1, 128, 1024 |
| Interruption, `race` | `zio.ForkInterruptBenchmark`, `zio.EmptyRaceBenchmark` | thin coverage: add a case for the changed shape |
| `ensuring`, `acquireRelease`, `uninterruptible`, `provideEnvironment` | `zio.RegionBenchmark` | |
| `Scope` | `zio.ScopeBenchmark` | finalizer counts 0 to 1000 |
| `FiberRef`, `FiberRefs` | `zio.FiberRefBenchmarks`, `zio.FiberRefsBenchmark` | |
| `ZEnvironment`, `provide`, service access | `zio.ZEnvironmentBenchmark` | |
| `Ref` | `zio.RefGetBenchmark`, `zio.stm.SingleRefBenchmark` (contended, vs `TRef`) | |
| `Promise` | `zio.PromiseBenchmarks`, `zio.AwaitBenchmark` | |
| `Queue` (effect level) | `zio.QueueSequentialBenchmark`, `zio.QueueParallelBenchmark`, `zio.QueueBackPressureBenchmark`, `zio.QueueChunkBenchmark` | sequential = uncontended; run a parallel one too |
| `Hub` | `zio.HubBenchmark` | |
| `zio.internal` queues: `RingBuffer*`, `OneElementConcurrentQueue`, `LinkedQueue` | `zio.internal.OfferBenchmark`, `PollBenchmark`, `RoundtripBenchmark`, `PingPongBenchmark`, `ProducerConsumerBenchmark`, `OneElementQueueSeqBenchmark`, `OneElementQueueConcBenchmark`, `RingBufferMethodDispatchBenchmark` | `@Group` benchmarks: threads fixed by the group |
| `ZScheduler`, executors, blocking | `zio.internal.ZSchedulerBenchmarks`, `zio.CustomExecutorBenchmark`, `zio.BlockingBenchmark`, `zio.UnsafeRunBenchmark` | scheduler changes also need several `-t` values and a latency view; throughput alone is not enough |
| `Semaphore`, `TSemaphore` | `zio.stm.SemaphoreBenchmark` | |
| STM core, `TRef`, retries | `zio.stm.STMFlatMapBenchmark`, `zio.stm.STMRetryBenchmark`, `zio.stm.SingleRefBenchmark` | no benchmark for `TRef` `*Some` methods on `series/2.x` today |
| `TMap`, `TSet`, `TArray`, `TReentrantLock` | `zio.stm.TMapOpsBenchmarks`, `TMapContentionBenchmarks`, `TSetOpsBenchmarks`, `TArrayOpsBenchmarks`, `TReentrantLockBenchmark` | |
| `Chunk` | `zio.chunks.*` (13 classes: append, prepend, concat, creation, find, flatMap, fold, map, update, mixed, `ChunkIndexedSeqComparison`, `ChainBenchmarks`, `ArrayBenchmarks`) | default sizes 1000 or 10000 only: add `-p size=0,1,8` for small cases |
| `ZStream`, `ZChannel`, `ZPipeline`, `ZSink` | `zio.StreamBenchmarks`, `zio.StreamParBenchmark`, `zio.RechunkBenchmark` | few operators covered; most stream PRs need a new method |
| Metrics | `zio.internal.MetricBenchmark`, `zio.metrics.MetricBenchmarks` | |
| `ConfigProvider` | `zio.ConfigProviderBenchmark` | cold path in most programs |
| `WeakConcurrentBag`, `ConcurrentWeakHashSet` | `zio.internal.WeakConcurrentBagBenchmark`, `zio.internal.ConcurrentWeakHashSetBenchmark` | |
| `zio-test`: `Gen`, test environment, logger, supervisor | `zio.GenBenchmarks`, `zio.test.*` (7 classes) | |
| Whole-program shapes | `zio.BubbleSortBenchmark`, `zio.ArrayFillBenchmark`, `zio.ParallelMergeSortBenchmark` | sanity check after run-loop changes |

## No benchmark today (write one)

`ZLayer` construction and macros (measure compile time instead), `Schedule`, `ZPool`, `Clock` / `sleep` timers, `Cause` operations,
`FiberId` operations, `ZSink` combinators, most `ZPipeline` operators, `Supervisor` hooks, `Runtime` start-up.

## Picking neighbours

A change is not proven by the one benchmark that improves. Also run:

- the empty and size-1 case of the same operation;
- the contended twin of an uncontended benchmark (or the reverse);
- one run-loop benchmark (`BroadFlatMapBenchmark`) when `FiberRuntime` or `ZIO.scala` changed at all.
