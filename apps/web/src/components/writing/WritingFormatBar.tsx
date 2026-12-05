'use client';

import { memo } from 'react';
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
            open={mobile ? true : undefined}
            summaryClassName={mobile ? 'hidden' : undefined}
            keepMounted={mobile}
          >
            <div
              role="group"
              aria-label={t('writing.formatting.label')}
              className="flex min-w-0 flex-wrap gap-1"
            >
              {commands
                .filter(command => INSERTIONS.has(command) === (group === 'insert'))
                .map(command => {
                  const Icon = ICONS[command];
                  const label = t(`writing.formatting.${command}`);
                  return (
                    <Button
                      key={command}
                      type="button"
                      variant="outline"
                      size="icon"
                      className="size-8"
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
