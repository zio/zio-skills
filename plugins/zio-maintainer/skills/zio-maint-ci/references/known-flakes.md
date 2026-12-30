# Known flaky checks and infrastructure problems

A failure that matches an entry is probably not caused by the pull request. Policy: one re-run with the maintainer's yes; if it repeats, report it. Each entry has the date it was last confirmed; an entry older than about six months is a hint, not a fact: check the default branch.

| Repo | Job / step | Signature in the log | Kind | Last confirmed |
|---|---|---|---|---|
| any | any `apt` step | `Temporary failure resolving 'azure.archive.ubuntu.com'` | runner DNS outage | 2026-11 |
| any | Release / publish | Sonatype Central `429` (rate limit) or `502` on upload | infra; **never re-run a publish job without the maintainer** | 2026-11 |
| any | Release Docs | `E404` on the npm PUT | not a flake: the npm trusted publisher for `@zio.dev/<lib>` is missing; an owner must add it | 2026-11 |
| any | Lint, after a zio-sbt bump | `ciCheckGithubWorkflow` fails | not a flake: regenerate workflows with `sbt ciGenerateGithubWorkflow` | 2026-11 |
| zio-blocks | coverage step | coverage step fails while tests pass | flaky | 2026-11 |
| zio-schema | Native tests | `XmlCodecSpec` `NullPointerException` | flaky | 2026-11 |
| zio-schema | Native tests | `DeriveGenSpec` `ArrayIndexOutOfBoundsException` (izumi-reflect `TrivialLogger`) | flaky | 2026-11 |
| zio-schema | Native tests | process ends with signal 11, or glibc `malloc` abort, exit 134/139 | Scala Native runtime crash, flaky | 2026-11-25 |
| zio-http | `graal_graalvm@25` job | runs past 60 minutes | infra hang | 2026-12 |
| zio/zio | `ci` job of a `repository_dispatch` run | always fails | expected: judge that run by its `update-docs` job | 2026-12 |
| zio/zio | `update-docs` (dispatch run) | `cancelled`, "The operation was canceled." during `yarn add` | cancelled by a push to `series/2.x` in the same concurrency group; needs a re-run by the maintainer | 2026-12-07 |

## Adding an entry

Needs: repo, job, an exact log line, two run ids on unrelated changes, the date. No guesses: a failure seen once is "unknown", not "flaky".
