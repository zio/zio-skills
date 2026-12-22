#!/usr/bin/env bash
# Light A/B without sbt: compile a few source files with scala-cli against a published zio, run JMH.
#
# Use when the full build does not fit in memory, or the change is confined to one or two files.
# Each variant is a directory of .scala files: the benchmark class plus, for "head", the changed zio
# source file(s) copied in. A copied file shadows the same class in the published jar, because the
# variant's classes come first on the classpath.
#
# Usage:
#   jmh-light.sh build <variant-dir> [--zio VERSION] [--scala VERSION] [--dep ORG::NAME:VER]...
#   jmh-light.sh run   <variant-dir> <benchmark-regex> <out.json> [JMH args...]
#
#   build   compiles the variant and writes <variant-dir>/cp.txt (the classpath)
#   run     runs JMH from that classpath; default JMH args: -f 3 -wi 5 -i 5 -w 1 -r 1 -prof gc
#
# Defaults: --zio 2.1.28, --scala 2.13.18. The compiler gets the same optimizer flags as a zio
# release build of the core module on Scala 2.13. On Scala 3 no optimizer flags are passed.
# The optimizer inlines only from `scala.**` and `zio.**`, so a model belongs in a `zio` package.
# Limits: only the copied files are rebuilt, so a change that needs other zio files recompiled
# (a changed signature, an inlined method used elsewhere) needs the sbt path (jmh-ab.sh).
# A variant directory may also hold a small model (old and new method bodies side by side) when the
# real file does not compile alone. Helper files a benchmark imports (zio.BenchmarkUtil) must be copied in.
# Memory: scala-cli runs with --server=false and -Xmx512m; forks get -Xmx512m.
# scala-cli takes the JVM option as two arguments: `-J -Xmx512m`, not `-J-Xmx512m`.
set -euo pipefail

cmd="${1:-}"; [[ -n "$cmd" ]] || { sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
shift
case "$cmd" in
  build)
    dir="$(cd "$1" && pwd)"; shift
    zio=2.1.28; scala=2.13.18; deps=()
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --zio) zio="$2"; shift 2 ;;
        --scala) scala="$2"; shift 2 ;;
        --dep) deps+=(--dep "$2"); shift 2 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
      esac
    done
    opts=()
    if [[ "$scala" == 2.13.* ]]; then
      opts=(-O -opt:l:method -O -opt:l:inline -O '-opt-inline-from:scala.**' -O '-opt-inline-from:zio.**')
    fi
    cd "$dir"
    scala-cli --power run --server=false -J -Xmx512m -S "$scala" --dep "dev.zio::zio:$zio" "${deps[@]}" \
      --jmh "${opts[@]}" . --command -- -l > cmd.txt 2> build-err.txt || { tail -30 build-err.txt >&2; exit 1; }
    cp="$(grep -m1 scala-library cmd.txt || true)"
    [[ -n "$cp" ]] || { echo "could not read the classpath from scala-cli output (cmd.txt)" >&2; exit 1; }
    # scala-cli generates the JMH glue as Java sources; compile them so a plain `java` can run the benchmarks
    mkdir -p jcls
    gen="$(find .scala-build -path '*_jmh/sources/*.java' 2>/dev/null || true)"
    if [[ -n "$gen" ]]; then
      # shellcheck disable=SC2086
      javac -nowarn -proc:none -cp "$cp" -d jcls $gen
      res="$(find .scala-build -type d -path '*_jmh/resources' | head -1)"
      [[ -z "$res" ]] || cp -R "$res"/. jcls/
    fi
    echo "$dir/jcls:$cp" > cp.txt
    echo "built $dir (zio $zio, scala $scala)"
    ;;
  run)
    dir="$(cd "$1" && pwd)"; regex="$2"; out="$3"; shift 3
    args=("$@"); [[ ${#args[@]} -gt 0 ]] || args=(-f 3 -wi 5 -i 5 -w 1 -r 1 -prof gc)
    [[ -f "$dir/cp.txt" ]] || { echo "run 'build $dir' first" >&2; exit 2; }
    java -Djmh.ignoreLock=true -Xmx128m -cp "$(cat "$dir/cp.txt")" org.openjdk.jmh.Main "$regex" "${args[@]}" \
      -jvmArgs -Xmx512m -foe true -rf json -rff "$out"
    ;;
  *) echo "unknown command: $cmd" >&2; exit 2 ;;
esac
