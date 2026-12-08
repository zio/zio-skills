import { defineSubagent, useSkill } from '@flue/runtime';
import { TIERS } from '../runtime/models.ts';
import examples from '../skills/examples/SKILL.md';
import instructions from './examples-builder.md';

/**
 * Companion-examples specialist. Builds one runnable, self-contained example file per page section
 * that has code to run (plus a complete example on a one-program page), following the project's own
 * examples layout, then runs each one with sbt and scala-cli and formats them via the parent's
 * sandbox shell. Every rule lives in the mounted `examples` skill, the body of the plugin's
 * `docs-examples`; examples-builder.md only orders the work.
 */
export function ExamplesBuilder() {
  useSkill(examples);
  return instructions;
}

export const examplesBuilder = defineSubagent({
  name: 'examples_builder',
  ...TIERS.examples,
  description:
    'Creates, runs and verifies the companion example files for a documentation page (one per section that has code to run, plus a complete example on one-program pages). Use after the draft exists.',
  agent: ExamplesBuilder,
});
