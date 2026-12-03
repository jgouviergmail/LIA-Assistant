'use client';

// The icon catalogue preserves conventional formatting geometry in every theme.
import {
  AlignCenter,
  AlignJustify,
  AlignLeft,
  AlignRight,
  Bold,
  Italic,
  Underline,
  Strikethrough,
  Subscript,
  Superscript,
  List,
  ListOrdered,
  RemoveFormatting,
  Type,
  Heading,
  ArrowUpDown,
  Link,
  PenLine,
  type LucideIcon,
} from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { NativeSelect } from '@/components/ui/native-select';
import { Disclosure } from '@/components/ui/disclosure';
import { WordLinkDialog } from './WordLinkDialog';
import { WordTextColor } from './WordTextColor';
import { useState, type ComponentProps, type ReactNode } from 'react';
import { cn } from '@/lib/utils';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { WordFormatting, WordParagraphFormatting } from '@/types/writing';
import { useWritingToolPresentation } from './WritingTools';

const EMPHASIS = {
  bold: Bold,
  italic: Italic,
  underline: Underline,
  strike: Strikethrough,
} as const;
const ALIGNMENTS = {
  left: AlignLeft,
  center: AlignCenter,
  right: AlignRight,
  both: AlignJustify,
} as const;

function ToolbarSelect({
  label,
  icon: Icon,
  className,
  ...props
}: ComponentProps<typeof NativeSelect> & {
  label: string;
  icon?: LucideIcon;
}) {
  return (
    <div className="relative inline-flex items-center" title={label}>
      {Icon && (
        <Icon
          className="pointer-events-none absolute start-2 size-4 text-primary"
          aria-hidden="true"
        />
      )}
      <NativeSelect
        aria-label={label}
        className={cn('h-8 w-auto px-1.5 text-sm', Icon && 'ps-7', className)}
        {...props}
      />
    </div>
  );
}

function FormatButton({
  icon: Icon,
  label,
  disabled,
  pressed,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  disabled: boolean;
  pressed?: boolean;
  onClick: () => void;
}) {
  return (
    <Button
      type="button"
      size="icon"
      variant="outline"
      aria-label={label}
      title={label}
      aria-pressed={pressed}
      disabled={disabled}
      className="size-8 aria-pressed:bg-primary/15"
      onMouseDown={event => event.preventDefault()}
      onClick={onClick}
    >
      <Icon aria-hidden="true" />
    </Button>
  );
}

/** What the link control is given: the address under the selection, and the act that sets it. */
interface WordLink {
  current: string | null;
  onLink: (href: string | null, text?: string) => void;
}

/**
 * « Link » and its dialog (owner request 2026-12-03): pressed while the selection is in a link,
 * offered at a caret too — the dialog then asks the words. Absent where the editor gives no link.
 */
function WordLinkControl({
  lng,
  disabled,
  hasSelection,
  link,
}: {
  lng: Language;
  disabled: boolean;
  hasSelection: boolean;
  link: WordLink | undefined;
}) {
  const { t } = useTranslation(lng);
  const [linking, setLinking] = useState(false);
  if (!link) return null;
  return (
    <>
      <FormatButton
        icon={Link}
        label={t('writing.formatting.link')}
        disabled={disabled}
        pressed={link.current !== null}
        onClick={() => setLinking(true)}
      />
      {linking && (
        <WordLinkDialog
          lng={lng}
          hasSelection={hasSelection}
          current={link.current}
          onLink={link.onLink}
          onClose={() => setLinking(false)}
        />
      )}
    </>
  );
}

export function WordFormatBar({
  lng,
  disabled,
  hasSelection,
  formatting,
  paragraph,
  onFormat,
  onParagraph,
  link,
  tools,
}: {
  lng: Language;
  disabled: boolean;
  hasSelection: boolean;
  formatting: WordFormatting;
  paragraph?: WordParagraphFormatting | null;
  onFormat: (formatting: WordFormatting) => void;
  onParagraph: (formatting: WordParagraphFormatting) => void;
  /**
   * The link of the words (owner request 2026-12-03): the address of the one the selection is
   * in, and the act that sets it — `text` at a caret only — or takes it off (`href` null).
   */
  link?: WordLink;
  /** What the editor places in the document or sets for its pages: the last row. */
  tools?: ReactNode;
}) {
  const { t } = useTranslation(lng);
  const { mobile, unfolded, setUnfolded } = useWritingToolPresentation();
  const inlineDisabled = disabled || !hasSelection;
  // What the character commands and lists wait for, said where the pointer finds them.
  const selectionHint = hasSelection ? undefined : t('writing.formatting.selectText');
  return (
    <Disclosure
      icon={Type}
      title={t('writing.formatting.label')}
      surface="nested"
      className={mobile ? 'border-0 bg-transparent px-0 [&>div]:pb-0' : undefined}
      // On a phone the panel is the fold. Beside the document the fold is the workspace's:
      // it survives the editor these tools belong to.
      open={mobile ? true : unfolded}
      onOpenChange={mobile ? undefined : setUnfolded}
      summaryClassName={mobile ? 'hidden' : undefined}
      keepMounted={mobile}
    >
      {/* Every command first, every list under them: the buttons make the first row and the
          selectors the second, each group parted from the next by room alone. */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <div
          role="group"
          aria-label={t('writing.formatting.label')}
          title={selectionHint}
          className="flex flex-wrap items-center gap-1"
        >
          {Object.entries(EMPHASIS).map(([key, icon]) => {
            const command = key as keyof typeof EMPHASIS;
            return (
              <FormatButton
                key={key}
                icon={icon}
                label={t(`writing.formatting.${key}`)}
                disabled={inlineDisabled}
                pressed={formatting[command] === true}
                onClick={() => onFormat({ [command]: !formatting[command] })}
              />
            );
          })}
          {(['subscript', 'superscript'] as const).map(vertical => (
            <FormatButton
              key={vertical}
              icon={vertical === 'subscript' ? Subscript : Superscript}
              label={t(`writing.formatting.${vertical}`)}
              disabled={inlineDisabled}
              pressed={formatting.vertical === vertical}
              onClick={() =>
                onFormat({ vertical: formatting.vertical === vertical ? 'baseline' : vertical })
              }
            />
          ))}
          <FormatButton
            icon={RemoveFormatting}
            label={t('writing.formatting.clear')}
            disabled={inlineDisabled}
            onClick={() =>
              onFormat({
                bold: false,
                italic: false,
                underline: false,
                strike: false,
                vertical: 'baseline',
                font_size: 11,
                color: '000000',
                highlight: 'none',
              })
            }
          />
          {/* A link wraps the selected words, or is written at the caret with its own words. */}
          <WordLinkControl lng={lng} disabled={disabled} hasSelection={hasSelection} link={link} />
        </div>
        <div
          role="group"
          aria-label={t('writing.formatting.wordLabel')}
          className="flex flex-wrap items-center gap-1"
        >
          {Object.entries(ALIGNMENTS).map(([key, icon]) => {
            const alignment = key as keyof typeof ALIGNMENTS;
            return (
              <FormatButton
                key={key}
                icon={icon}
                label={t(`writing.formatting.align.${key}`)}
                disabled={disabled}
                pressed={paragraph?.alignment === alignment}
                onClick={() => onParagraph({ alignment })}
              />
            );
          })}
          {(['bullet', 'decimal'] as const).map(list_kind => (
            <FormatButton
              key={list_kind}
              icon={list_kind === 'bullet' ? List : ListOrdered}
              label={t(`writing.formatting.${list_kind === 'bullet' ? 'bullets' : 'numbers'}`)}
              disabled={disabled}
              pressed={paragraph?.list_kind === list_kind}
              onClick={() =>
                onParagraph({ list_kind: paragraph?.list_kind === list_kind ? 'none' : list_kind })
              }
            />
          ))}
        </div>
        {tools}
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
        <div title={selectionHint} className="flex flex-wrap items-center gap-1">
          <ToolbarSelect
            label={t('writing.formatting.fontSize')}
            className="w-[4.5rem]"
            value={formatting.font_size ?? ''}
            disabled={inlineDisabled}
            onChange={event => {
              if (event.target.value) onFormat({ font_size: Number(event.target.value) });
            }}
          >
            <option value="" disabled>
              — pt
            </option>
            {Array.from(
              new Set([
                8,
                9,
                10,
                11,
                12,
                14,
                16,
                18,
                20,
                24,
                28,
                32,
                36,
                48,
                72,
                ...(formatting.font_size ? [formatting.font_size] : []),
              ])
            )
              .sort((a, b) => a - b)
              .map(size => (
                <option key={size} value={size}>
                  {size} pt
                </option>
              ))}
          </ToolbarSelect>
          <WordTextColor
            lng={lng}
            value={formatting.color}
            disabled={inlineDisabled}
            onChange={color => onFormat({ color })}
          />
          <ToolbarSelect
            label={t('writing.formatting.highlight')}
            icon={PenLine}
            value={formatting.highlight ?? 'none'}
            disabled={inlineDisabled}
            onChange={event => {
              const value = event.target.value;
              if (
                value === 'none' ||
                value === 'yellow' ||
                value === 'green' ||
                value === 'cyan' ||
                value === 'magenta'
              )
                onFormat({ highlight: value });
            }}
          >
            {['none', 'yellow', 'green', 'cyan', 'magenta'].map(color => (
              <option key={color} value={color}>
                {t(`writing.formatting.colors.${color}`)}
              </option>
            ))}
          </ToolbarSelect>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <ToolbarSelect
            label={t('writing.formatting.heading')}
            icon={Heading}
            value={paragraph?.heading ?? 0}
            disabled={disabled}
            onChange={event => onParagraph({ heading: Number(event.target.value) })}
          >
            <option value={0}>{t('writing.formatting.normal')}</option>
            {[1, 2, 3, 4, 5, 6].map(level => (
              <option key={level} value={level}>
                {t('writing.formatting.headingLevel', { level })}
              </option>
            ))}
          </ToolbarSelect>
          <ToolbarSelect
            label={t('writing.formatting.lineSpacing')}
            icon={ArrowUpDown}
            value={paragraph?.line_spacing ?? 1}
            disabled={disabled}
            onChange={event => onParagraph({ line_spacing: Number(event.target.value) })}
          >
            {[1, 1.15, 1.5, 2, 2.5, 3].map(spacing => (
              <option key={spacing} value={spacing}>
                {spacing}
              </option>
            ))}
          </ToolbarSelect>
        </div>
      </div>
    </Disclosure>
  );
}
