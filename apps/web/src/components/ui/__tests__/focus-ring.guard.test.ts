/**
 * Focus-ring guard — one ring says where the keyboard is.
 *
 * The owner, 2026-11-24: one ring everywhere. Measured that day, 155 controls drew the
 * design system's ring (`focus-visible:ring-2` in the ring colour) while some twenty others
 * drew a 1 px ring, a ring that also appeared under a mouse click (`focus:` where the
 * keyboard's `focus-visible:` was meant), or a translucent primary ring. A ring is now
 * `focus-visible:ring-2`; a text link that runs over several lines keeps its outline
 * (`focus-visible:outline-2`), the one shape that follows a wrapped line; a field that
 * holds its own focus treatment inside a composite control says so with `ring-0`.
 *
 * What is read: every string the code holds (literals and template parts, read through
 * TypeScript's parser), never a comment. Scope: the authenticated application; the public
 * site and the World keep their own identities.
 */

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

import { readSources } from '@/__tests__/source-scan';

/** The other identities, by their place in `src/`. */
const OUT_OF_SCOPE: readonly RegExp[] = [
  /^components\/(landing|showroom|blog|changelog)\//,
  /^components\/faq\/PublicFAQContent\.tsx$/,
  /^features\/world\//,
  /^app\/\[lng\]\/(?!dashboard\/)/,
];

/** A ring that shows on a click (`focus:ring…`), or a 1 px ring under the keyboard. */
const OFF_RING =
  /(?<![\w:-])(?:[a-z0-9[\]&_=-]+:)*(?:focus:ring(?:-[\w/[\].-]+)?|focus-visible:ring-1)(?![\w/.\]-])/g;

/** Every string the code holds (literals and template parts), never a comment. */
function codeStrings(text: string): string[] {
  const source = ts.createSourceFile(
    'source.tsx',
    text,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX
  );
  const found: string[] = [];
  const visit = (node: ts.Node): void => {
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      found.push(node.text);
      return;
    }
    if (ts.isTemplateExpression(node)) {
      found.push(node.head.text, ...node.templateSpans.map(span => span.literal.text));
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

/**
 * The off rings a text names.
 *
 * @param text - A file's source.
 * @returns Each off ring, in source order.
 */
export function offRings(text: string): string[] {
  return codeStrings(text).flatMap(literal => literal.match(OFF_RING) ?? []);
}

const SOURCES = readSources(
  file =>
    file.relative.endsWith('.tsx') &&
    !file.isTest &&
    !OUT_OF_SCOPE.some(scope => scope.test(file.relative))
);

describe('focus-ring guard', () => {
  it('reads the application', () => {
    // A scope that matched nothing would make the guard pass vacuously.
    expect(SOURCES.length).toBeGreaterThan(500);
  });

  it('finds an off ring in every shape it takes, and only those', () => {
    const sample = [
      'const a = "focus:outline-none focus:ring-2 focus:ring-ring";',
      "const b = 'sm:focus-visible:ring-1 focus-visible:ring-2 focus-visible:ring-ring';",
      'const c = `focus-within:ring-0 focus-visible:outline-2 hover:ring-1`;',
      '// focus:ring-primary-500 in a comment is history, not a class',
      "const d = cn('focus:ring-primary-500');",
    ].join('\n');
    expect(offRings(sample)).toEqual([
      'focus:ring-2',
      'focus:ring-ring',
      'sm:focus-visible:ring-1',
      'focus:ring-primary-500',
    ]);
  });

  it('draws the one ring of the design system', () => {
    const found = SOURCES.flatMap(({ relative, text }) =>
      offRings(text).map(ring => `${relative}: ${ring}`)
    );
    expect(
      found,
      'a focus ring is `focus-visible:ring-2` in the ring colour, never `focus:` nor 1 px'
    ).toEqual([]);
  });
});
