import type { NativeParagraph, WordFormatting, WordParagraphFormatting } from '@/types/writing';
import type { CSSProperties } from 'react';

export interface WordRange {
  start: number;
  end: number;
}

/** Only validated property values are written; document markup never enters HTML. */
export function wordInlineStyle(format: WordFormatting): CSSProperties {
  return {
    fontWeight: format.bold == null ? '' : format.bold ? '700' : '400',
    fontStyle: format.italic == null ? '' : format.italic ? 'italic' : 'normal',
    textDecorationLine: [format.underline && 'underline', format.strike && 'line-through']
      .filter(Boolean)
      .join(' '),
    fontSize: format.font_size ? `${format.font_size}pt` : '',
    color: format.color ? `#${format.color}` : '',
    backgroundColor: format.highlight && format.highlight !== 'none' ? format.highlight : '',
    verticalAlign:
      format.vertical === 'subscript'
        ? 'sub'
        : format.vertical === 'superscript'
          ? 'super'
          : 'baseline',
  };
}

function points(value?: number | null) {
  return value == null ? '' : `${value}pt`;
}

function nativeAlignment(value?: string | null): CSSProperties['textAlign'] {
  if (value === 'both') return 'justify';
  if (value === 'left' || value === 'center' || value === 'right' || value === 'end') return value;
  return 'start';
}

function nativeType(format: WordParagraphFormatting, native: NativeParagraph): CSSProperties {
  const changed = format.heading != null && format.heading !== native.heading;
  const heading = changed ? format.heading : native.heading;
  const size = changed ? '' : points(native.font_size);
  return {
    fontSize: size || (heading ? `${Math.max(14, 26 - heading * 2)}px` : ''),
    fontWeight: native.bold ? '700' : heading && !size ? '600' : '',
    fontStyle: native.italic ? 'italic' : '',
    fontFamily: native.font ?? '',
    color: native.color && !changed ? `#${native.color}` : '',
  };
}

export function wordParagraphStyle(
  format?: WordParagraphFormatting | null,
  source?: NativeParagraph
): CSSProperties {
  const native = source ?? {};
  const local = format ?? {};
  return {
    ...nativeType(local, native),
    textAlign: nativeAlignment(local.alignment ?? native.alignment),
    lineHeight: source ? 'normal' : String(local.line_spacing ?? ''),
    marginBlockStart: points(native.before_pt),
    marginBlockEnd: points(native.after_pt),
    paddingInlineStart: local.list_kind === 'none' ? '' : points(native.indent_pt),
    textIndent: !local.list_kind && native.hanging_pt ? points(-native.hanging_pt) : '',
  };
}

/** Office automatic spacing multiplies the font's normal line box, not its em size. */
export function wordLineStyle(
  format: WordParagraphFormatting,
  native?: NativeParagraph
): CSSProperties {
  const multiple = format.line_spacing ?? native?.line_height ?? 1;
  return { display: 'block', lineHeight: native ? `calc(${multiple} * 1lh)` : 'inherit' };
}

/** A final soft break needs a following line box without adding a character to the text. */
export function needsFinalWordBreak(text: string, start: number, end: number): boolean {
  return start === end || text[end - 1] === '\n';
}
