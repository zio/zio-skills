# Performance history: what was tried before

Use this to say "this was tried before in #n and it ended because ...". The data comes from a study of zio/zio pull requests up to 2026-12-22. Each reason here is a short summary, some are inferred from the PR thread, and the thread is the authority: open it before citing it. Rows cover only PRs with a technical reason; a missing PR says nothing. The code may have changed since, so treat a match as a question to ask, not a verdict.

Search for earlier attempts on a file or an issue:

```bash
git log --oneline -- core/shared/src/main/scala/zio/Semaphore.scala          # merged changes to a file
gh pr list -R zio/zio --state closed --search "is:unmerged Semaphore in:title,body"   # attempts not merged
gh search prs --repo zio/zio "9093"                                          # PRs that mention an issue
```

Load this file when the diff touches an area or repeats an idea below: stream parallel operators, scheduler wake-ups, `Semaphore`, the fiber mailbox or children set, `Exit` in place of `ZIO`, `private[zio]` effect nodes.

## 1. Merged, then undone or fixed

| Merged PR | Area or file | What went wrong | Undone or fixed by | What would have caught it |
|---|---|---|---|---|
| [#8819](https://github.com/zio/zio/pull/8819), [#8863](https://github.com/zio/zio/pull/8863), [#8908](https://github.com/zio/zio/pull/8908), [#8997](https://github.com/zio/zio/pull/8997) | `mapZIOPar`, `mapZIOParUnordered`, `mergeAllWith` | leak reports and other problems, including at very high parallelism | [#9054](https://github.com/zio/zio/pull/9054) reverted them | long-stream memory test, interruption and failure tests, `Int.MaxValue` parallelism |
| [#9054](https://github.com/zio/zio/pull/9054) | `mapOutZIOPar` (the restored version) | outgoing queue sized by parallelism | [#9061](https://github.com/zio/zio/pull/9061) | reading each queue capacity |
| [#9061](https://github.com/zio/zio/pull/9061) | same | parallelism not honoured when the buffer size was below it | not fixed on 2026-12-22; [#11306](https://github.com/zio/zio/pull/11306) is open | test with parallelism above the buffer size |
| [#9123](https://github.com/zio/zio/pull/9123) | `ZChannel#mapOutZIOPar*` | flaky tests from races in interruption propagation | [#9312](https://github.com/zio/zio/pull/9312) | repeated interruption tests |
| [#9383](https://github.com/zio/zio/pull/9383) | `ZChannel.mergeAllWith` | rare hang on parallel errors | [#9478](https://github.com/zio/zio/pull/9478) | repeated tests with several failing streams |
| [#9848](https://github.com/zio/zio/pull/9848) | `race`, interruption | observers never removed (inverted condition); a race that could hang | [#10199](https://github.com/zio/zio/pull/10199), [#10258](https://github.com/zio/zio/pull/10258) | observer removal test; interruption stress test |
| [#10343](https://github.com/zio/zio/pull/10343) | `ChannelExecutor` finalizers | stream tests turned flaky after the follow-up [#10760](https://github.com/zio/zio/pull/10760) | [#10855](https://github.com/zio/zio/pull/10855) reverted it | tests of finalizer timing and order, not only memory |
| [#6193](https://github.com/zio/zio/pull/6193) | `ZStream#zipWith` | buffered chunks grew when one side was faster | [#6198](https://github.com/zio/zio/pull/6198) | test with sides of unequal speed |
| [#7994](https://github.com/zio/zio/pull/7994) | `aggregateAsyncWithinEither` | reported throughput regression (cause link inferred) | [#8160](https://github.com/zio/zio/pull/8160) reverted it | benchmark of that operator, before and after |
| [#7272](https://github.com/zio/zio/pull/7272) | async handling, fiber roots | heap growth from tracked root fibers | [#7553](https://github.com/zio/zio/pull/7553), [#7519](https://github.com/zio/zio/pull/7519) | heap measurement in a long-running program; smaller PRs |
| [#8204](https://github.com/zio/zio/pull/8204) | parallel finalizers, `zipWithPar` | child scopes added to long-lived scopes leaked | [#8355](https://github.com/zio/zio/pull/8355) | repeated-call memory test |
| [#9500](https://github.com/zio/zio/pull/9500) | `Ref.Atomic` | the initial value stayed reachable | [#9710](https://github.com/zio/zio/pull/9710), [#9733](https://github.com/zio/zio/pull/9733) | garbage-collection test, object layout check |
| [#8989](https://github.com/zio/zio/pull/8989) | `FiberRefs` | `eq` missed equal boxed numbers | [#9100](https://github.com/zio/zio/pull/9100) | test with numbers above the boxed cache |
| [#8846](https://github.com/zio/zio/pull/8846) | `ZEnvironment` | pruning a union type threw | [#8934](https://github.com/zio/zio/pull/8934) | tests of subtype and union lookup |
| [#9131](https://github.com/zio/zio/pull/9131) | `forever`, `repeatN`, `retry` as loops | loops could run without auto-yielding | [#9289](https://github.com/zio/zio/pull/9289) | one-thread fairness test |
| [#8980](https://github.com/zio/zio/pull/8980) | run-loop assertions | the flag that disables them was keyed on the wrong setting | [#9021](https://github.com/zio/zio/pull/9021) | checking the flag in a release-mode build |
| [#7635](https://github.com/zio/zio/pull/7635) | `ZIO#provideSome` macro | compile times rose sharply | [#7797](https://github.com/zio/zio/pull/7797) reverted it | compile time of a real layer graph |
| [#8678](https://github.com/zio/zio/pull/8678) | `ZLayer` macro | compile errors in user code | [#8768](https://github.com/zio/zio/pull/8768) reverted it | compiling varied real layer graphs |
| [#8660](https://github.com/zio/zio/pull/8660) and related | `private`/`final` changes | binary incompatibility | [#8773](https://github.com/zio/zio/pull/8773), [#8777](https://github.com/zio/zio/pull/8777) | MiMa (binary compatibility check), downstream libraries |
| an earlier change | `ZStream#map` | it became slower | [#1404](https://github.com/zio/zio/pull/1404) reverted it | benchmark of core operators |

## 2. Turned down, with a technical reason

**Its own numbers show it slower or no better**

| PR | Area or file | Reason |
|---|---|---|
| [#2421](https://github.com/zio/zio/pull/2421) | `StreamEffect` | slower than the base branch in benchmarks |
| [#4422](https://github.com/zio/zio/pull/4422) | `Promise` joiners as a map | common cases not faster |
| [#10637](https://github.com/zio/zio/pull/10637) | fiber children set | slower at 1, 4 and 8 threads |
| [#10651](https://github.com/zio/zio/pull/10651) | fiber children set | add slower than the existing bag |
| [#4158](https://github.com/zio/zio/pull/4158) | Scala.js executor | no faster; tests still timed out |
| [#2516](https://github.com/zio/zio/pull/2516) | lighter `memoize` | about equal, and a value could be set twice |

**Gain too small, or hidden under a bigger cost**

| PR | Area or file | Reason |
|---|---|---|
| [#388](https://github.com/zio/zio/pull/388) | `sleep` fast path | eclipsed by the sleep itself; also lost the fiber hierarchy |
| [#1095](https://github.com/zio/zio/pull/1095) | `Promise` | gain within noise |
| [#4302](https://github.com/zio/zio/pull/4302) | `distributedWithDynamic` | tiny gain |
| [#5384](https://github.com/zio/zio/pull/5384) | `FiberContext` synchronisation | no clear benefit |
| [#7848](https://github.com/zio/zio/pull/7848) | `ReleaseMap` | no appreciable effect, and broke compatibility |
| [#9587](https://github.com/zio/zio/pull/9587) | `Cause` folding | benchmark impact doubted, none shown |

**Faster rare path, slower common path**

| PR | Area or file | Reason |
|---|---|---|
| [#10092](https://github.com/zio/zio/pull/10092) | `ZIO.interrupt` | marginal gain; the failure path got slower and the code harder |

**Changes behaviour**

| PR | Area or file | Reason |
|---|---|---|
| [#7439](https://github.com/zio/zio/pull/7439) | `ZStream.mapZIO` chunking | earlier elements would be delayed |
| [#11832](https://github.com/zio/zio/pull/11832) | `Exit.emptyChunk` | public methods must stay lazy |
| [#7918](https://github.com/zio/zio/pull/7918) | `ZIO.fromTry` | a failure would become a defect |
| [#5309](https://github.com/zio/zio/pull/5309) | `Runtime` | semantic change for all users in a minor release |
| [#10061](https://github.com/zio/zio/pull/10061) | `ZIO.attempt` | could stop stack trace enrichment |
| [#9938](https://github.com/zio/zio/pull/9938) | `encodeCharsWith` flushing | input not fully read |
| [#10427](https://github.com/zio/zio/pull/10427), [#10523](https://github.com/zio/zio/pull/10523) | fiber mailbox | messages could be reordered |

**Breaks binary or source compatibility**

| PR | Area or file | Reason |
|---|---|---|
| [#10042](https://github.com/zio/zio/pull/10042) | `ZIO.Stateful` | binary incompatible, and added boxing |
| [#8354](https://github.com/zio/zio/pull/8354) | `Chunk` boxing | could not be made compatible without losing the speedup |
| [#9484](https://github.com/zio/zio/pull/9484) | `ZIO.logAnnotate` | MiMa failure |
| [#10249](https://github.com/zio/zio/pull/10249) | `Queue`, `Hub` shutdown fields | MiMa failure |
| [#4368](https://github.com/zio/zio/pull/4368) | STM internals | stuck on compatibility; redone on the next major line |
| [#10074](https://github.com/zio/zio/pull/10074) | lighter `Chunk` classes | proof of concept that would not pass MiMa |
| [#11801](https://github.com/zio/zio/pull/11801) | test event labels | source-breaking on Scala 3 |

**Breaks something outside the repo**

| PR | Area or file | Reason |
|---|---|---|
| [#8866](https://github.com/zio/zio/pull/8866) | `ZIO.Sync` shape | `zio-profiling` pattern matches on it |

**Can stall work or lose permits**

| PR | Area or file | Reason |
|---|---|---|
| [#9611](https://github.com/zio/zio/pull/9611) | `Semaphore` rewrite | waiters could deadlock |
| [#9120](https://github.com/zio/zio/pull/9120) | `Semaphore` waiters | correctness and data structure questioned |
| [#11021](https://github.com/zio/zio/pull/11021) | `ZScheduler` wake-ups | work could wait behind a busy or blocking worker |
| [#10603](https://github.com/zio/zio/pull/10603) | `ZScheduler` least-loaded submit | correctness concerns, including work queued on a blocking worker |

**Keeps memory alive**

| PR | Area or file | Reason |
|---|---|---|
| [#3866](https://github.com/zio/zio/pull/3866) | child scope on transplant | appeared to leak with endless `zipPar` loops |

**The edited code is not what runs**

| PR | Area or file | Reason |
|---|---|---|
| [#10303](https://github.com/zio/zio/pull/10303) | `FiberRef::get` | the only real subclass overrides it |
| [#10304](https://github.com/zio/zio/pull/10304) | `FiberRef::locallyWith` | the subclass overrides it |
| [#9407](https://github.com/zio/zio/pull/9407) | `ConcurrentWeakHashSet` | noted in review as unused |

**Too complex for what it gives**

| PR | Area or file | Reason |
|---|---|---|
| [#8657](https://github.com/zio/zio/pull/8657) | `Semaphore` | harder to read, no stated problem |
| [#2008](https://github.com/zio/zio/pull/2008) | stream structure | complexity belonged lower down |
| [#2115](https://github.com/zio/zio/pull/2115) | specialised `Chunk` classes | judged the wrong approach |

**Replaced by a smaller or more direct version**

| PR | Area or file | Reason |
|---|---|---|
| [#7367](https://github.com/zio/zio/pull/7367) | `Int` boxing | [#7368](https://github.com/zio/zio/pull/7368) was more direct |
| [#7958](https://github.com/zio/zio/pull/7958) | `Cause` folding | optimising `isEmpty` directly preferred ([#7959](https://github.com/zio/zio/pull/7959)) |
| [#8720](https://github.com/zio/zio/pull/8720) | `Chunk.apply` | did not work on Scala 2.12; [#8718](https://github.com/zio/zio/pull/8718) landed instead |
| [#10081](https://github.com/zio/zio/pull/10081) | `repeatZIOChunkOption` | [#10082](https://github.com/zio/zio/pull/10082) benchmarked faster (not merged either) |
| [#3861](https://github.com/zio/zio/pull/3861) | weak map for finalizers | superseded by [#3884](https://github.com/zio/zio/pull/3884) |

## 3. Areas where most attempts did not merge

"Attempts" are pull requests classed as performance work; some were still open on 2026-12-22.

| Area or technique | Attempts | Merged |
|---|---|---|
| Scheduler and executors | 86 | 13 |
| Schedule and Clock | 31 | 5 |
| Scala.js and Native | 7 | 1 |
| Promise, Queue, Hub, Ref, Semaphore and similar | 121 | 59 |
| Technique: scheduler and thread-pool behaviour | 83 | 10 |
| Technique: lock to atomics, or back | 59 | 11 |
| Technique: less contention or false sharing | 71 | 15 |
| Technique: operator fusion | 21 | 8 |

For a reviewer: a change in one of these rows needs more proof than usual. Search for earlier attempts first, ask for runtime-level benchmarks and an ordering and stall argument, and raise the review's risk level by one. The counts do not say why each attempt failed; many were closed with no stated reason.
