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
import { useId, useState, type ComponentProps, type ReactNode } from 'react';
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
  full = false,
  ...props
}: ComponentProps<typeof NativeSelect> & {
  label: string;
  icon?: LucideIcon;
  /** The whole width of its cell, a touch target's height: a phone's panel. */
  full?: boolean;
}) {
  return (
    <div
      className={cn('relative items-center', full ? 'flex w-full min-w-0' : 'inline-flex')}
      title={label}
    >
      {Icon && (
        <Icon
          className="pointer-events-none absolute start-2 size-4 text-primary"
          aria-hidden="true"
        />
      )}
      <NativeSelect
        aria-label={label}
        className={cn(
          'px-1.5 text-sm',
          full ? 'h-10 w-full min-w-0' : 'h-8 w-auto',
          Icon && 'ps-7',
          className
        )}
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
  cell = false,
}: {
  icon: LucideIcon;
  label: string;
  disabled: boolean;
  pressed?: boolean;
  onClick: () => void;
  /** A cell of a phone's grid: its whole width, a touch target's height. */
  cell?: boolean;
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
      className={cn(cell ? 'h-10 w-full' : 'size-8', 'aria-pressed:bg-primary/15')}
      onMouseDown={event => event.preventDefault()}
      onClick={onClick}
    >
      <Icon aria-hidden="true" />
    </Button>
  );
}

/**
 * A group of a phone's panel (owner requests 2026-12-05): named for the ear alone — a visible
 * caption took the panel's height from the commands.
 */
function PhoneSection({ caption, children }: { caption: string; children: ReactNode }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} className="space-y-1.5">
      <span id={id} className="sr-only">
        {caption}
      </span>
      {children}
    </div>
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
  cell = false,
}: {
  lng: Language;
  disabled: boolean;
  hasSelection: boolean;
  link: WordLink | undefined;
  cell?: boolean;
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
        cell={cell}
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

/** What every command of the bar acts on, whichever layout draws it. */
interface WordFormatCommands {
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
}

/** The commands on the selected characters: emphasis, scripts, clearing, the link. */
function CharacterButtons({
  lng,
  disabled,
  hasSelection,
  formatting,
  onFormat,
  link,
  cell = false,
}: WordFormatCommands & { cell?: boolean }) {
  const { t } = useTranslation(lng);
  const inlineDisabled = disabled || !hasSelection;
  return (
    <>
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
            cell={cell}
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
          cell={cell}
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
        cell={cell}
      />
      {/* A link wraps the selected words, or is written at the caret with its own words. */}
      <WordLinkControl
        lng={lng}
        disabled={disabled}
        hasSelection={hasSelection}
        link={link}
        cell={cell}
      />
    </>
  );
}

/** The commands on the paragraph: its alignment and its list. */
function ParagraphButtons({
  lng,
  disabled,
  paragraph,
  onParagraph,
  cell = false,
}: WordFormatCommands & { cell?: boolean }) {
  const { t } = useTranslation(lng);
  return (
    <>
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
            cell={cell}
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
          cell={cell}
        />
      ))}
    </>
  );
}

/** The sizes offered, the selection's own among them. */
function fontSizes(current: number | null | undefined): number[] {
  return Array.from(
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
      ...(current ? [current] : []),
    ])
  ).sort((a, b) => a - b);
}

const HIGHLIGHTS = ['none', 'yellow', 'green', 'cyan', 'magenta'] as const;

/** The lists on the selected characters: their size, their colour, their highlight. */
function CharacterSelects({
  lng,
  disabled,
  hasSelection,
  formatting,
  onFormat,
  full = false,
}: WordFormatCommands & { full?: boolean }) {
  const { t } = useTranslation(lng);
  const inlineDisabled = disabled || !hasSelection;
  return (
    <>
      <ToolbarSelect
        label={t('writing.formatting.fontSize')}
        className={full ? undefined : 'w-[4.5rem]'}
        full={full}
        value={formatting.font_size ?? ''}
        disabled={inlineDisabled}
        onChange={event => {
          if (event.target.value) onFormat({ font_size: Number(event.target.value) });
        }}
      >
        <option value="" disabled>
          — pt
        </option>
        {fontSizes(formatting.font_size).map(size => (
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
        className={full ? 'h-10 w-full' : undefined}
      />
      <ToolbarSelect
        label={t('writing.formatting.highlight')}
        icon={PenLine}
        full={full}
        value={formatting.highlight ?? 'none'}
        disabled={inlineDisabled}
        onChange={event => {
          const value = HIGHLIGHTS.find(color => color === event.target.value);
          if (value) onFormat({ highlight: value });
        }}
      >
        {HIGHLIGHTS.map(color => (
          <option key={color} value={color}>
            {t(`writing.formatting.colors.${color}`)}
          </option>
        ))}
      </ToolbarSelect>
    </>
  );
}

/** The lists on the paragraph: its heading level and its line spacing. */
function ParagraphSelects({
  lng,
  disabled,
  paragraph,
  onParagraph,
  full = false,
}: WordFormatCommands & { full?: boolean }) {
  const { t } = useTranslation(lng);
  return (
    <>
      <ToolbarSelect
        label={t('writing.formatting.heading')}
        icon={Heading}
        full={full}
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
        full={full}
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
    </>
  );
}

/**
 * The phone's panel (owner requests 2026-12-05: the commands stood in rows of unequal length
 * that wrapped where they could): three groups, each a grid of cells of one size across the
 * panel — the text's commands then its lists, the paragraph's, then what the editor places in
 * the document, centred. Eight cells to a row from 360 px, four on the narrowest phone.
 */
function PhoneFormat({ tools, ...commands }: WordFormatCommands & { tools?: ReactNode }) {
  const { t } = useTranslation(commands.lng);
  // What the character commands and lists wait for, said where the finger finds them.
  const selectionHint = commands.hasSelection ? undefined : t('writing.formatting.selectText');
  return (
    <div className="space-y-3">
      <PhoneSection caption={t('writing.formatting.groups.text')}>
        <div
          title={selectionHint}
          className={cn(
            'grid grid-cols-4 gap-1.5',
            commands.link ? 'min-[360px]:grid-cols-8' : 'min-[360px]:grid-cols-7'
          )}
        >
          <CharacterButtons {...commands} cell />
        </div>
        <div title={selectionHint} className="grid grid-cols-3 gap-1.5">
          <CharacterSelects {...commands} full />
        </div>
      </PhoneSection>
      <PhoneSection caption={t('writing.formatting.groups.paragraph')}>
        <div className="grid grid-cols-6 gap-1.5">
          <ParagraphButtons {...commands} cell />
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          <ParagraphSelects {...commands} full />
        </div>
      </PhoneSection>
      {tools && (
        <PhoneSection caption={t('writing.dock.insert')}>
          <div className="flex flex-wrap items-center justify-center gap-1.5">{tools}</div>
        </PhoneSection>
      )}
    </div>
  );
}

export function WordFormatBar({
  tools,
  ...commands
}: WordFormatCommands & {
  /** What the editor places in the document or sets for its pages: the last row. */
  tools?: ReactNode;
}) {
  const { t } = useTranslation(commands.lng);
  const { mobile, unfolded, setUnfolded } = useWritingToolPresentation();
  // On a phone the panel is the fold, its commands in named groups.
  if (mobile) return <PhoneFormat {...commands} tools={tools} />;
  // What the character commands and lists wait for, said where the pointer finds them.
  const selectionHint = commands.hasSelection ? undefined : t('writing.formatting.selectText');
  return (
    <Disclosure
      icon={Type}
      title={t('writing.formatting.label')}
      surface="nested"
      // Beside the document the fold is the workspace's: it survives the editor these tools
      // belong to.
      open={unfolded}
      onOpenChange={setUnfolded}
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
          <CharacterButtons {...commands} />
        </div>
        <div
          role="group"
          aria-label={t('writing.formatting.wordLabel')}
          className="flex flex-wrap items-center gap-1"
        >
          <ParagraphButtons {...commands} />
        </div>
        {tools}
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
        <div title={selectionHint} className="flex flex-wrap items-center gap-1">
          <CharacterSelects {...commands} />
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <ParagraphSelects {...commands} />
        </div>
      </div>
    </Disclosure>
  );
}
