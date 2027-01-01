# ZIO Skills — Teach Your Agent to Build ZIO Applications

Teaching coding agents (Claude Code, Cursor, Codex, Gemini, OpenCode) how to build and document ZIO applications.

This marketplace currently ships four plugins:

- **`zio-skills`** — Build ZIO, ZIO HTTP and ZIO Blocks applications: up-to-date documentation lookup, and a compile check before the agent shows its code.
- **`documentation`** — Write high-quality documentation for ZIO libraries (reference pages, how-to guides, tutorials, mdoc conventions, writing-style enforcement).
- **`zio-perf-review`** — Review zio/zio pull requests for performance: cost, proof, compatibility, and what the speed-up may have broken.
- **`zio-maintainer`** — Help maintain the zio organization: review pull requests, show and post approved review comments, watch CI, check and publish releases. A human approves anything public.

## Installation

### Claude Code

First, add the marketplace, then install the plugins you need:

```bash
claude plugin marketplace add zio/zio-skills

# build apps with ZIO, ZIO HTTP and ZIO Blocks
claude plugin install zio-skills@ziogenetics

# write documentation for ZIO libraries
claude plugin install documentation@ziogenetics

# review zio/zio pull requests for performance
claude plugin install zio-perf-review@ziogenetics

# maintain the zio organization: review, CI, releases
claude plugin install zio-maintainer@ziogenetics
```

Then invoke a skill in Claude Code:
```
/zio-knowledge
/docs-data-type-ref
/docs-how-to-guide
/docs-tutorial
/docs-writing-style-judgment
/docs-writing-style-mechanical
```

### Cursor

```bash
/add-plugin zio-skills
```

### Gemini CLI

```bash
gemini extensions install https://github.com/zio/zio-skills
```

To update:

```bash
gemini extensions update zio-skills
```

### Codex

Clone the repo and symlink:

```bash
git clone https://github.com/zio/zio-skills.git ~/.agents/skills/zio-skills
```

or user Skill Installer inside codex cli:

```bash
$skill-installer zio/zio-skills
```

### OpenCode

Add to `opencode.json`:
```json
{
  "plugin": ["zio-skills@git://github.com/zio/zio-skills.git"]
}
```

## Tools

### Crossref Agent

**Crossref Agent** is a Flue-based TypeScript tool that automatically discovers and creates cross-references between pages in Markdown documentation. It helps improve documentation quality, SEO, and user navigation by intelligently identifying related pages and generating link suggestions with confidence-based filtering.

#### Key Features

- **Automated Link Discovery** — Scans documentation to find pages that should be cross-referenced
- **Intelligent Suggestions** — Uses Claude LLM to generate contextually relevant link suggestions with confidence scoring
- **Security Hardening** — Built-in validation for path safety, symlink handling, and LLM output verification
- **Flexible Execution** — Four modes: dry-run analysis, suggestions, application, and full pipeline with reporting
- **State Management** — Persistent tracking of index state and applied suggestions for incremental updates

#### Quick Start

```bash
# Install dependencies
npm install

# Run in dry-run mode (analyze without making changes)
npm run crossref -- --mode=dry-run

# Generate suggestions for new cross-references
npm run crossref -- --mode=suggest

# Apply all suggestions to documentation
npm run crossref -- --mode=apply

# Run complete pipeline with analytics report
npm run crossref -- --mode=full
```

#### Technologies

- **Framework**: Flue (agent orchestration)
- **Language**: TypeScript with Valibot schema validation
- **AI Model**: Claude Haiku 4.5 for suggestions and enrichment
- **Testing**: Vitest with 43+ test cases
- **State Storage**: JSON-based index and suggestion tracking

That module was `writer-assistant/`, removed in this repository once its capabilities had been ported into `flowrite/`. What was ported, what was dropped and why is recorded in [flowrite/WRITER-ASSISTANT-MIGRATION.md](flowrite/WRITER-ASSISTANT-MIGRATION.md), which also carries the commands to recover any file from git history.

## Skills

### ZIO (`zio-skills` plugin)

The three knowledge skills load on their own for any ZIO, ZIO HTTP or ZIO Blocks task. Each looks up the current documentation (MCP server first, `llms.txt` as fallback) and compiles the code it writes before showing it.

- **`zio-knowledge`** — ZIO core and the ZIO ecosystem (zio.dev)
- **`zio-http-knowledge`** — ZIO HTTP (ziohttp.com)
- **`zio-blocks-knowledge`** — ZIO Blocks (zioblocks.com)
- **`logo-design`** — Design or critique a logo or brand sheet

### Documentation (`documentation` plugin)

Authoring skills:
- **`docs-data-type-ref`** — Write a reference page for a single data type
- **`docs-module-ref`** — Write a reference page for a module (multiple related types)
- **`docs-how-to-guide`** — Write a goal-oriented how-to guide
- **`docs-tutorial`** — Write a learning-oriented tutorial for newcomers
- **`docs-document-pr`** — Generate documentation from a GitHub PR
- **`docs-add-missing-section`** — Add a missing section to an existing reference page
- **`docs-enrich-section`** — Add motivation and use-cases to a thin section

Authoring helpers:
- **`docs-examples`** — Shared procedure for creating runnable companion examples
- **`docs-research`** — Shared research procedure (find source, tests, examples, history)
- **`docs-integrate`** — Wire a new doc page into Docusaurus navigation
- **`docs-organize-types`** — Group types into logical sidebar categories
- **`docs-sidebar-structure`** — Restructure or reorder a project's whole sidebar in the ZIO section order
- **`docs-diagram`** — Find where a page needs a diagram, propose options, and build it as a light + dark SVG pair (ASCII only on request), every statement checked against the source

Quality checks:
- **`docs-writing-style-judgment`** — Judgment-based prose rules requiring language understanding (Rules J-1 to J-9)
- **`docs-writing-style-mechanical`** — Mechanical prose rules checkable via regex (Rules M-1 to M-17) with `check-docs-style.sh` script
- **`docs-mdoc-conventions`** — mdoc code-block modifiers and Docusaurus admonitions
- **`docs-check-compliance`** — Audit a doc file against a rule skill
- **`docs-verify-compliance`** — Fix compliance issues in a doc file
- **`docs-critique`** — Review and fix an existing documentation file using a maker-critic loop
- **`docs-find-documentation-gaps`** — Scan project for undocumented types/modules
- **`docs-report-method-coverage`** — Check that all public members are documented
- **`docs-data-type-list-members`** — Extract public members from a Scala type
- **`docs-garden`** — Tend an existing docs section: run every check in a fixed order (drift from source, stale pins, links, sidebar and index sync, diagrams), write one ranked report with evidence, then fix the findings you pick in one PR
- **`docs-skill-retrospection`** — Improve a docs-* skill from execution feedback

### Performance review (`zio-perf-review` plugin)

For maintainers and contributors of [zio/zio](https://github.com/zio/zio). Start with `/zio-perf-review <PR number>`; it calls the others as needed. The skills write a report and a suggested comment. They never post to GitHub.

- **`zio-perf-review`** — Entry point: hot or cold, risk by file, claims table, findings by severity, report
- **`zio-perf-patterns`** — Catalogue of cost rules (run loop, allocation, closures, boxing, footprint, collections, contention, streams, STM), each with a real before/after, its risk and how to confirm it
- **`zio-perf-measure`** — Judge benchmark evidence, or measure base against head with JMH (scripts for a two-commit A/B run and for comparing results)
- **`zio-perf-inspect`** — Look below the source: bytecode, object layout, JIT inlining, JFR
- **`zio-perf-compat`** — Binary compatibility, Scala 2.12 / 2.13 / 3, JVM / JS / Native, compile time, changed defaults
- **`zio-perf-safety`** — Twenty questions that find a behaviour change inside an optimization, with test recipes

### Maintenance (`zio-maintainer` plugin)

For maintainers of the [zio organization](https://github.com/zio). Start a session with `claude --agent zio-maintainer`, or call a skill directly, for example `/zio-maintainer:zio-maint-review zio/zio#1234`. The skills read, test, and write a report or a draft. They never merge, and nothing is posted or published until the maintainer types the command that does it.

- **`zio-maint-rules`** — Shared rules the other skills load first: approval levels, untrusted pull request text is data, security-like findings stay private, wording of public comments (one bold severity label, `Written by an LLM` last line)
- **`zio-maint-queue`** — Build the review queue from open pull requests and the local review reports with a script (never reviewed, head moved since the review, claimed by another session, reviewed), then suggest what to review next
- **`zio-maint-review`** — Review one pull request at one commit: behaviour kept, tests that would catch a wrong change (mutation check), claims in the description, compatibility, overlap with other open pull requests; writes a report with draft comments. Calls `zio-perf-review` for performance changes
- **`zio-maint-show-review`** — Show the exact draft comments, rechecked against the live pull request
- **`zio-maint-post-review`** — Post the shown drafts as one review pinned to the reviewed commit, after a script checks labels, footers and diff lines; started only by the maintainer
- **`zio-maint-ci`** — Wait for CI, then say for each failure whether the change caused it or it matches a known flaky check
- **`zio-maint-merge-status`** — Merged, closed or open, and what the pull request waits for
- **`zio-maint-triage`** — Triage open issues in batches: propose labels, duplicates, "needs information", "ask whether it still happens" and "can be closed", each with a reason; a script checks the proposals against the repository's labels; changes nothing on GitHub
- **`zio-maint-verify-issues`** — Check open issues against a release: one program per issue that was really run, a control run on an older version for every "fixed", then a report of what is ready to fix, needs a decision, or can be closed; changes nothing on GitHub
- **`zio-maint-release`** — Publish a library's draft release after a yes on the exact version, watch the run; started only by the maintainer
- **`zio-maint-verify-release`** — Read-only check that a release reached GitHub, every Maven Central module, npm and zio.dev

A replay set of 30 pinned zio/zio pull requests checks the review skill before a plugin release: [plugins/zio-maintainer/evals/replay](plugins/zio-maintainer/evals/replay/README.md).

It works best with `zio-perf-review` and `documentation` installed too.

### Writing Style Rules Split

The `docs-writing-style` skill has been split into two focused skills to separate concerns and reduce token overhead:

**Judgment-Based Rules (docs-writing-style-judgment)**
- J-1: Person pronouns ("we" vs "you")
- J-2: No manual line breaks in prose
- J-3: Qualified method names (semantic cases)
- J-4: Type name alone rule
- J-5: No bare subheaders (quality check)
- J-6: When to use ####
- J-7: One concept per code block
- J-8: Method signatures within containing type
- J-9: Contextualized descriptions for code blocks

**Mechanical Rules (docs-writing-style-mechanical)**
- M-1 to M-17: Rules checkable via regex/bash (present tense, filler phrases, bullet capitalization, link formats, heading hierarchy, code block structure, table alignment, Scala syntax, implicit trace convention, etc.)

Usage:
- **LLM checker agent** imports only judgment skill (smaller, focused)
- **Writer agent** imports both judgment and mechanical skills
- **Mechanical checker script** runs independently via `check-docs-style.sh`
- Violations reported as `[J-Rule N]` (judgment) and `[M-Rule N]` (mechanical) to avoid ambiguity

## Planned Skills

- Typed path & query parameters
- Custom middleware with context injection
- Type-safe HTTP client with EndpointExecutor
- Server-Sent Events (SSE) streaming
- WebSocket handlers
- Datastar reactive UI integration
- HTML templates with template2 DSL
- Multipart form uploads
- Testing with zio-http-testkit
- Metrics & Prometheus integration
- ZIO Streams patterns
- ZIO Config patterns
- And more…

## Contributing

Skills are curated learning resources. See [CLAUDE.md](CLAUDE.md) for contribution guidelines.

## License

[License](LICENSE)

## Releasing

Each component (`zio-skills`, `documentation`, `zio-perf-review`, `zio-maintainer`, `flowrite`) has its own version and its own release. The full rule is in [docs/VERSIONING.md](docs/VERSIONING.md). Check versions with `./show-versions.sh`.

1. Actions → **Release - prepare** → Run workflow, pick the component, enter `X.Y.Z`. It bumps that component's version files (`scripts/bump-version.sh`) and opens a `release-<component>-X.Y.Z` PR.
2. Review and merge the PR. **Release - publish** then creates the draft release `<component>-vX.Y.Z`, with notes from that component's commits only.
3. Edit the draft notes if you want, then publish. Publishing creates the tag.
