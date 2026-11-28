/**
 * Control-radius guard — every control of the authenticated app wears ONE radius.
 *
 * The owner, 2026-11-24: « the filter field must use the same corners as the
 * buttons, so the screen reads as one; that holds for the whole application ».
 * Measured the same day over the JSX tree: the SMS search was a pill beside
 * 8 px buttons, small and large buttons were 6 px where the default one was
 * 8 px, a list's trigger 12 px, filter chips pills, chat search fields pills, a
 * dialog's close 12 px — six radii for one family of objects. The rule is now
 * one: a button of any size, an icon button, a field, a list, a search box and
 * a chip are `rounded-lg` (8 px), the radius `Button`, `Input`, `Textarea` and
 * `NativeSelect` already drew.
 *
 * What this reads: the design-system controls, followed by their IMPORT (an
 * alias cannot evade it), and the native fields a screen draws by hand
 * (`<input>` that is typed into, `<select>`, `<textarea>`). On those, a class
 * list may name `rounded-lg` (the radius itself) or `rounded-none` (a row laid
 * flush in a list); any other radius is refused unless DECLARED below with its
 * reason. Hand-drawn `<button>`s are too varied to sort by a rule (a content
 * card that opens a sheet is a surface, a calendar day is a circle): they were
 * swept by hand on 2026-11-24 and are not read here. The public site and the
 * World keep their own identities and are outside the scope.
 */

import path from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

import { readSources } from '@/__tests__/source-scan';

/** The controls of the design system, by the module under `src/` that exports them. */
const CONTROLS: Readonly<Record<string, readonly string[]>> = {
  'components/ui/button': ['Button'],
  'components/ui/input': ['Input'],
  'components/ui/textarea': ['Textarea'],
  'components/ui/native-select': ['NativeSelect'],
  'components/ui/select': ['SelectTrigger'],
  'components/ui/search-input': ['SearchInput'],
  'components/ui/filter-chip': ['FilterChip'],
};

/** Native fields drawn by hand; an `<input>` of these types is not a box one types into. */
const NATIVE_FIELDS = new Set(['input', 'select', 'textarea']);
const NOT_A_FIELD = new Set(['checkbox', 'radio', 'range', 'file', 'hidden']);

/** The radii a control may name: the radius itself, and a row laid flush in a list. */
const ALLOWED = new Set(['rounded-lg', 'rounded-none']);

/**
 * Every other radius on a control, declared with its reason. `file | <Tag> | token`.
 * Shrink-only: an entry whose control is gone fails the guard.
 */
const DECLARED: Readonly<Record<string, string>> = {
  'components/workbench/lights/ToneSection.tsx | input | [&::-webkit-color-swatch]:rounded-[7px]':
    'the colour swatch INSIDE an 8 px field with a 1 px edge: the inner corner is 7 px',
  'components/workbench/lights/ToneSection.tsx | input | [&::-moz-color-swatch]:rounded-[7px]':
    'the colour swatch INSIDE an 8 px field with a 1 px edge: the inner corner is 7 px',
};

/** The other identities: the public site, the guided showroom and the World. */
const OUT_OF_SCOPE: readonly RegExp[] = [
  /^components\/(landing|showroom|blog|changelog)\//,
  /^components\/faq\/PublicFAQContent\.tsx$/,
  /^features\/world\//,
  /^app\/\[lng\]\/(?!dashboard\/)/,
];

/** A radius class, with or without its variants: `rounded-md`, `sm:rounded-full`, `rounded`. */
const RADIUS = /^(?:\S*:)?rounded(?:-[^\s:]+)?$/;

/** The module under `src/` an import names, whether by the `@/` alias or by a relative path. */
function importedModule(importer: string, specifier: string): string {
  if (specifier.startsWith('@/')) return specifier.slice(2);
  if (!specifier.startsWith('.')) return specifier;
  return path.posix.join(path.posix.dirname(importer), specifier);
}

/** Every string a class expression can produce: its literals and template parts. */
function classStrings(node: ts.Node, into: string[]): void {
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
    into.push(node.text);
    return;
  }
  if (ts.isTemplateExpression(node)) {
    into.push(node.head.text, ...node.templateSpans.map(span => span.literal.text));
  }
  ts.forEachChild(node, child => classStrings(child, into));
}

interface Found {
  /** `file | <Tag> | token`: what a declaration names. */
  readonly key: string;
  /** `file:line`, for the report. */
  readonly at: string;
}

/** The local names a file gives the guarded controls it imports: `local → exported`. */
function guardedImports(relative: string, source: ts.SourceFile): Map<string, string> {
  const guarded = new Map<string, string>();
  for (const statement of source.statements) {
    if (!ts.isImportDeclaration(statement) || !ts.isStringLiteral(statement.moduleSpecifier)) {
      continue;
    }
    const exported = CONTROLS[importedModule(relative, statement.moduleSpecifier.text)];
    const bindings = statement.importClause?.namedBindings;
    if (!exported || !bindings || !ts.isNamedImports(bindings)) continue;
    for (const element of bindings.elements) {
      const original = (element.propertyName ?? element.name).text;
      if (exported.includes(original)) guarded.set(element.name.text, original);
    }
  }
  return guarded;
}

type JsxTag = ts.JsxOpeningElement | ts.JsxSelfClosingElement;

/** An attribute's value expression, when the element carries it. */
function attributeOf(node: JsxTag, name: string, source: ts.SourceFile): ts.Node | undefined {
  return node.attributes.properties
    .filter(ts.isJsxAttribute)
    .find(candidate => candidate.name.getText(source) === name)?.initializer;
}

/** The control an element is, by its import or as a native field, or null. */
function controlOf(
  node: JsxTag,
  guarded: ReadonlyMap<string, string>,
  source: ts.SourceFile
): string | null {
  const tag = node.tagName.getText(source);
  const imported = guarded.get(tag);
  if (imported) return imported;
  if (!NATIVE_FIELDS.has(tag)) return null;
  const type = attributeOf(node, 'type', source);
  const typed = type && ts.isStringLiteral(type) ? type.text : null;
  return tag === 'input' && typed && NOT_A_FIELD.has(typed) ? null : tag;
}

/** The radius classes of a class expression the rule refuses. */
function refusedRadii(className: ts.Node): string[] {
  const strings: string[] = [];
  classStrings(className, strings);
  return strings
    .join(' ')
    .split(/\s+/)
    .filter(token => RADIUS.test(token) && !ALLOWED.has(token));
}

/**
 * The radii a file's controls name, other than the one radius of a control.
 *
 * @param relative - The file, as the report names it.
 * @param text - Its TSX source.
 * @returns One entry per refused class, in source order.
 */
export function controlRadii(relative: string, text: string): Found[] {
  const source = ts.createSourceFile(
    relative,
    text,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX
  );
  const guarded = guardedImports(relative, source);
  const found: Found[] = [];
  const visit = (node: ts.Node): void => {
    if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
      const control = controlOf(node, guarded, source);
      const className = attributeOf(node, 'className', source);
      if (control && className) {
        const line = source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1;
        for (const token of refusedRadii(className)) {
          found.push({ key: `${relative} | ${control} | ${token}`, at: `${relative}:${line}` });
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

const SOURCES = readSources(
  file =>
    file.relative.endsWith('.tsx') &&
    !file.isTest &&
    !OUT_OF_SCOPE.some(scope => scope.test(file.relative))
);
const FOUND = SOURCES.flatMap(({ relative, text }) => controlRadii(relative, text));

describe('control-radius guard', () => {
  it('reads the application', () => {
    // A scope that matched nothing would make the guard pass vacuously.
    expect(SOURCES.length).toBeGreaterThan(500);
  });

  it('refuses a radius in every shape a class list gives it, on the controls it guards', () => {
    const sample = `
      import { Button as Press } from '@/components/ui/button';
      import { Input } from '../ui/input';
      export const A = () => (
        <>
          <Press className="rounded-full px-2" />
          <Input className={cn('h-10', open && 'sm:rounded-md')} />
          <select className={\`w-full rounded-xl \${tone}\`} />
          <input type="checkbox" className="rounded" />
          <textarea className="rounded-lg rounded-none" />
          <div className="rounded-full" />
        </>
      );`;
    expect(controlRadii('components/x/Sample.tsx', sample).map(item => item.key)).toEqual([
      'components/x/Sample.tsx | Button | rounded-full',
      'components/x/Sample.tsx | Input | sm:rounded-md',
      'components/x/Sample.tsx | select | rounded-xl',
    ]);
  });

  it('gives every control the one radius of a control', () => {
    const refused = FOUND.filter(item => !(item.key in DECLARED)).map(
      item => item.at + '  ' + item.key
    );
    expect(
      refused,
      'a control is `rounded-lg` (8 px): drop the class (the primitive draws it) or declare why here'
    ).toEqual([]);
  });

  it('declares no radius whose control is gone', () => {
    const present = new Set(FOUND.map(item => item.key));
    expect(Object.keys(DECLARED).filter(key => !present.has(key))).toEqual([]);
  });
});
