/**
 * Busy-look guard — a control on its way looks on its way, never refused.
 *
 * `Button` and `FilterChip` draw their own refusing look, and never on a busy control
 * (`aria-disabled:not-aria-busy:*`, `aria-busy:cursor-wait`): a Button saying its act is on its
 * way sets `aria-disabled` AND `aria-busy`. A call site that adds its own `aria-disabled:*`
 * classes dims that busy control and gives it the `not-allowed` cursor (measured in Chromium
 * 2026-11-27: opacity 0.6 and `not-allowed` where the primitive alone draws 1 and `wait`). So a
 * Button that can be busy — an `isLoading` attribute, or the props `usePressedButton` spreads —
 * and a FilterChip with `busy` carry no `aria-disabled:` class of their own. The scan reads the
 * JSX tree (TypeScript's parser), the IMPORT of each tag, and the local constants a class name
 * reads.
 */

import path from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

import { readSources } from '@/__tests__/source-scan';

/** The primitives that draw their own refusing look, and the attribute saying they are busy. */
const BUSY_ATTRIBUTE: Readonly<Record<string, string>> = {
  'components/ui/button': 'isLoading',
  'components/ui/filter-chip': 'busy',
  'components/ui/leaving-button': 'isLoading',
  'components/ui/retry-button': 'busy',
};

const PRIMITIVE_EXPORT: Readonly<Record<string, string>> = {
  'components/ui/button': 'Button',
  'components/ui/filter-chip': 'FilterChip',
  'components/ui/leaving-button': 'LeavingButton',
  'components/ui/retry-button': 'RetryButton',
};

function importedModule(importer: string, specifier: string): string {
  if (specifier.startsWith('@/')) return specifier.slice(2);
  if (!specifier.startsWith('.')) return specifier;
  return path.posix.join(path.posix.dirname(importer), specifier);
}

/** Every string a class name reads: its literals, and those of the local constants it names. */
function classTexts(expression: ts.Node, constants: ReadonlyMap<string, ts.Expression>): string[] {
  const texts: string[] = [];
  const seen = new Set<string>();
  const visit = (node: ts.Node) => {
    if (ts.isStringLiteralLike(node)) texts.push(node.text);
    else if (ts.isIdentifier(node) && constants.has(node.text) && !seen.has(node.text)) {
      seen.add(node.text);
      const held = constants.get(node.text);
      if (held) visit(held);
    }
    ts.forEachChild(node, visit);
  };
  visit(expression);
  return texts;
}

function constantsOf(source: ts.SourceFile): Map<string, ts.Expression> {
  const constants = new Map<string, ts.Expression>();
  const visit = (node: ts.Node) => {
    if (
      ts.isVariableDeclaration(node) &&
      ts.isIdentifier(node.name) &&
      node.initializer &&
      ts.isVariableDeclarationList(node.parent) &&
      (node.parent.flags & ts.NodeFlags.Const) !== 0
    ) {
      constants.set(node.name.text, node.initializer);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return constants;
}

/**
 * Every busy-capable Button or FilterChip of a file whose class name carries its own
 * `aria-disabled:` look.
 *
 * @param relative - The file, as the report names it.
 * @param text - Its TSX source.
 * @returns `file:line <Tag>`, one per element, in source order.
 */
export function busyControlsWithTheirOwnRefusingLook(relative: string, text: string): string[] {
  const source = ts.createSourceFile(
    relative,
    text,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX
  );
  const busyAttributeOf = new Map<string, string>();
  for (const statement of source.statements) {
    if (!ts.isImportDeclaration(statement) || !ts.isStringLiteral(statement.moduleSpecifier)) {
      continue;
    }
    const importedFrom = importedModule(relative, statement.moduleSpecifier.text);
    const attribute = BUSY_ATTRIBUTE[importedFrom];
    const bindings = statement.importClause?.namedBindings;
    if (!attribute || !bindings || !ts.isNamedImports(bindings)) continue;
    for (const element of bindings.elements) {
      const imported = (element.propertyName ?? element.name).text;
      if (imported === PRIMITIVE_EXPORT[importedFrom])
        busyAttributeOf.set(element.name.text, attribute);
    }
  }
  if (busyAttributeOf.size === 0) return [];
  const constants = constantsOf(source);
  const found: string[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
      const tag = node.tagName.getText(source);
      const busyAttribute = busyAttributeOf.get(tag);
      if (busyAttribute) {
        const properties = node.attributes.properties;
        // A spread may carry it: `{...press(id, act)}` is how `usePressedButton` says busy.
        const mayBeBusy = properties.some(
          property =>
            ts.isJsxSpreadAttribute(property) ||
            (ts.isJsxAttribute(property) && property.name.getText(source) === busyAttribute)
        );
        const className = properties.find(
          property => ts.isJsxAttribute(property) && property.name.getText(source) === 'className'
        );
        const initializer =
          className && ts.isJsxAttribute(className) ? className.initializer : undefined;
        const ownLook =
          initializer !== undefined &&
          classTexts(initializer, constants).some(value => value.includes('aria-disabled:'));
        if (mayBeBusy && ownLook) {
          const line = source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1;
          found.push(`${relative}:${line} <${tag}>`);
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

const SOURCES = readSources(file => file.relative.endsWith('.tsx') && !file.isTest).filter(file =>
  file.text.includes('aria-disabled:')
);

describe('a control on its way looks on its way', () => {
  it('reads the tree it guards', () => {
    expect(SOURCES.length).toBeGreaterThan(10);
  });

  it('refuses a busy-capable Button or FilterChip that draws its own refusing look', () => {
    const found = SOURCES.flatMap(file =>
      busyControlsWithTheirOwnRefusingLook(file.relative, file.text)
    );

    expect(found).toEqual([]);
  });
});

describe('the scan reads imports, attributes and constants', () => {
  const scan = (text: string) => busyControlsWithTheirOwnRefusingLook('fixture.tsx', text);

  it('sees a busy Button dimmed by its call site', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const Save = ({ saving }: { saving: boolean }) => (
        <Button isLoading={saving} className="w-full aria-disabled:opacity-60" />
      );
    `;
    expect(scan(text)).toEqual(['fixture.tsx:4 <Button>']);
  });

  it('sees the look through a constant and a pressed button’s spread', () => {
    const text = `
      import { Button as Act } from '@/components/ui/button';
      const INERT = 'aria-disabled:cursor-not-allowed';
      export const Start = ({ press }: { press: () => object }) => (
        <Act {...press()} className={INERT} />
      );
    `;
    expect(scan(text)).toEqual(['fixture.tsx:5 <Act>']);
  });

  it('sees the wrappers that draw a busy Button too', () => {
    const text = `
      import { RetryButton } from '@/components/ui/retry-button';
      export const Again = ({ reading }: { reading: boolean }) => (
        <RetryButton busy={reading} onRetry={() => {}} className="aria-disabled:opacity-50" />
      );
    `;
    expect(scan(text)).toEqual(['fixture.tsx:4 <RetryButton>']);
  });

  it('leaves a Button that is never busy, and a raw button, to their own look', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const Arrows = ({ first }: { first: boolean }) => (
        <>
          <Button aria-disabled={first} className="aria-disabled:opacity-50" />
          <button isLoading className="aria-disabled:opacity-50" />
        </>
      );
    `;
    expect(scan(text)).toEqual([]);
  });
});
