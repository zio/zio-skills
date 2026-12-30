#!/usr/bin/env bash
# Cheap checks for every plugin in this marketplace. Run before opening a pull request; CI runs it too.
#   1. every JSON manifest parses, and each marketplace entry has a matching plugin.json
#   2. ./show-versions.sh agrees
#   3. every SKILL.md and agent file has frontmatter with name + description; a skill's name is its folder
#   4. every ${CLAUDE_PLUGIN_ROOT}/... path and every `references/...`, `scripts/...` path a skill names exists
#   5. script test suites named tests/test_*.py pass
# Needs: bash, jq, python3 (standard library only).
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

fail=0
err() { echo "  ✗ $*"; fail=1; }

echo "1. JSON manifests"
for f in .claude-plugin/marketplace.json plugins/*/.claude-plugin/plugin.json; do
  jq -e . "$f" >/dev/null 2>&1 || err "$f is not valid JSON"
done
while IFS=$'\t' read -r name source; do
  manifest="$source/.claude-plugin/plugin.json"
  if [ ! -f "$manifest" ]; then err "marketplace entry '$name': $manifest is missing"; continue; fi
  [ "$(jq -r .name "$manifest")" = "$name" ] || err "$manifest: name is not '$name'"
  [ "$(basename "$source")" = "$name" ] || err "marketplace entry '$name': folder is $(basename "$source")"
done < <(jq -r '.plugins[] | [.name, .source] | @tsv' .claude-plugin/marketplace.json)
for d in plugins/*/; do
  n=$(basename "$d")
  jq -e --arg n "$n" '.plugins[] | select(.name == $n)' .claude-plugin/marketplace.json >/dev/null \
    || err "plugins/$n is not listed in .claude-plugin/marketplace.json"
done

echo "2. Versions"
./show-versions.sh >/dev/null || err "./show-versions.sh reports a mismatch"

echo "3. Frontmatter and 4. paths"
python3 - <<'PY' || fail=1
import glob, os, re, sys

bad = 0
def err(msg):
    global bad
    bad = 1
    print(f"  ✗ {msg}")

def frontmatter(path):
    text = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        err(f"{path}: no frontmatter block")
        return None, text
    keys = {}
    current = None
    for line in m.group(1).splitlines():
        km = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if km:
            current = km.group(1)
            keys[current] = km.group(2).strip()
        elif current and line.startswith((" ", "\t")):
            keys[current] += " " + line.strip()
        elif line.strip():
            err(f"{path}: cannot read frontmatter line: {line!r}")
    return keys, text[m.end():]

def clean(v):
    return re.sub(r'^[>|][+-]?\s*', "", v or "").strip().strip('"\'')

for path in sorted(glob.glob("plugins/*/skills/*/SKILL.md")):
    keys, body = frontmatter(path)
    if keys is None:
        continue
    folder = os.path.basename(os.path.dirname(path))
    name = clean(keys.get("name"))
    if name != folder:
        err(f"{path}: name '{name}' is not the folder name '{folder}'")
    desc = clean(keys.get("description"))
    if len(desc) < 40:
        err(f"{path}: description is missing or too short to trigger on")
    if len(desc) > 1024:
        err(f"{path}: description is longer than 1024 characters ({len(desc)})")
    plugin_root = path.split("/skills/")[0]
    skill_dir = os.path.dirname(path)
    for ref in set(re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", body)):
        if not os.path.exists(os.path.join(plugin_root, ref.rstrip("."))):
            err(f"{path}: ${{CLAUDE_PLUGIN_ROOT}}/{ref} does not exist")
    for ref in set(re.findall(r"`((?:references|scripts)/[\w./-]+)`", body)):
        if not os.path.exists(os.path.join(skill_dir, ref)):
            err(f"{path}: `{ref}` does not exist in the skill folder")

for path in sorted(glob.glob("plugins/*/agents/*.md")):
    keys, _ = frontmatter(path)
    if keys is None:
        continue
    stem = os.path.splitext(os.path.basename(path))[0]
    if clean(keys.get("name")) != stem:
        err(f"{path}: name is not the file name '{stem}'")
    if len(clean(keys.get("description"))) < 40:
        err(f"{path}: description is missing or too short")
    plugin_root = path.split("/agents/")[0]
    for skill in [s.strip() for s in clean(keys.get("skills", "")).split(",") if s.strip()]:
        if not os.path.exists(os.path.join(plugin_root, "skills", skill, "SKILL.md")):
            err(f"{path}: mounted skill '{skill}' does not exist in this plugin")

sys.exit(bad)
PY

echo "5. Script tests"
while IFS= read -r t; do
  python3 "$t" >/dev/null 2>&1 || err "$t fails (run it to see why)"
done < <(find plugins -path '*/scripts/tests/test_*.py' | sort)

if [ "$fail" -ne 0 ]; then echo "FAILED"; exit 1; fi
echo "OK"
