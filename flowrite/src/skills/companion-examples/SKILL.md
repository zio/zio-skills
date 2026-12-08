---
name: companion-examples
description: How to commission and verify a page's companion example files — the standalone runnable Scala a page pulls in with mdoc:embed or SourceFile.print. Use when a documentation page embeds example files rather than relying only on inline mdoc blocks.
---

# Companion Examples

A page's runnable examples come in two forms. **Inline** mdoc blocks compile as part of the page and
need nothing here. **Embedded** files — pulled in with `mdoc:embed:<path>` or `SourceFile.print` — are
real `.scala` files that must exist on disk before mdoc runs. The `examples` skill, mounted on the
builder, owns every rule about them.

Delegate the build to the `examples_builder` subagent with the `task` tool. It sees none of your
conversation, so name:

- the page path, since its code blocks are the only permitted source of example code,
- the page shape: `one-program` when the page ends with one program built from its sections (a
  "Putting It Together" section), `recipes` when its sections are independent options for one task,
  `reference` for a reference page,
- every `mdoc:embed:<path>` or `SourceFile.print` path the page declares, each of which must end up at
  exactly that path.

## Ordering

Commission the examples **before** mdoc verification. An `mdoc:embed:<path>` block fails outright when
the file it names is absent, so a page that embeds examples cannot pass mdoc until they exist.

For a module reference, prefer ONE module-level example set that exercises several types together over
one set per type — the cross-type workflow is what a module page is for.

## Verifying what came back

The delegation is done when:

- every `mdoc:embed:<path>` or `SourceFile.print` call in the page resolves to a real file,
- the builder ran every file and reported no output that contradicts the page — fix the page or the
  file for each difference it lists,
- everything the builder added beyond page code is named on the page (e.g. in the section's
  `<summary>` or the "Putting It Together" prose), and no section embeds a file the builder reported
  as "wrapper only".

If mdoc later reports an unresolved embed, the file is missing or at the wrong path — fix the path or
re-commission it rather than deleting the embed to make the page compile.
