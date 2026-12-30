---
name: zio-maint-release
description: >
  Publish one ZIO library release (zio/<lib>) from its draft GitHub release, after the maintainer's
  yes on that library and that exact version, then watch the release run and verify Maven Central,
  npm and the zio.dev notification. Only the maintainer starts this, by typing the command.
argument-hint: "<lib> [more libs]   e.g. zio-json zio-cache"
disable-model-invocation: true
allowed-tools: Read, Bash, Skill, AskUserQuestion
---

# zio-maint-release

Publish, watch, verify. Nothing else. Rules: `zio-maint-rules` §1: a release is the maintainer's action; this skill carries it out only for the library and version they confirm here.

## Rules

1. **Approval per library, on the exact version.** A yes for one library or version covers no other.
2. **No code work.** No commits, pushes, branches, PRs, builds, workflow dispatches, re-runs of release jobs, npm login, or zio.dev pin bumps without a separate explicit yes.
3. **The version comes from the draft.** Release Drafter resolves it from PR labels: `type: breaking` → major; `type: feature` → minor; `type: bug`, `maintenance`, `docs`, `dependencies`, `security` → patch. Read the draft body (the PR list) and confirm the bump matches what is in it. Most libraries have no CHANGELOG; the draft notes are the changelog.
   - zio/zio-sbt always bumps the patch number whatever the labels (its drafter has no version resolver). Draft holds a `feat` PR → tell the maintainer it ships as a patch; they choose.
4. **Target.** The draft's `targetCommitish` is the branch that gets tagged (`master`, `main`, `series/2.x`); the tag lands on that branch's head.

## Steps

1. **Ask** which libraries to publish (AskUserQuestion): per library show draft tag, branch, CI state of the branch head, number of PRs in the draft, known npm risk. Wait.
2. **Pre-checks**, per approved library. Any failure → report, stop for that library.
   - `gh release view <tag> -R zio/<lib> --json isDraft,tagName,targetCommitish,body` → `isDraft` true.
   - `git ls-remote --tags https://github.com/zio/<lib> <tag>` → prints nothing.
   - `git ls-remote https://github.com/zio/<lib> refs/heads/<branch>` → note the head SHA.
   - `gh run list -R zio/<lib> -b <branch> -L 5 --json workflowName,status,conclusion,headSha` → CI on that head SHA is green. Red or running → report; wait or skip as the maintainer says.
3. **Publish.** `gh release edit <tag> -R zio/<lib> --draft=false --latest`. Confirm `publishedAt` and that the tag points at the noted SHA.
4. **Watch.** `gh run list -R zio/<lib> -e release -L 3`. Jobs: `Release` (Maven) and `Release Docs` (npm). Runners can queue for minutes; look every 2–5 minutes with a background watcher. Failure → `gh run view <id> -R zio/<lib> --log-failed | tail -80`, report. **Never re-run a release job without a yes** (a re-run after a Maven publish fails with "already exists").
5. **Verify** → Skill `zio-maint-verify-release <lib> <version>`. Its Completeness line is the final gate.
6. **Report**, one line per step: approved or skipped, publish time and tag SHA, release run result, Maven, Release Docs, npm version and dist-tag, zio/zio PR, Completeness.

## Error signatures

- `E404` on the npm PUT → npm trusted publisher for `@zio.dev/<lib>` is missing. Maven may have succeeded. An owner must add it; report.
- Sonatype `429` / `502` → infra. Do not re-run; the maintainer decides.
- zio/zio `update-docs` got the previous version → npm lag race (library on zio-sbt older than 0.8.10). Report; recovery is the maintainer's.
- zio/zio `update-docs` cancelled → a push to `series/2.x` cancelled it. Report; a re-run needs a yes.

## Notes

- No draft and the maintainer wants a release: `gh release create <tag> -R zio/<lib> --target <default branch> --generate-notes`, with the version they confirm.
- A library without a docs publishing workflow has no npm step; say so instead of reporting a gap.
