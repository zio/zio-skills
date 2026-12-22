#!/usr/bin/env bash
# Build two commits of zio/zio and run one JMH benchmark on both, in alternating rounds.
#
# Usage: jmh-ab.sh [options] <repo> <base-ref> <head-ref> <benchmark-regex>
#
#   <repo>             path to a zio/zio checkout (it is not modified; two detached worktrees are added
#                      under --work and removed again unless --keep is given)
#   <benchmark-regex>  JMH filter, e.g. 'zio.QueueSequentialBenchmark.zioQueue$'
#
# Options:
#   --work DIR         where to build and write results (default: a new directory under $TMPDIR)
#   --rounds N         alternating rounds base,head,base,head... (default 2)
#   --jmh "ARGS"       JMH arguments per round (default: "-f 3 -wi 5 -i 5 -w 1 -r 1 -prof gc")
#   --copy-bench PATH  repo-relative file (or directory) to copy from head into base before building,
#                      for a benchmark that the PR adds. Repeatable.
#   --scala VERSION    Scala version prefix for sbt, e.g. 2.13.18 or 3.3.9 (default: the build's default)
#   --sbt-mem SIZE     heap for sbt (default 3g)
#   --min-free-gb N    refuse to start sbt with less available memory than this (default 4)
#   --keep             keep the worktrees and jars
#   --dry-run          print what would run, build nothing
#
# Result: <work>/<label>-r<round>.json for label in base, head; and the command to compare them.
# The build uses CI_RELEASE_MODE=1, which turns on the optimizer flags of a release build
# (project/BuildHelper.scala). One sbt at a time; sbt exits after each build.
set -euo pipefail

work="" rounds=2 jmh="-f 3 -wi 5 -i 5 -w 1 -r 1 -prof gc" scala="" sbtmem=3g minfree=4 keep=0 dry=0
copies=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --work) work="$2"; shift 2 ;;
    --rounds) rounds="$2"; shift 2 ;;
    --jmh) jmh="$2"; shift 2 ;;
    --copy-bench) copies+=("$2"); shift 2 ;;
    --scala) scala="$2"; shift 2 ;;
    --sbt-mem) sbtmem="$2"; shift 2 ;;
    --min-free-gb) minfree="$2"; shift 2 ;;
    --keep) keep=1; shift ;;
    --dry-run) dry=1; shift ;;
    -h|--help) sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    --) shift; break ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *) break ;;
  esac
done
if [[ $# -ne 4 ]]; then sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; fi
repo="$(cd "$1" && pwd)"; base_ref="$2"; head_ref="$3"; regex="$4"

git -C "$repo" rev-parse --git-dir >/dev/null
base_sha="$(git -C "$repo" rev-parse --verify "$base_ref^{commit}")"
head_sha="$(git -C "$repo" rev-parse --verify "$head_ref^{commit}")"
[[ -n "$work" ]] || work="$(mktemp -d "${TMPDIR:-/tmp}/jmh-ab.XXXXXX")"
mkdir -p "$work"; work="$(cd "$work" && pwd)"

run() { if [[ $dry -eq 1 ]]; then printf 'DRY:'; printf ' %q' "$@"; echo; else "$@"; fi; }

free_gb() { awk '/MemAvailable/ {printf "%d", $2/1024/1024}' /proc/meminfo 2>/dev/null || echo 99; }

build() { # label sha
  local label="$1" sha="$2" wt="$work/$1"
  if [[ ! -d "$wt" ]]; then run git -C "$repo" worktree add --detach "$wt" "$sha"; fi
  if [[ "$label" == base ]]; then
    for c in "${copies[@]:-}"; do
      [[ -n "$c" ]] || continue
      run mkdir -p "$wt/$(dirname "$c")"
      run cp -R "$work/head/$c" "$wt/$(dirname "$c")/"
    done
  fi
  local avail; avail="$(free_gb)"
  if [[ $dry -eq 0 && "$avail" -lt "$minfree" ]]; then
    echo "only ${avail} GB available, need ${minfree}: not starting sbt (see --min-free-gb)" >&2; exit 3
  fi
  local cmd="benchmarks/assembly"; [[ -z "$scala" ]] || cmd="++${scala}; benchmarks/assembly"
  ( cd "$wt" 2>/dev/null || true; run env CI_RELEASE_MODE=1 sbt -J-Xmx"$sbtmem" "$cmd" )
  if [[ $dry -eq 0 ]]; then
    local jar; jar="$(find "$wt/benchmarks/target" -name benchmarks.jar | head -1)"
    [[ -n "$jar" ]] || { echo "no benchmarks.jar under $wt/benchmarks/target" >&2; exit 4; }
    cp "$jar" "$work/$label.jar"
  fi
}

cleanup() {
  [[ $keep -eq 1 || $dry -eq 1 ]] && return 0
  for l in base head; do
    [[ -d "$work/$l" ]] && git -C "$repo" worktree remove --force "$work/$l" >/dev/null 2>&1 || true
  done
}
trap cleanup EXIT

echo "base $base_sha   head $head_sha   work $work"
# head first, so --copy-bench has a source
build head "$head_sha"
build base "$base_sha"

{ echo "date: $(date -u +%Y-%m-%dT%H:%MZ)"; echo "base: $base_sha"; echo "head: $head_sha"
  echo "regex: $regex"; echo "jmh: $jmh"; echo "rounds: $rounds"
  echo "java: $(java -version 2>&1 | head -1)"; echo "cores: $(nproc 2>/dev/null || echo ?)"
  echo "loadavg at start: $(cut -d' ' -f1-3 /proc/loadavg 2>/dev/null || echo ?)"
} > "$work/run-info.txt"

for r in $(seq 1 "$rounds"); do
  for label in base head; do
    # shellcheck disable=SC2086
    run java -Djmh.ignoreLock=true -jar "$work/$label.jar" "$regex" $jmh -foe true -rf json -rff "$work/$label-r$r.json" -o "$work/$label-r$r.txt"
  done
done
echo "loadavg at end: $(cut -d' ' -f1-3 /proc/loadavg 2>/dev/null || echo ?)" >> "$work/run-info.txt"

here="$(cd "$(dirname "$0")" && pwd)"
b="$(seq -s, -f "$work/base-r%g.json" 1 "$rounds")"; h="$(seq -s, -f "$work/head-r%g.json" 1 "$rounds")"
echo "compare with:"
echo "  python3 -I $here/jmh-compare.py --md base=$b head=$h"
echo "run details: $work/run-info.txt"
