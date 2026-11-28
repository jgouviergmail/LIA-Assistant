/**
 * Surface-radius guard — a panel wears one of two corners: the surface's or the block's.
 *
 * The owner, 2026-11-24: « two surface radii, not six ». Measured that day over the JSX tree,
 * the panels drawn by hand (an element that is not a control and holds an edge or a ground)
 * wore six corners: 4, 6, 8, 12, 14 and 16 px, often side by side on one screen (230 sites in
 * 159 files were moved). The rule is now two:
 *
 * - a SURFACE (a card, a page's panel, a dialog) wears the card's 14 px, `rounded-surface`;
 * - a BLOCK inside a surface (a framed row, a notice, a preview) wears 8 px, `rounded-lg`, the
 *   controls' own corner.
 *
 * Also allowed, each for the reason the design guide gives: `rounded-full` (a token, a badge,
 * an avatar, a dot), `rounded-none` (a row laid flush), and `rounded-xl` on a FLOATING surface
 * around controls (a menu, a tip, a floating bar: 8 px plus its 4 px inset), recognised by its
 * position (`absolute`, `fixed`) or by a Radix `…Content`. A skeleton's shape is the `Skeleton`
 * primitive's and is not read. Anything else is DECLARED below with its reason; a declaration
 * nothing needs any more fails the guard.
 *
 * Whether a panel is a surface or a block is a judgement this guard cannot make: it holds the
 * vocabulary to two corners, the review holds the choice between them. Scope: the authenticated
 * application; the public site, the guides, the debug instrument and the World keep their own,
 * and the answer cards are `styles/lia-cards-craft.css`'s.
 */

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

import { readSources } from '@/__tests__/source-scan';

const OUT_OF_SCOPE: readonly RegExp[] = [
  /^components\/(landing|showroom|blog|changelog|guides|debug|maps)\//,
  /^components\/faq\/PublicFAQContent\.tsx$/,
  /^features\/world\//,
  /^app\/\[lng\]\/(?!dashboard\/)/,
];

/** Elements that are controls or content, not panels: their corners are other rules'. */
const NOT_PANELS = new Set([
  'Button',
  'Input',
  'Textarea',
  'NativeSelect',
  'SelectTrigger',
  'SearchInput',
  'FilterChip',
  'OptionCard',
  'Badge',
  'Skeleton',
  'button',
  'input',
  'select',
  'textarea',
  'a',
  'Link',
  'label',
  'summary',
  'img',
  'Image',
  'kbd',
  'code',
  'mark',
  'video',
  'iframe',
  'svg',
  'circle',
  'rect',
]);

/** A corner class, any variant, any side: `rounded-xl`, `sm:rounded-tr-none`, `rounded`. */
const RADIUS = /^(?:[\w-]+:)*rounded(?:-(?:[trbl]|tl|tr|bl|br|[se]|ss|se|es|ee))?(?:-(\S+))?$/;
/** An edge or a ground: what makes a box a panel. */
const EDGE =
  /^(?:[\w-]+:)*(?:border(?:-[trblxy])?|border-(?:border|input|primary|muted)(?:\/\d+)?|bg-(?:card|muted|background|secondary|accent|popover)(?:\/\d+)?)$/;
const FLOATING = /^(?:[\w-]+:)*(?:absolute|fixed)$/;
const SKELETON = /^(?:[\w-]+:)*animate-pulse$/;

/** The corners a panel may wear wherever it stands. */
const ALLOWED = new Set(['surface', 'lg', 'full', 'none']);

const BUBBLE =
  'a chat bubble keeps its 12 px with the corner nearest the avatar squared (design guide)';

/** `file | corner` → why this panel keeps another corner. Shrink-only. */
const DECLARED: Readonly<Record<string, string>> = {
  'components/chat/ChatMessage.tsx | rounded-xl': BUBBLE,
  'components/chat/ChatMessage.tsx | mobile:rounded-tr-xl': BUBBLE,
  'components/chat/WaitingMessageBubble.tsx | rounded-xl': BUBBLE,
  'components/chat/BrowserScreenshotOverlay.tsx | rounded-xl': BUBBLE,
  'components/chat/BrowserScreenshotOverlay.tsx | mobile:rounded-tr-xl': BUBBLE,
  'components/settings/FontSizeSettings.tsx | rounded-xl':
    'the text-size preview draws a chat bubble, at the bubble’s corner',
  'components/chat/ChatInput.tsx | rounded-xl':
    'the composer on a phone: a 4 px inset around 8 px controls, the menus’ concentric corner',
  'components/psyche/PsycheHistory.tsx | rounded-xl':
    'a segmented control’s group: a 4 px inset around 8 px segments, the concentric corner',
  'components/writing/WordTextColor.tsx | rounded-sm':
    'a colour swatch IS the colour: its small corner is the swatch’s, not a panel’s',
  'components/ui/skill-badge.tsx | rounded':
    'the chat’s skill badge, a documented deviation of the design system (its own small corner)',
};

/** The class strings an expression holds, literals and template parts alike. */
function classStrings(node: ts.Node | undefined, found: string[]): void {
  if (!node) return;
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
    found.push(node.text);
    return;
  }
  if (ts.isTemplateExpression(node)) {
    found.push(node.head.text);
    node.templateSpans.forEach(span => found.push(span.literal.text));
  }
  ts.forEachChild(node, child => classStrings(child, found));
}

/** The corners a panel names that it may not wear here. */
function refusedCorners(tokens: readonly string[], floating: boolean): string[] {
  if (!tokens.some(token => EDGE.test(token)) || tokens.some(token => SKELETON.test(token))) {
    return [];
  }
  return tokens.filter(token => {
    const corner = RADIUS.exec(token);
    if (!corner) return false;
    const size = corner[1] ?? 'base';
    if (ALLOWED.has(size)) return false;
    return !(size === 'xl' && floating);
  });
}

/**
 * Every `file | corner` a source's panels wear outside the two corners.
 *
 * @param name - The file's name, relative to `src/`.
 * @param text - Its source.
 * @returns The refused corners, keyed like {@link DECLARED}.
 */
export function panelCorners(name: string, text: string): string[] {
  const kind = name.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const source = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, kind);
  const refused = new Set<string>();
  const read = (strings: readonly string[], floatingTag: boolean) => {
    const tokens = strings.join(' ').split(/\s+/);
    const floating = floatingTag || tokens.some(token => FLOATING.test(token));
    refusedCorners(tokens, floating).forEach(corner => refused.add(`${name} | ${corner}`));
  };
  const visit = (node: ts.Node): void => {
    if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
      const tag = node.tagName.getText(source);
      for (const attribute of node.attributes.properties) {
        if (
          ts.isJsxAttribute(attribute) &&
          attribute.name.getText(source) === 'className' &&
          !NOT_PANELS.has(tag)
        ) {
          const strings: string[] = [];
          classStrings(attribute.initializer, strings);
          read(strings, tag.endsWith('Content'));
        }
      }
    } else if (
      (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) &&
      !ts.isJsxAttribute(node.parent) &&
      !isInsideJsxAttribute(node)
    ) {
      // A class list held in a constant or a variant table.
      read([node.text], false);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return [...refused];
}

function isInsideJsxAttribute(node: ts.Node): boolean {
  for (let current: ts.Node | undefined = node.parent; current; current = current.parent) {
    if (ts.isJsxAttribute(current)) return true;
  }
  return false;
}

const SOURCES = readSources(
  file =>
    (file.relative.endsWith('.tsx') || file.relative.endsWith('.ts')) &&
    !file.isTest &&
    !file.relative.includes('.test.') &&
    !OUT_OF_SCOPE.some(scope => scope.test(file.relative))
);
const FOUND = SOURCES.flatMap(({ relative, text }) => panelCorners(relative, text));

describe('surface-radius guard', () => {
  it('reads the application', () => {
    // A scope that matched nothing would make the guard pass vacuously.
    expect(SOURCES.length).toBeGreaterThan(800);
  });

  it('reads a panel’s corner wherever its classes are written, and only a panel’s', () => {
    const sample = [
      "const ROW = 'flex rounded-md border px-3';",
      "const TAG = 'rounded-md text-xs';",
      'export const A = () => (',
      '  <div className="rounded-xl border bg-card p-4">',
      '    <div className="absolute z-50 rounded-xl border bg-popover p-1" />',
      '    <div className="h-4 rounded-md bg-muted animate-pulse" />',
      '    <Button className="rounded-md border" />',
      '    <section className={`rounded-2xl ${tone} border`} />',
      '    <div className="rounded-surface border"><p className="rounded-lg bg-muted" /></div>',
      '  </div>',
      ');',
    ].join('\n');
    expect(panelCorners('x.tsx', sample).sort()).toEqual([
      'x.tsx | rounded-2xl',
      'x.tsx | rounded-md',
      'x.tsx | rounded-xl',
    ]);
  });

  it('keeps every panel to the surface’s corner or the block’s, but the ones declared', () => {
    const refused = FOUND.filter(key => !(key in DECLARED));
    expect(
      refused,
      'a card, a page’s panel or a dialog: `rounded-surface`; a block inside one: `rounded-lg`'
    ).toEqual([]);
  });

  it('declares nothing that no panel needs any more', () => {
    const held = new Set(FOUND);
    expect(Object.keys(DECLARED).filter(key => !held.has(key))).toEqual([]);
  });
});
