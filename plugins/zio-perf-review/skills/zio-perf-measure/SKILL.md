---
name: zio-perf-measure
description: >
  Use when a zio/zio performance claim needs evidence: judging benchmark numbers in a PR, checking
  a new or changed JMH benchmark, or measuring base vs head yourself (throughput, allocation per
  operation). Also when a PR says "allocates less" or "faster" with one fork, no error bars, no
  baseline, or numbers that cover several commits at once.
allowed-tools: Read, Glob, Grep, Bash, Write
---

# zio-perf-measure

Two jobs. A = judge evidence shown. B = produce own. A always; B only when needed.

## Job A: judge evidence

Per claim, answer each. "No" → finding (severity from `zio-perf-review`).

| # | Question | Bad sign |
|---|---|---|
| 1 | Baseline shown, same machine, same flags? | head numbers only |
| 2 | Forks ≥ 3 (allocation claim: ≥ 5)? | `@Fork(1)`: 36 of 86 benchmark files default to it |
| 3 | Error ranges shown, not overlapping? | bare means; "5% faster" inside noise |
| 4 | Allocation claim has `gc.alloc.rate.norm` (B/op)? | reasoning from source only |
| 5 | Benchmark reaches changed lines? | calls sibling method; subclass overrides (#10303) |
| 6 | All changed methods + both branches covered? | hit case only, miss case absent |
| 7 | Numbers per commit when PR has several? | one total; one commit may regress (#11797) |
| 8 | Neighbours measured? empty / 1 / large; 1 / many threads | only shape that wins (#10637) |
| 9 | Benchmark realistic? | monomorphic call site, constant input, result unused |
| 10 | Release build (`CI_RELEASE_MODE=1`)? | default build: no inliner, asserts on |
| 11 | Scala version stated? 2.13 and 3 differ | one version, claim for all |

New/changed benchmark file → run `scripts/bench-lint.py <file>`. Hits = read file, not verdict.

No evidence at all: hot path → ask (should fix). Cold path → do not ask.

## Job B: measure

Run when `zio-perf-review` step 10 says so. Machine quiet? `cat /proc/loadavg` → load > 1 per 4 cores = noisy.

Noisy machine: counts stay valid (B/op, bytecode counts, object sizes, call counts) → still measure those. Timings do not → wait, or skip timing and write "speed not measured: machine loaded (load X)". Skipping is allowed; guessing is not.

Loaded, timing still needed (wait not possible): alternate base / head rounds (`jmh-ab.sh` does), ≥ 3 rounds per side, ≥ 3 forks each. Every head round on same side of every base round (ranges do not touch) → report **direction** as [fact], figures as "approximate, load X". Ranges touch or cross → "speed not measured". Never one base run then one head run: load drift looks like a result.

1. **Find benchmark** → `references/benchmark-map.md`. None fits → write one (below).
2. **Pick path.**
   - Full: `scripts/jmh-ab.sh <repo> <base> <head> '<regex>'`. Builds both with `CI_RELEASE_MODE=1`, alternates rounds, writes JSON. Needs ≥ 4 GB free; one sbt at a time. ~15–25 min per build.
   - Light: `scripts/jmh-light.sh`. scala-cli + published zio + changed file copied in. No sbt. Use when memory short or change sits in 1–2 files. Limits in script header.
3. **Per commit.** PR with several commits → run each commit as its own head.
4. **Flags.** Default `-f 3 -wi 5 -i 5 -w 1 -r 1 -prof gc`. Allocation claim → 5 fork results per side or more; rounds add up (2 rounds × 3 forks = 6). Contention → add `-t 1`, `-t 4`, `-t max`.
5. **Compare.** `python3 scripts/jmh-compare.py --md base=<files> head=<files>`.
6. **Read verdict column.** `inconclusive` = say inconclusive. No percentage. `too few forks` (under 3 per side) = no verdict; means shown only as hint. `unstable` = error above half the mean on one side: rerun with more forks.
7. **Report**: exact command, JDK, cores, load, Scala version, table. Raw JSON path.

## Reading results

- `gc.alloc.rate.norm` steady to 0.1 B across forks → trust even with 3 forks. Throughput is not: needs non-overlapping ranges.
- Allocation steps of 8 B = object alignment. +16 B/op = one small object or one more field pair.
- B/op identical base vs head though source shows fewer objects → JIT already removed them. Claim false. Say so (#11797).
- B/op ≈ 0 both sides → benchmark too simple; escape analysis ate everything. Make call site polymorphic or result escape.
- Throughput moves, allocation flat → inlining/dispatch change. → `zio-perf-inspect`.
- Different result on Scala 2.13 vs 3 → report both; do not average.

## Writing a benchmark

- Put in matching package under `benchmarks/src/main/scala/zio/`. `@State(Scope.Thread)`, return result or use `Blackhole`.
- Light path: benchmark importing `zio.BenchmarkUtil` or other helpers from `benchmarks/` → copy helper file into variant dir too. Changed file importing `scala.collection.compat` → `build --dep org.scala-lang.modules::scala-collection-compat:2.13.0`.
- JMH refuses to start while another JMH holds its lock ("another JMH instance might be running"). Scripts pass `-Djmh.ignoreLock=true`; two runs at once still disturb each other's timings.
- `import zio._` clashes with JMH `Scope` → import names, or `org.openjdk.jmh.annotations.{Scope => JScope}`.
- Cover: each changed method · hit + miss branch · empty, 1, many · polymorphic call site when prod is.
- Batch N ops per invocation when one op is < 100 ns; divide B/op by N in report.
- PR adds benchmark → copy file into base too (`jmh-ab.sh --copy-bench`).
- `bench-lint.py` clean → prints `no hits` line on stderr with file count; `0 benchmark files` = wrong path.

## Must not

- Report exact speed figures from loaded machine (direction only, per rule above). Trust one fork. Compare runs from different machines or JDKs.
- Turn overlap into "slightly faster".
- Start sbt under 4 GB free; run two sbt; leave sbt up.
- Call source-level allocation count measurement.
