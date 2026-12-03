import { expect, it } from 'vitest';
import type { CommandState } from 'superdoc/ui';
import { nativeFormatting, nativeHighlight } from '../native-formatting';

function command(value: unknown): CommandState {
  return { value, enabled: true, active: false, supported: true };
}

it('reads the public structured style state rather than mislabelling a selected heading as normal text', () => {
  expect(
    nativeFormatting({
      'linked-style': command({ styleId: 'Heading2', styleName: 'heading 2' }),
      'text-align': command('center'),
    }).paragraph
  ).toMatchObject({ heading: 2, alignment: 'center' });
});

it('retains supported Word highlight names without inventing a color for a mixed or unknown value', () => {
  for (const value of ['yellow', 'green', 'cyan', 'magenta', 'none'])
    expect(nativeHighlight(value)).toBe(value);
  for (const value of [null, undefined, {}, 'mixed', '#ffff00'])
    expect(nativeHighlight(value)).toBeUndefined();
  expect(
    nativeFormatting({
      'text-align': command('justified'),
      'text-color': command('#123456'),
      'numbered-list': { ...command(null), active: true },
    })
  ).toMatchObject({
    formatting: { color: '123456' },
    paragraph: { alignment: 'both', list_kind: 'decimal' },
  });
  expect(
    nativeFormatting({ 'bullet-list': { ...command(null), active: true } }).paragraph.list_kind
  ).toBe('bullet');
  expect(
    nativeFormatting({
      'text-align': command('mixed'),
      'linked-style': command({ styleName: 'Custom' }),
    }).paragraph
  ).toMatchObject({ heading: 0, alignment: undefined });
});

it('reads numeric option values and refuses missing, mixed or malformed sizing', () => {
  expect(
    nativeFormatting({
      'font-size': command('14'),
      'line-height': command('1.5'),
    })
  ).toMatchObject({ formatting: { font_size: 14 }, paragraph: { line_spacing: 1.5 } });
  for (const value of ['', null, {}, 'auto', '-1', Infinity, NaN]) {
    expect(nativeFormatting({ 'font-size': command(value) }).formatting.font_size).toBeUndefined();
  }
});

it('reads the address of the link under the selection, and claims none where there is none', () => {
  expect(nativeFormatting({ link: command('https://example.org/a') }).link).toBe(
    'https://example.org/a'
  );
  for (const value of [null, undefined, '', '  ', {}, 1])
    expect(nativeFormatting({ link: command(value) }).link).toBeNull();
  expect(nativeFormatting({}).link).toBeNull();
});
