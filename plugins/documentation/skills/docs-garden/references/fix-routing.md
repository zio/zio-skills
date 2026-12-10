# Who fixes what

Every finding goes to one skill or agent. Fix only what the user picked; one commit per group, with the
finding IDs in the commit message.

| Finding | Fixed by | How |
|---|---|---|
| Fact drift (reviewer finding) | `docs-fixer` agent | Pass the location and the reviewer's corrected statement exactly as written. Do not rephrase it. |
| Page-internal contradiction | `docs-fixer` agent | You compose the statement first: open the source, decide which side is right, write the literal replacement. |
| Wrong diagram | `docs-diagram` skill | For ASCII or Mermaid, `docs-fixer` with the corrected block is enough. An SVG is rebuilt as a light + dark pair. |
| Broken link, broken anchor | edit directly | Point the link at the page or heading that exists. If there is none, drop the link and keep the words. Never create the target. |
| Missing image | edit directly | Fix the path if the file exists elsewhere; otherwise report it as left for later. Do not draw a new picture in a garden run. |
| Not in a sidebar, sidebar id with no page, sidebar entry that jumps | `docs-integrate` skill for one page; `docs-sidebar-structure` when a section's order or grouping changes | Then build the site. |
| Index that misses a page | edit directly | Add the line in the index's existing style and order. |
| Orphan page (nothing links to it) | `docs-cross-linker` skill | Name the page; that skill adds inbound prose links. |
| Stale pin of the library's own artifact | edit directly | Replace the literal version with `@VERSION@`. |
| Stale pin of another artifact | edit directly | Set the version the library's own build uses for it; if the build does not use it, the latest release. Re-run mdoc if the block compiles. |
| Template pin | none in this repo | Report it for the template repo. Do not edit the template from this run. |
| Dead external link | edit directly | Use the page's new address if you found it; otherwise drop the link and keep the words. |
| Missing frontmatter | `docs-backfill-metadata` skill | One page per call. |
| Missing member on a reference page | `docs-add-missing-section` or `docs-enrich-section` skill | Usually a later run: these write prose. |
| Typos, garbled sentences | edit directly | Only the words the finding names. |
| Rendering problem | edit directly | Change the mdoc modifier (`mdoc:invisible:reset` for a scope reset, `mdoc` for output the text promises), or make a slow or random block fixed and short. Then mdoc. |
| Code that compiles but misleads | `docs-fixer` agent | Same as a fact finding. |
| Prose style | `docs-check-compliance` skill | Only if the user asks; not a garden finding. |

## Verifying the fixes

- **mdoc, one page at a time.** In most ZIO repos:
  ```bash
  sbt "docs/mdoc --in docs/<page>.md --out website/docs/<page>.md"
  ```
  Never a bare `sbt docs/mdoc`, which compiles the whole tree. The docs project and the output folder
  differ between repos: check the repo's `build.sbt` (`mdocIn`, `mdocOut`) before running it. The
  first run compiles every module the docs depend on, which takes minutes. The output folder is
  normally git-ignored; check `git status` afterwards and never commit mdoc output. When time or memory
  is short, compile first the pages whose `mdoc` blocks a fix changed. A whole scoped folder
  (`--in docs/<folder> --out website/docs/<folder>`) also works, once the first run is warm; it then
  warns `Unknown link` for every link that leaves the folder. Those are not breaks: the scanner's
  `broken-link` check is the authority on links.
- **Site build**, when a sidebar, a link or a file name changed: the build step of `docs-integrate`.
- **Scanner again** on the section. Each fixed candidate is gone and nothing new appears, except a fixed `version-pin` of another library, which stays a candidate and must now show the version you set.
- **Memory.** Run `free -g` before sbt or a site build. If under 4 GB is available, wait.
