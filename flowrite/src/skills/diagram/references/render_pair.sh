#!/usr/bin/env bash
# Render a light + dark SVG pair side by side, each on its site's page background, to one PNG.
# Then LOOK at the PNG: the checks in svg_pair.py cannot see overlaps or cramped labels.
#
#   render_pair.sh <dir> <name> [dark-background]   ->  <dir>/<name>-preview.png
#
# Dark backgrounds: zio.dev #1b1b1d (the default), zioblocks.com #141a2e. Light is #ffffff.
# Needs chromium (or google-chrome) on PATH. Close other browsers first if memory is short.
set -euo pipefail
dir=$(cd "$1" && pwd)
name=$2
dark_bg=${3:-#1b1b1d}
browser=$(command -v chromium || command -v chromium-browser || command -v google-chrome) \
  || { echo "no chromium or google-chrome on PATH" >&2; exit 1; }
html="$dir/$name-preview.html"
cat >"$html" <<EOF
<!DOCTYPE html><html><body style="margin:0;display:flex">
<div style="background:#ffffff;padding:24px"><img src="$name-light.svg"></div>
<div style="background:$dark_bg;padding:24px"><img src="$name-dark.svg"></div>
</body></html>
EOF
w=$(grep -o -m1 'width="[0-9.]*"' "$dir/$name-light.svg" | tr -dc '0-9.' | cut -d. -f1)
h=$(grep -o -m1 'height="[0-9.]*"' "$dir/$name-light.svg" | tr -dc '0-9.' | cut -d. -f1)
"$browser" --headless=old --disable-gpu --hide-scrollbars --window-size=$((2 * w + 96)),$((h + 48)) \
  --screenshot="$dir/$name-preview.png" "file://$html" >/dev/null 2>&1
rm "$html"
echo "wrote $dir/$name-preview.png"
