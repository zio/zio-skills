# How each ZIO docs site shows a diagram

What the merged diagram PRs of December 2026 did (zio/zio #11615-#11675, zio/zio-http #4471-#4491,
zio/zio-blocks #2049-#2068). Sites change: before you build, open the newest merged diagram on the
target site and copy what it does, and read `.github/workflows/` for the current checks.

## zio/zio (zio.dev) and zio/zio-http (ziohttp.com)

Files: `website/static/img/<name>-light.svg` and `website/static/img/<name>-dark.svg`.

Page: import once, after the front matter, then one `ThemedImage` per diagram. The caption is a plain
paragraph right under it.

```mdx
import ThemedImage from '@theme/ThemedImage';

<ThemedImage
  alt="Three fibers share a ReentrantLock made with fairness = true. ..."
  sources={{
    light: '/img/reentrantlock-handoff-light.svg',
    dark: '/img/reentrantlock-handoff-dark.svg',
  }}
/>

With a fair lock, the last `unlock` hands the lock straight to the fiber that has waited longest.
```

Look first: if the page already imports `ThemedImage`, do not import it again.

| | zio.dev | ziohttp.com |
|---|---|---|
| Corners | `rx="12"` cards, `rx="10"` chips | `rx="10"` |
| Text font | `Inter, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif` | same |
| Code font | `ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace` | `'JetBrains Mono', ` + the same stack |
| Colours | colour by role (`svg_pair.py`, profile `zio`) | neutral cards plus the site accent `--zh-accent` (`#0b7a50` / `#3ddc97`) from `website/src/css/custom.css` (profile `zio-http`) |
| Width | 760 | 760 |
| Mermaid | enabled, but no merged diagram uses it | not enabled: a `mermaid` fence shows as plain code |

## zio/zio-blocks (zioblocks.com)

Files: next to the page, in an `img/` folder of the page's own docs folder, for example
`docs/reference/streams/img/stream-calls-light.svg`. Not `website/static/img`: that folder is not in
the npm package `@zio.dev/zio-blocks`, so the zio.dev build would lose the picture.

Page: two Markdown images on consecutive lines, the same alt text on both:

```markdown
![A run has three phases. ...](./img/run-lifetime-light.svg#gh-light-mode-only)
![A run has three phases. ...](./img/run-lifetime-dark.svg#gh-dark-mode-only)
```

Never `ThemedImage` with `require('./img/x.svg')` here: the site's svgr loader turns a required `.svg`
into a React component, the `<img>` gets no `src`, and the picture is empty. The build still passes,
so no check catches it (#2049 and #2050 shipped empty images; #2051 fixed them).

The site hides the wrong theme with two CSS rules, already in `website/src/css/custom.css`. Add them
only if they are missing, and in the same PR, never in a PR that merges after the diagram:

```css
[data-theme='light'] img[src$='#gh-dark-mode-only'],
[data-theme='dark'] img[src$='#gh-light-mode-only'] {
  display: none;
}
```

Style: square corners (no `rx`), 1px box strokes, 2px arrows, the same two font stacks as zio.dev, the
site's own indigo neutrals (profile `zio-blocks` in `svg_pair.py`, values from `custom.css`). Dark
page background `#141a2e`. Mermaid: not enabled. Width: keep 760; merged pictures up to 1000 wide are
shrunk to the content column, and their text becomes small.

## Every site

- No background rectangle: the SVG is transparent and sits on the page colour.
- Root element `<svg ... role="img" aria-labelledby="title desc">` with `<title id="title">` (one
  line) and `<desc id="desc">` (the alt text). Unique ids if one page inlines two SVGs.
- `<img>` cannot load the page's web fonts, so the SVG falls back to the system font. Leave room:
  a label that just fits in your render can overflow on another machine.

## Checks a docs-only PR runs (December 2026)

| Repo | CI checks on a docs-only PR | Run locally before pushing |
|---|---|---|
| zio/zio | `changes`, `build-website`, `ci`, `license/cla` (lint and tests are skipped) | `sbt -J-Xmx3g --batch "set docs / mdoc / aggregate := false" "docs/mdoc --in <page> --out <tmp>/x.md" "++2.13; check"` |
| zio/zio-http | full Scala matrix, `Build website`, `Mima Check`, benchmarks, `license/cla` | `sbt ++2.13.18 fmtCheck` (two arguments, not one quoted string), mdoc on the page |
| zio/zio-blocks | `Build Docs`, `lint`, `testJVM`, `testJS`, `testExamples`, `ci`, `license/cla` | `sbt "++3.9.0; docs/mdoc --in <page> --out website/docs/<page>"`, `sbt "++2.13; check; headerCheckAll; ++3.9; check; headerCheckAll"` |

A Scala test job that fails on a docs-only PR is usually flaky: re-run it once, then report it.
