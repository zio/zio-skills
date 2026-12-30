#!/usr/bin/env bash
# Print the version of every component and fail if one component's files disagree.
# See docs/VERSIONING.md.
cd "$(dirname "${BASH_SOURCE[0]}")"

status=0

check() {
  local component="$1"; shift
  local versions=()
  echo "$component"
  while (( $# )); do
    local label="$1" value="$2"; shift 2
    printf '  %-62s %s\n' "$label" "$value"
    versions+=("$value")
  done
  if [ "$(printf '%s\n' "${versions[@]}" | sort -u | wc -l)" -ne 1 ]; then
    echo "  ✗ MISMATCH in $component"
    status=1
  fi
}

mp() { jq -r ".plugins[] | select(.name == \"$1\") | .version" .claude-plugin/marketplace.json; }
jv() { jq -r '.version' "$1"; }

check zio-skills \
  plugins/zio-skills/.claude-plugin/plugin.json "$(jv plugins/zio-skills/.claude-plugin/plugin.json)" \
  ".claude-plugin/marketplace.json (zio-skills)" "$(mp zio-skills)" \
  .cursor-plugin/plugin.json "$(jv .cursor-plugin/plugin.json)" \
  gemini-extension.json "$(jv gemini-extension.json)" \
  package.json "$(jv package.json)"

check documentation \
  plugins/documentation/.claude-plugin/plugin.json "$(jv plugins/documentation/.claude-plugin/plugin.json)" \
  ".claude-plugin/marketplace.json (documentation)" "$(mp documentation)"

check zio-perf-review \
  plugins/zio-perf-review/.claude-plugin/plugin.json "$(jv plugins/zio-perf-review/.claude-plugin/plugin.json)" \
  ".claude-plugin/marketplace.json (zio-perf-review)" "$(mp zio-perf-review)"

check zio-maintainer \
  plugins/zio-maintainer/.claude-plugin/plugin.json "$(jv plugins/zio-maintainer/.claude-plugin/plugin.json)" \
  ".claude-plugin/marketplace.json (zio-maintainer)" "$(mp zio-maintainer)"

check flowrite \
  flowrite/package.json "$(jv flowrite/package.json)"

exit $status
