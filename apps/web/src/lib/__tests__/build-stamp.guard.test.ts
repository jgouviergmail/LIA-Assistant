/**
 * Every production build stamps itself, or the freshness watch is inert in silence.
 *
 * A page compares the stamp inlined in its bundle with the one its server names
 * (`lib/page-freshness.ts`). A build that stamps nothing compares nothing: no test
 * fails, no page is ever told it is stale, and the defect this closes comes back
 * unseen. The guard reads the instruction that builds the production bundle and
 * holds it to three facts: the stamp is computed by the build itself (a constant
 * would name every build alike), it is exported (a shell variable never reaches
 * `next build`), and both come before every build of that instruction.
 */

import fs from 'node:fs';
import path from 'node:path';

import { describe, expect, it } from 'vitest';

const DOCKERFILE = path.resolve(__dirname, '../../../Dockerfile.prod');
const BUILD = 'pnpm run build';

/** A Dockerfile's instructions, comments dropped and continuation lines joined. */
function instructions(dockerfile: string): string[] {
  const joined: string[] = [];
  let open = '';
  for (const line of dockerfile.split(/\r?\n/)) {
    if (line.trimStart().startsWith('#')) continue;
    const continued = line.trimEnd().endsWith('\\');
    open += continued ? `${line.trimEnd().slice(0, -1)} ` : line;
    if (continued) continue;
    if (open.trim()) joined.push(open.trim());
    open = '';
  }
  return joined;
}

/** Why the bundle would be built without a stamp of its own; empty when it gets one. */
function unstampedBuilds(dockerfile: string): string[] {
  const builds = instructions(dockerfile).filter(
    instruction => instruction.startsWith('RUN ') && instruction.includes(BUILD)
  );
  if (builds.length === 0) return ['no instruction builds the bundle'];
  return builds.flatMap(instruction => {
    const before = instruction.slice(0, instruction.indexOf(BUILD));
    return [
      /\bNEXT_PUBLIC_BUILD_STAMP="?\$\(/.test(before)
        ? null
        : 'the stamp is not computed before the build',
      /\bexport\s+NEXT_PUBLIC_BUILD_STAMP\b/.test(before)
        ? null
        : 'the stamp is not exported before the build',
    ].filter(problem => problem !== null);
  });
}

const STAMPED = [
  'RUN NEXT_PUBLIC_BUILD_STAMP="$(date -u +%Y%m%dT%H%M%SZ)"; \\',
  '    export NEXT_PUBLIC_BUILD_STAMP; \\',
  '    # a comment between two lines of the instruction',
  '    if [ "$TARGETARCH" != "$BUILDARCH" ]; then \\',
  '      NEXT_BUILD_CPUS=1 pnpm run build; \\',
  '    else \\',
  '      pnpm run build; \\',
  '    fi',
].join('\n');

describe('the production build stamps itself', () => {
  it('holds the Dockerfile that builds the bundle', () => {
    expect(unstampedBuilds(fs.readFileSync(DOCKERFILE, 'utf8'))).toEqual([]);
  });

  it('accepts a stamp computed and exported before every build', () => {
    expect(unstampedBuilds(STAMPED)).toEqual([]);
    expect(
      unstampedBuilds('RUN export NEXT_PUBLIC_BUILD_STAMP="$(date -u +%s)" && pnpm run build')
    ).toEqual([]);
  });

  it.each([
    {
      said: 'a build with no stamp',
      dockerfile: 'RUN if [ -n "$TARGETARCH" ]; then pnpm run build; else pnpm run build; fi',
      problems: [
        'the stamp is not computed before the build',
        'the stamp is not exported before the build',
      ],
    },
    {
      said: 'a stamp the shell keeps to itself',
      dockerfile: 'RUN NEXT_PUBLIC_BUILD_STAMP="$(date -u +%s)"; pnpm run build',
      problems: ['the stamp is not exported before the build'],
    },
    {
      said: 'a constant, which names every build alike',
      dockerfile: 'RUN export NEXT_PUBLIC_BUILD_STAMP=release; pnpm run build',
      problems: ['the stamp is not computed before the build'],
    },
    {
      said: 'a stamp that comes after the build',
      dockerfile:
        'RUN pnpm run build; NEXT_PUBLIC_BUILD_STAMP="$(date -u +%s)"; export NEXT_PUBLIC_BUILD_STAMP',
      problems: [
        'the stamp is not computed before the build',
        'the stamp is not exported before the build',
      ],
    },
    {
      said: 'a stamp set by another instruction, which the build never sees',
      dockerfile:
        'RUN NEXT_PUBLIC_BUILD_STAMP="$(date -u +%s)"; export NEXT_PUBLIC_BUILD_STAMP\nRUN pnpm run build',
      problems: [
        'the stamp is not computed before the build',
        'the stamp is not exported before the build',
      ],
    },
    {
      said: 'a Dockerfile that builds nothing, so that the guard never passes for no case',
      dockerfile: 'FROM scratch\nRUN echo "nothing to build"',
      problems: ['no instruction builds the bundle'],
    },
  ])('refuses $said', ({ dockerfile, problems }) => {
    expect(unstampedBuilds(dockerfile)).toEqual(problems);
  });
});
