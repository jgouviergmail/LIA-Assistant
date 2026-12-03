import type { CommandState } from 'superdoc/ui';
import type { WordFormatting, WordParagraphFormatting } from '@/types/writing';

/** Project the public command snapshot into LIA's existing compact toolbar. */
function characterFormatting(commands: Readonly<Record<string, CommandState>>): WordFormatting {
  const value = (id: string) => commands[id]?.value;
  const color = value('text-color');
  const size = value('font-size');
  const formatting: WordFormatting = {
    bold: commands.bold?.active,
    italic: commands.italic?.active,
    underline: commands.underline?.active,
    strike: commands.strikethrough?.active,
    color: typeof color === 'string' ? color.replace(/^#/, '') : undefined,
    font_size: positiveNumber(size),
  };
  return formatting;
}

function paragraphFormatting(
  commands: Readonly<Record<string, CommandState>>
): WordParagraphFormatting {
  const alignment = commands['text-align']?.value;
  const style = commands['linked-style']?.value;
  const spacing = commands['line-height']?.value;
  return {
    heading: nativeHeading(style),
    alignment: nativeAlignment(alignment),
    list_kind: commands['bullet-list']?.active
      ? 'bullet'
      : commands['numbered-list']?.active
        ? 'decimal'
        : 'none',
    line_spacing: positiveNumber(spacing),
  };
}

function positiveNumber(value: unknown): number | undefined {
  if (typeof value !== 'number' && typeof value !== 'string') return undefined;
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? number : undefined;
}

function nativeHeading(value: unknown): number {
  const identity =
    typeof value === 'object' && value !== null && 'styleId' in value ? value.styleId : value;
  const match = typeof identity === 'string' ? /^Heading([1-9])$/i.exec(identity) : null;
  return match ? Number(match[1]) : 0;
}

function nativeAlignment(value: unknown): WordParagraphFormatting['alignment'] {
  switch (value) {
    case 'left':
    case 'center':
    case 'right':
      return value;
    case 'justify':
    case 'justified':
    case 'both':
      return 'both';
    default:
      return undefined;
  }
}

/** The address of the link the engine reads under the selection; null where there is none. */
function activeLink(commands: Readonly<Record<string, CommandState>>): string | null {
  const href = commands.link?.value;
  return typeof href === 'string' && href.trim() !== '' ? href : null;
}

export function nativeFormatting(commands: Readonly<Record<string, CommandState>>) {
  return {
    formatting: characterFormatting(commands),
    paragraph: paragraphFormatting(commands),
    link: activeLink(commands),
  };
}

export function nativeHighlight(value: unknown): WordFormatting['highlight'] {
  switch (value) {
    case 'yellow':
    case 'green':
    case 'cyan':
    case 'magenta':
    case 'none':
      return value;
    default:
      return undefined;
  }
}
