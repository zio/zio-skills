#!/usr/bin/env bash
# Compile two versions of a small Scala file and compare what the compiler emitted.
#
# Usage: bytecode-diff.sh [--scala VERSION] [--zio VERSION] [--opt] [--method NAME] <before.scala> <after.scala>
#        bytecode-diff.sh --classes <before-classes-dir> <after-classes-dir> <class-name> [--method NAME]
#
# First form: each file is compiled on its own with scala-cli (default Scala 2.13.18, zio 2.1.28 on
# the classpath) and every class it produces is disassembled with `javap -c -p`.
# Second form: disassemble one class from two existing class directories or jars, for example
# core/jvm/target/scala-2.13/classes of two builds.
#
# Prints, per side: number of classes emitted, and counts of
#   new            object allocations written in the bytecode
#   box / unbox    calls to BoxesRunTime.boxTo* / unboxTo* and to java.lang.X.valueOf
#   invokedynamic  lambda creation sites (a capturing lambda allocates, a non-capturing one is cached)
#   ObjectRef etc  scala.runtime.*Ref: a local var captured by a closure
#   checkcast / instanceof
#   fields         declared in the classes (instance fields make every object bigger)
# then a unified diff of the disassembly (constant-pool indices removed), limited to --method when given.
#
# --opt adds the optimizer flags of a zio release build on Scala 2.13. They inline only from `scala.**`
# and `zio.**`: put model code in a `zio` package (`package zio.model`) to have it inlined like the real code.
# This shows what the compiler wrote, not what the JIT runs: an allocation seen here may still be
# removed by escape analysis. Use a JMH run with -prof gc to confirm.
set -euo pipefail

scala=2.13.18; zio=2.1.28; opt=0; method=""; classes=0; args=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --scala) scala="$2"; shift 2 ;;
    --zio) zio="$2"; shift 2 ;;
    --opt) opt=1; shift ;;
    --method) method="$2"; shift 2 ;;
    --classes) classes=1; shift ;;
    -h|--help) sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) args+=("$1"); shift ;;
  esac
done

tmp="$(mktemp -d "${TMPDIR:-/tmp}/bcdiff.XXXXXX")"; trap 'rm -rf "$tmp"' EXIT

normalize() { # strip constant-pool indices and line-number noise so that the diff is readable
  sed -E 's/#[0-9]+(, *[0-9]+)?//; s/[[:space:]]+\/\/ / \/\/ /; s/[[:space:]]+$//' | grep -v '^Compiled from' || true
}

only_method() { # keep one method's body when --method is given
  if [[ -z "$method" ]]; then cat; else
    awk -v m="$method" '
      /^  [^ ].*\(.*\);$/ || /^  [^ ].*\(.*\) *throws.*;$/ { keep = (index($0, " " m "(") > 0 || index($0, "." m "(") > 0 || index($0, m "$") > 0) }
      /^(public |final |abstract |class |interface )/ { keep = 0 }
      keep { print }'
  fi
}

disasm_dir() { # <classes dir> <out file>
  local d="$1" out="$2"
  ( cd "$d" && find . -name '*.class' | sort | sed 's|^\./||; s|\.class$||' | while read -r c; do
      javap -c -p -cp . "$c" 2>/dev/null || true; done ) | normalize > "$out"
}

compile() { # <file.scala> <label>
  local src; src="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
  local d="$tmp/$2"; mkdir -p "$d/src" "$d/out"; cp "$src" "$d/src/"
  local o=()
  if [[ $opt -eq 1 && "$scala" == 2.13.* ]]; then
    o=(-O -opt:l:method -O -opt:l:inline -O '-opt-inline-from:scala.**' -O '-opt-inline-from:zio.**')
  fi
  ( cd "$d/src" && scala-cli compile --server=false -S "$scala" --dep "dev.zio::zio:$zio" \
      "${o[@]}" -d "$d/out" . > "$d/compile.log" 2>&1 ) || { tail -20 "$d/compile.log" >&2; exit 1; }
  disasm_dir "$d/out" "$d/javap.txt"
  find "$d/out" -name '*.class' | wc -l > "$d/nclasses"
}

if [[ $classes -eq 1 ]]; then
  [[ ${#args[@]} -eq 3 ]] || { echo "need: --classes <before> <after> <class-name>" >&2; exit 2; }
  for side in before after; do
    mkdir -p "$tmp/$side"
    src="${args[0]}"; [[ $side == after ]] && src="${args[1]}"
    javap -c -p -cp "$src" "${args[2]}" | normalize > "$tmp/$side/javap.txt"
    echo 1 > "$tmp/$side/nclasses"
  done
else
  [[ ${#args[@]} -eq 2 ]] || { sed -n '4,5p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
  compile "${args[0]}" before
  compile "${args[1]}" after
fi

count() { grep -c -E "$1" "$2" || true; }
printf '%-16s %8s %8s\n' "" before after
printf '%-16s %8s %8s\n' classes "$(cat "$tmp/before/nclasses")" "$(cat "$tmp/after/nclasses")"
for row in 'new|^ *[0-9]+: new ' 'anewarray|^ *[0-9]+: (a?newarray|multianewarray)' \
           'box|BoxesRunTime\.boxTo|java/lang/(Integer|Long|Double|Boolean|Float|Short|Byte|Character)\.valueOf' \
           'unbox|BoxesRunTime\.unboxTo' 'invokedynamic|^ *[0-9]+: invokedynamic' \
           'captured var|scala/runtime/[A-Za-z]+Ref' 'checkcast|^ *[0-9]+: checkcast' \
           'instanceof|^ *[0-9]+: instanceof' 'fields|^  (private|public|protected)[^(]*;$'; do
  name="${row%%|*}"; re="${row#*|}"
  for side in before after; do only_method < "$tmp/$side/javap.txt" > "$tmp/$side/sel.txt"; done
  printf '%-16s %8s %8s\n' "$name" "$(count "$re" "$tmp/before/sel.txt")" "$(count "$re" "$tmp/after/sel.txt")"
done
echo
diff -u --label before --label after "$tmp/before/sel.txt" "$tmp/after/sel.txt" || true
