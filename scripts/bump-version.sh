#!/usr/bin/env bash
# Set the version of ONE component in every file that carries it.
# Usage: scripts/bump-version.sh <zio-skills|documentation|zio-perf-review|zio-maintainer|flowrite> X.Y.Z
# See docs/VERSIONING.md for the rule.
set -euo pipefail

component="${1:-}"
version="${2:-}"
if [[ ! "$component" =~ ^(zio-skills|documentation|zio-perf-review|zio-maintainer|flowrite)$ ]] || [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Usage: $0 <zio-skills|documentation|zio-perf-review|zio-maintainer|flowrite> X.Y.Z" >&2
  exit 1
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."

set_json_version() {
  local file="$1" filter="$2"
  jq "$filter" "$file" > "$file.tmp" && mv "$file.tmp" "$file"
}

# sed, not jq: jq would reformat one-line arrays such as "keywords".
set_package_version() {
  sed -i -E "s/^(  \"version\": )\"[^\"]+\"/\1\"$version\"/" "$1"
}

case "$component" in
  zio-skills)
    set_json_version plugins/zio-skills/.claude-plugin/plugin.json ".version = \"$version\""
    set_json_version .cursor-plugin/plugin.json ".version = \"$version\""
    set_json_version gemini-extension.json ".version = \"$version\""
    set_json_version .claude-plugin/marketplace.json "(.plugins[] | select(.name == \"zio-skills\") | .version) = \"$version\""
    set_package_version package.json
    ;;
  documentation)
    set_json_version plugins/documentation/.claude-plugin/plugin.json ".version = \"$version\""
    set_json_version .claude-plugin/marketplace.json "(.plugins[] | select(.name == \"documentation\") | .version) = \"$version\""
    ;;
  zio-perf-review)
    set_json_version plugins/zio-perf-review/.claude-plugin/plugin.json ".version = \"$version\""
    set_json_version .claude-plugin/marketplace.json "(.plugins[] | select(.name == \"zio-perf-review\") | .version) = \"$version\""
    ;;
  zio-maintainer)
    set_json_version plugins/zio-maintainer/.claude-plugin/plugin.json ".version = \"$version\""
    set_json_version .claude-plugin/marketplace.json "(.plugins[] | select(.name == \"zio-maintainer\") | .version) = \"$version\""
    ;;
  flowrite)
    set_package_version flowrite/package.json
    ;;
esac

echo "Bumped $component to $version"
