'use client';

import { memo, type CSSProperties } from 'react';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
// Keep conventional formatting symbols legible in every theme.
import {
  Bold,
  Code2,
  CornerDownRight,
  Heading,
  Heading1,
  Heading2,
  Heading3,
  Italic,
  List,
  ListOrdered,
  ListTodo,
  Quote,
  Strikethrough,
  Link,
  Image,
  Table,
  Minus,
  Outdent,
  Type,
  Code,
  type LucideIcon,
} from '@/lib/icons';
import { TEXT_FORMATS, type TextFormat } from '@/lib/writing/formatting';
import { WritingToolSlot, useWritingToolPresentation } from './WritingTools';

const ICONS: Readonly<Record<TextFormat, LucideIcon>> = {
  heading: Heading,
  heading1: Heading1,
  heading2: Heading2,
  heading3: Heading3,
  bold: Bold,
  italic: Italic,
  strike: Strikethrough,
  bullets: List,
  numbers: ListOrdered,
  tasks: ListTodo,
  quote: Quote,
  code: Code2,
  codeBlock: Code,
  indent: CornerDownRight,
  outdent: Outdent,
  link: Link,
  image: Image,
  table: Table,
  rule: Minus,
};
const INSERTIONS = new Set<TextFormat>(['image', 'table', 'link', 'rule']);

/** A group's commands: what writes in the text, or what it places in it. */
function groupCommands(commands: readonly TextFormat[], group: 'format' | 'insert'): TextFormat[] {
  return commands.filter(command => INSERTIONS.has(command) === (group === 'insert'));
}

/**
 * A phone's grid of cells of one size across the panel (owner request 2026-12-05): a group of
 * up to eight on one row, a longer one on two rows of equal length (fourteen as two of seven).
 */
function phoneGrid(count: number): CSSProperties {
  const columns = count <= 8 ? count : Math.ceil(count / 2);
  return { gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` };
}

/** Memoized: given a stable act, it renders with its format, never with the words typed. */
export const WritingFormatBar = memo(function WritingFormatBar({
  lng,
  disabled,
  format,
  onFormat,
}: {
  lng: Language;
  disabled: boolean;
  format: 'md' | 'txt';
  onFormat: (command: TextFormat) => void;
}) {
  const { t } = useTranslation(lng);
  const { mobile } = useWritingToolPresentation();
  const commands = TEXT_FORMATS[format].filter(command => command !== 'heading');
  const groups = format === 'md' ? (['format', 'insert'] as const) : (['format'] as const);
  return (
    <div className="space-y-2 lg:sticky lg:top-[var(--writing-header-bottom,0px)] lg:z-20 lg:rounded-lg lg:bg-card lg:pb-2">
      {groups.map(group => (
        <WritingToolSlot key={group} name={group} lng={lng}>
          <Disclosure
            icon={group === 'format' ? Type : Image}
            title={t(group === 'format' ? 'writing.formatting.label' : 'writing.dock.insert')}
            surface="nested"
            // On a phone the panel is the fold: no frame inside its frame.
            className={mobile ? 'border-0 bg-transparent px-0 [&>div]:pb-0' : undefined}
            open={mobile ? true : undefined}
            summaryClassName={mobile ? 'hidden' : undefined}
            keepMounted={mobile}
          >
            <div
              role="group"
              aria-label={t('writing.formatting.label')}
              className={mobile ? 'grid gap-1.5' : 'flex min-w-0 flex-wrap gap-1'}
              style={mobile ? phoneGrid(groupCommands(commands, group).length) : undefined}
            >
              {groupCommands(commands, group).map(command => {
                const Icon = ICONS[command];
                const label = t(`writing.formatting.${command}`);
                return (
                  <Button
                    key={command}
                    type="button"
                    variant="outline"
                    size="icon"
                    className={mobile ? 'h-10 w-full' : 'size-8'}
                    aria-label={label}
                    title={label}
                    disabled={disabled}
                    onMouseDown={event => event.preventDefault()}
                    onClick={() => onFormat(command)}
                  >
                    <Icon aria-hidden="true" />
                  </Button>
                );
              })}
            </div>
          </Disclosure>
        </WritingToolSlot>
      ))}
    </div>
  );
});
