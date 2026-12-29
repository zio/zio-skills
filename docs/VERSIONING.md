# Versioning

This repo ships five things that change at different speeds, so each has its **own version** and its **own release**.

| Component | What it is | Version lives in | Git tag |
|---|---|---|---|
| `zio-skills` | The `zio-skills` plugin: `zio-knowledge`, `zio-blocks-knowledge`, `zio-http-knowledge` (they ship together, so they share one version) | `plugins/zio-skills/.claude-plugin/plugin.json`, the `zio-skills` entry in `.claude-plugin/marketplace.json`, `.cursor-plugin/plugin.json`, `gemini-extension.json`, root `package.json` | `zio-skills-vX.Y.Z` |
| `documentation` | The `documentation` plugin (docs-writing skills, agents) | `plugins/documentation/.claude-plugin/plugin.json`, the `documentation` entry in `.claude-plugin/marketplace.json` | `documentation-vX.Y.Z` |
| `zio-perf-review` | The `zio-perf-review` plugin (skills for performance review of zio/zio pull requests) | `plugins/zio-perf-review/.claude-plugin/plugin.json`, the `zio-perf-review` entry in `.claude-plugin/marketplace.json` | `zio-perf-review-vX.Y.Z` |
| `zio-maintainer` | The `zio-maintainer` plugin (skills and one agent for maintainers of the zio organization: review, CI, releases) | `plugins/zio-maintainer/.claude-plugin/plugin.json`, the `zio-maintainer` entry in `.claude-plugin/marketplace.json` | `zio-maintainer-vX.Y.Z` |
| `flowrite` | The Node workflow tool in `flowrite/` | `flowrite/package.json` | `flowrite-vX.Y.Z` |

## Rules

1. **Format.** `X.Y.Z`, no suffix. While `X` is `0`: bump `Y` when a skill/feature is added or behaviour changes, bump `Z` for fixes and wording only.
2. **Bump only what changed.** A release of one component never touches another component's files.
3. **Nobody edits version files by hand.** `scripts/bump-version.sh <component> X.Y.Z` is the only writer. It updates every file in the table row, and nothing else.
4. **Check at any time:** `./show-versions.sh` prints every component and its files, and exits non-zero if the files of one component disagree.
5. **The tag is the release.** The tag `<component>-vX.Y.Z` must point at the commit where all files of that component say `X.Y.Z`. The tag is created when the GitHub release is published, never by hand.

## How a release happens (GitHub)

1. Actions → **Release - prepare** → choose the component, enter `X.Y.Z`. It refuses a version whose tag already exists, runs the bump script, checks the files agree, and opens a PR on branch `release-<component>-X.Y.Z` titled `chore: release <component> X.Y.Z`. For the first release of a new component, enter the version its files already carry: the PR then has one commit and no file change.
2. Review and merge that PR (a human merges).
3. **Release - publish** runs on the merge. It creates a **draft** GitHub release `<component>-vX.Y.Z` targeting the merge commit. Its notes list only commits that touched that component's paths since the previous tag of the same component.
4. Edit the notes if wanted, then publish the draft. Publishing creates the tag.
5. Verify: `gh release view <component>-vX.Y.Z`, `git ls-remote --tags origin '<component>-v*'`, `./show-versions.sh`.

Release PRs are the only commits that change version numbers. Feature PRs must not.
