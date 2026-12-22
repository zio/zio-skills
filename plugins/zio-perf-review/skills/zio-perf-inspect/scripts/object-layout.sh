#!/usr/bin/env bash
# Print the field layout and instance size of JVM classes with JOL (Java Object Layout).
#
# Usage: object-layout.sh <classpath> <class-name> [<class-name> ...]
#
#   <classpath>  class directories and jars, ':'-separated, that contain the classes and what they
#                need to load (for zio: the classes dir or zio jar, plus scala-library)
#
# To compare a change, run it once on the base build and once on the head build and diff the output.
# Needs jol-core: taken from the coursier cache, or fetched with `cs fetch org.openjdk.jol:jol-core:0.17`.
# Sizes depend on the JVM (compressed references, compact headers): the first line printed is the
# `java -version` used, quote it with the numbers. JVM flags go in JOL_JAVA_OPTS, for example
#   JOL_JAVA_OPTS=-XX:+UseCompactObjectHeaders object-layout.sh ...   (JDK 25 or newer)
#   JOL_JAVA_OPTS=-XX:-UseCompressedOops       object-layout.sh ...   (heaps over about 32 GB)
# A field removed under the default layout can save nothing under another: run the modes that matter.
set -euo pipefail
[[ $# -ge 2 ]] || { sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
cp="$1"; shift
jol="$(find "${COURSIER_CACHE:-$HOME/.cache/coursier}" -name 'jol-core-*.jar' 2>/dev/null | sort -V | tail -1)"
if [[ -z "$jol" ]] && command -v cs >/dev/null; then jol="$(cs fetch org.openjdk.jol:jol-core:0.17 | grep jol-core | head -1)"; fi
[[ -n "$jol" ]] || { echo "jol-core jar not found; run: cs fetch org.openjdk.jol:jol-core:0.17" >&2; exit 1; }
tmp="$(mktemp -d "${TMPDIR:-/tmp}/layout.XXXXXX")"; trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/Layout.java" <<'JAVA'
import org.openjdk.jol.info.ClassLayout;
public class Layout {
  public static void main(String[] names) throws Exception {
    for (String n : names)
      System.out.println(ClassLayout.parseClass(Class.forName(n, false, Layout.class.getClassLoader())).toPrintable());
  }
}
JAVA
# shellcheck disable=SC2086  # JOL_JAVA_OPTS holds several flags, split on purpose
java -version 2>&1 | head -1
[[ -z "${JOL_JAVA_OPTS:-}" ]] || echo "JVM flags: $JOL_JAVA_OPTS"
java ${JOL_JAVA_OPTS:-} -cp "$jol:$cp" "$tmp/Layout.java" "$@" 2>&1 | grep -v '^# WARNING\|^WARNING'
