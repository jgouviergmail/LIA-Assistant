/**
 * A spend ceiling's refusal has ONE wording, whichever road it took.
 *
 * Measured 2026-12-22: a refused POST read the translated sentence while the
 * same refusal arriving as an error event showed the server's technical
 * English in the toast and in the thread (« Usage limit exceeded:
 * absolute_cost »). The two chat sentences are named in `lib/spend-ceiling.ts`
 * alone: a road that words a ceiling asks `ceilingMessageKey`.
 */
import { describe, expect, it } from 'vitest';

import { isCommentLine, readSources } from '@/__tests__/source-scan';

const DOOR = 'lib/spend-ceiling.ts';

/** One of the two chat sentences of a spend ceiling, named by its key. */
const CEILING_SENTENCE = /errors\.chat\.(?:usage_limit_exceeded|instance_budget_exhausted)/;

const SOURCES = readSources(file => !file.isTest && /\.(ts|tsx)$/.test(file.relative));

/** Every line, outside prose and outside the door, that names a ceiling's sentence. */
function ceilingSentenceLines(files: readonly { relative: string; text: string }[]): string[] {
  return files
    .filter(file => file.relative !== DOOR)
    .flatMap(file =>
      file.text
        .split('\n')
        .map((line, index) => ({ line, at: `${file.relative}:${index + 1}` }))
        .filter(({ line }) => !isCommentLine(line) && CEILING_SENTENCE.test(line))
        .map(({ at, line }) => `${at}  ${line.trim()}`)
    );
}

describe('a spend ceiling is worded through one door', () => {
  it('finds a second wording (the guard sees what it guards)', () => {
    const fixture = [
      { relative: DOOR, text: "const a = 'errors.chat.usage_limit_exceeded';" },
      {
        relative: 'lib/elsewhere.ts',
        text:
          "toast.error(t('errors.chat.instance_budget_exhausted'));\n" +
          '// errors.chat.usage_limit_exceeded is named in the door\n' +
          "const other = t('errors.chat.connection_error');",
      },
    ];
    expect(ceilingSentenceLines(fixture)).toEqual([
      "lib/elsewhere.ts:1  toast.error(t('errors.chat.instance_budget_exhausted'));",
    ]);
  });

  it('reads the tree, the door included', () => {
    expect(SOURCES.length).toBeGreaterThan(1500);
    expect(SOURCES.map(file => file.relative)).toContain(DOOR);
  });

  it('names the two sentences in the door alone', () => {
    expect(
      ceilingSentenceLines(SOURCES),
      'Word a spend ceiling through ceilingMessageKey (lib/spend-ceiling.ts), never a key of your own.'
    ).toEqual([]);
  });
});
