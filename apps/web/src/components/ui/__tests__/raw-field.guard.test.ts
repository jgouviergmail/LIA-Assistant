/**
 * Raw-field guard — a field of the application is drawn by the field primitives.
 *
 * The owner, 2026-11-24: controls redrawn by hand go. Measured that day, 18 native fields
 * (`<input>`, `<select>`, `<textarea>`) were drawn by hand outside `components/ui`, each with
 * its own height, ground, edge and focus (some with none: the browser's own outline). A field
 * now goes through `Input`, `Textarea`, `NativeSelect` or `SearchInput`, which draw the
 * height, the ground, the corners, the focus ring and the label's gap once.
 *
 * What may stay native is DECLARED below with its reason: the chat's compact fields, laid in
 * the measured geometry of its header, composer and cards, and the in-row commitment editor
 * (a row is not a form, `apps/web/CLAUDE.md`). Each entry states how many native fields the
 * file holds; that number may only go down, and a file left with none must leave the list.
 *
 * What is read: the JSX tree (TypeScript's parser), so a comment or a string never counts.
 * An `<input>` that is not typed into (a checkbox, a radio, a slider, a file, a colour, a
 * hidden value) is not a field here. Scope: the authenticated application; the public site
 * (its living maps included), the guides, the debug instrument and the World keep their own.
 */

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

import { readSources } from '@/__tests__/source-scan';

/** The other identities, by their place in `src/`, and the primitives themselves. */
const OUT_OF_SCOPE: readonly RegExp[] = [
  /^components\/(landing|showroom|blog|changelog|guides|debug|maps|ui)\//,
  /^components\/faq\/PublicFAQContent\.tsx$/,
  /^features\/world\//,
  /^app\/\[lng\]\/(?!dashboard\/)/,
];

const FIELDS = new Set(['input', 'select', 'textarea']);
/** An `<input>` of these types is not a box one types into. */
const NOT_A_FIELD = new Set(['checkbox', 'radio', 'range', 'file', 'hidden', 'color']);

const CHAT = 'a compact field of the chat, laid in the measured geometry of';

/** File → its reason and how many native fields it holds (shrink-only). */
const DECLARED: Readonly<Record<string, { reason: string; max: number }>> = {
  'components/chat/ChatInput.tsx': {
    reason: 'the composer’s text area draws no frame: the composer itself is the field',
    max: 1,
  },
  'components/chat/ChatWorkspaceToolbar.tsx': { reason: `${CHAT} the chat header`, max: 1 },
  'components/chat/search/ChatSearchBar.tsx': { reason: `${CHAT} the chat header`, max: 1 },
  'components/chat/HitlActionCard.tsx': { reason: `${CHAT} a confirmation card`, max: 1 },
  'components/chat/ResponseFeedbackButtons.tsx': {
    reason: `${CHAT} the feedback row under an answer`,
    max: 1,
  },
  'components/commitments/CommitmentEditor.tsx': {
    reason: 'the in-row micro-editor keeps its dense captions and fields: a row is not a form',
    max: 2,
  },
};

/** The `type` an `<input>` names as a literal, or null when it names none or an expression. */
function literalType(node: ts.JsxOpeningLikeElement): string | null {
  for (const attribute of node.attributes.properties) {
    if (!ts.isJsxAttribute(attribute) || attribute.name.getText() !== 'type') continue;
    const value = attribute.initializer;
    if (value && ts.isStringLiteral(value)) return value.text;
    return null;
  }
  return null;
}

/**
 * How many native fields a TSX source draws by hand.
 *
 * @param name - The file's name.
 * @param text - Its source.
 * @returns The count of `<input>` typed into, `<select>` and `<textarea>` elements.
 */
export function nativeFields(name: string, text: string): number {
  const source = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  let count = 0;
  const visit = (node: ts.Node): void => {
    if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
      const tag = node.tagName.getText(source);
      if (FIELDS.has(tag) && !(tag === 'input' && NOT_A_FIELD.has(literalType(node) ?? ''))) {
        count += 1;
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return count;
}

const SOURCES = readSources(
  file =>
    file.relative.endsWith('.tsx') &&
    !file.isTest &&
    !file.relative.includes('.test.') &&
    !OUT_OF_SCOPE.some(scope => scope.test(file.relative))
);
const FOUND = new Map(
  SOURCES.map(({ relative, text }) => [relative, nativeFields(relative, text)] as const).filter(
    ([, count]) => count > 0
  )
);

describe('raw-field guard', () => {
  it('reads the application', () => {
    // A scope that matched nothing would make the guard pass vacuously.
    expect(SOURCES.length).toBeGreaterThan(600);
  });

  it('counts the fields one types into, never a checkbox, a comment or a string', () => {
    const sample = [
      'export const A = () => (',
      '  <form>',
      '    {/* <input type="text" /> */}',
      '    <input type="checkbox" />',
      '    <input type="color" />',
      '    <input type="search" />',
      '    <input value={v} />',
      '    <input type={kind} />',
      '    <select><option /></select>',
      '    <textarea />',
      '    <Input />',
      '  </form>',
      ');',
      "const s = '<textarea />';",
    ].join('\n');
    expect(nativeFields('sample.tsx', sample)).toBe(5);
  });

  it('draws every field through the primitives, but the native ones declared', () => {
    const refused = [...FOUND].flatMap(([file, count]) => {
      const declared = DECLARED[file];
      if (!declared) return [`${file}: ${count}`];
      return count > declared.max ? [`${file}: ${count} > ${declared.max}`] : [];
    });
    expect(
      refused,
      'draw the field with `Input`, `Textarea`, `NativeSelect` or `SearchInput`; declare a native one here with its reason'
    ).toEqual([]);
  });

  it('declares nothing that no longer holds a native field, nor more than it holds', () => {
    const stale = Object.entries(DECLARED).flatMap(([file, { max }]) => {
      const held = FOUND.get(file) ?? 0;
      return held === max ? [] : [`${file}: declared ${max}, holds ${held}`];
    });
    expect(stale, 'lower the number (or remove the entry) when a file loses a field').toEqual([]);
  });
});
