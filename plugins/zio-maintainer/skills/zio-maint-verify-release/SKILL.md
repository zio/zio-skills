---
name: zio-maint-verify-release
description: >
  Read-only check that a ZIO library release is complete: the GitHub release is published, every
  Maven Central module and every npm docs package (@zio.dev/<lib>) is live at the new version, and
  zio/zio was told to update zio.dev. Use for "did the release go out?", "is zio-json 1.2.0 on
  Maven?", "verify the release", or after zio-maint-release. Never publishes, re-runs or dispatches.
argument-hint: "<lib> [version]   e.g. zio-sbt 0.8.11"
allowed-tools: Bash
---

# zio-maint-verify-release

Read-only. `gh` and `curl` only (not `npm view`: it caches). Rules: `zio-maint-rules` §4.

Arguments: `$ARGUMENTS` = `<lib> [version]`. No `lib` → ask. No `version` → the latest published GitHub release of `zio/<lib>`; say which you picked. Registries use the version without `v`; the tag is `v<version>`.

## Checks

1. **GitHub.** `gh release view v<version> -R zio/<lib> --json isDraft,tagName,publishedAt,targetCommitish` → must be published. Tag SHA: `git ls-remote --tags https://github.com/zio/<lib> v<version>`; compare with the head of `targetCommitish` at release time. Note any newer draft (not a failure).
2. **Release run.** `gh run list -R zio/<lib> -e release -L 3 --json databaseId,conclusion,headBranch,createdAt`; for this tag's run, job conclusions (`gh run view <id> -R zio/<lib> --json jobs`). Failed job → `gh run view <id> -R zio/<lib> --log-failed | tail -40`.
3. **Maven: enumerate, do not assume.** Module list from `build.sbt` and from the listing `https://repo1.maven.org/maven2/dev/zio/` (artifactIds starting with the library name); flag a module in one list but not the other. Per artifactId: the previous version's pom and the new one's (`.../<artifact>/<v>/<artifact>-<v>.pom`, HTTP code).
   - 200 on previous, not 200 on new → **gap**.
   - 404 on both → pre-existing; report, not a failure.
   - `000` (timeout) → check again before calling it missing.
   Also `maven-metadata.xml` `<latest>`/`<release>` of one main artifact.
4. **npm: every package.** Packages = the `+ <package>@<version>` lines of the Release Docs job (`gh run view <id> -R zio/<lib> --log | grep -E '\+ @'`); default `@zio.dev/<lib>`. Per package: `curl -s https://registry.npmjs.org/<url-encoded-name>` → `time["<version>"]` exists; report `dist-tags`. A prerelease is `latest` only when no stable release holds it. The registry can lag about a minute: retry once after 60 s before reporting a gap.
5. **zio/zio notification.** `gh run list -R zio/zio -e repository_dispatch -L 5 --json databaseId,createdAt,conclusion` → the run created just after Release Docs. In its `update-docs` job log `package_version="..."` must equal the version, and that job must have succeeded (ignore its `ci` job: it always fails on `repository_dispatch`). Then `gh pr list -R zio/zio --search "<lib> in:title" --state all -L 3` → report the PR number and state. Never act on it.
   - Old version in `package_version` → npm lag race (libraries on zio-sbt older than 0.8.10).
   - `update-docs` cancelled → a push to `series/2.x` cancelled it (same concurrency group).
   - `private-key input must be set` → zio/zio's GitHub App secret was empty for that run.

## Report

One line per check, then the gate line:

`Completeness: Maven <n>/<total> at <v>, npm <n>/<total> at <v>, GitHub OK|DRAFT, zio/zio PR #<n> <state>` and every gap by name.

A gap is reported, never fixed here: no re-runs, no publishing, no zio.dev pin bump without the maintainer's yes.
