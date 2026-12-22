#!/usr/bin/env bash
# Fixture tests for the scripts in this folder. Needs python3 and bash only. Usage: tests/run.sh
set -uo pipefail
cd "$(dirname "$0")/.."
fail=0
check() { # <name> <expected substring> <actual text>; runs of spaces are compared as one space
  if grep -qF -- "$(tr -s ' ' <<<"$2")" <<<"$(tr -s ' ' <<<"$3")"; then echo "ok   $1"; else echo "FAIL $1: expected '$2'"; echo "$3" | sed 's/^/     /'; fail=1; fi
}
absent() { if grep -qF -- "$2" <<<"$3"; then echo "FAIL $1: unexpected '$2'"; fail=1; else echo "ok   $1"; fi; }

out="$(python3 -I jmh-compare.py base=tests/fixtures/base.json head=tests/fixtures/head.json)"
check "alloc regression is 'worse'"        "$(printf 'TRefOpsBenchmarks.modifySome  gc.alloc.rate.norm')" "$out"
check "alloc regression verdict"           "+4.2%   worse" "$out"
check "alloc improvement is 'better'"      "-6.4%   better" "$out"
check "overlapping throughput"             "-0.8%   inconclusive" "$out"
check "change below noise is inconclusive" "+2.9%   inconclusive" "$out"
check "single fork gets no verdict"        "too few forks" "$out"
check "huge error is unstable"            "unstable" "$out"
check "params are shown"                   "QueueBench.take [size=8]" "$out"
out="$(python3 -I jmh-compare.py --md --metric alloc base=tests/fixtures/base.json head=tests/fixtures/head.json)"
check "markdown table"                     "| benchmark | metric |" "$out"
absent "metric filter drops throughput"    "thrpt" "$out"
python3 -I jmh-compare.py onlyone=tests/fixtures/base.json >/dev/null; [[ $? -eq 2 ]] && echo "ok   usage error exits 2" || { echo "FAIL usage exit code"; fail=1; }

out="$(python3 -I bench-lint.py --strict tests/fixtures/BadBench.scala)"; code=$?
[[ $code -eq 1 ]] && echo "ok   lint exits 1 on findings" || { echo "FAIL lint exit code $code"; fail=1; }
for c in FORK1 WARMUP0 UNITRET UNUSEDPARAM SETUPININV; do check "lint finds $c" "$c" "$out"; done
out="$(python3 -I bench-lint.py tests/fixtures/BadBench.scala)"
absent "UNITRET needs --strict"            "UNITRET" "$out"
out="$(python3 -I bench-lint.py --strict tests/fixtures/GoodBench.scala)"; code=$?
[[ $code -eq 0 && -z "$out" ]] && echo "ok   clean benchmark has no findings" || { echo "FAIL clean benchmark: $out"; fail=1; }
err="$(python3 -I bench-lint.py tests/fixtures/GoodBench.scala 2>&1 >/dev/null)"
check "clean benchmark says no hits"       "1 benchmark file(s) checked, no hits" "$err"
err="$(python3 -I bench-lint.py tests/run.sh 2>&1 >/dev/null)"
check "no benchmark file is said so"       "0 benchmark file(s) checked" "$err"
out="$(python3 -I bench-lint.py --list tests/fixtures)"
check "list shows forks and methods"       "forks=3" "$out"

out="$(./jmh-ab.sh --dry-run --work "${TMPDIR:-/tmp}/jmh-ab-dry.$$" --copy-bench benchmarks/x "$(git rev-parse --show-toplevel)" HEAD HEAD 'a.B.c$' 2>&1)"
check "dry run builds with release mode"   "CI_RELEASE_MODE=1 sbt" "$out"
check "dry run alternates base and head"   "base-r2.json" "$out"
check "dry run copies the benchmark"       "cp -R" "$out"
rmdir "${TMPDIR:-/tmp}/jmh-ab-dry.$$" 2>/dev/null
for s in jmh-ab.sh jmh-light.sh ../../zio-perf-inspect/scripts/bytecode-diff.sh ../../zio-perf-inspect/scripts/object-layout.sh; do
  bash -n "$s" && echo "ok   syntax $s" || { echo "FAIL syntax $s"; fail=1; }
done
exit $fail
