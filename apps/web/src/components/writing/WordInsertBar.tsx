'use client';

import { useContext, useId, useRef, useState, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  BarChart3,
  ImagePlus,
  RectangleHorizontal,
  RectangleVertical,
  Table,
  WandSparkles,
  type LucideIcon,
} from '@/lib/icons';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { PageOrientation } from '@/lib/writing/native-editor';
import type { WritingFigureKind, WritingSelection } from '@/types/writing';
import { WordFigurePanel, type FigureControls } from './WordFigurePanel';
import { WordInsertionContext, type WordInsertionActions } from './WordInsertionContext';
import { useWritingToolPresentation } from './WritingTools';
import { formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';

function validTableSize(rows: number, columns: number, limit: number) {
  return (
    Number.isSafeInteger(rows) &&
    rows > 0 &&
    Number.isSafeInteger(columns) &&
    columns > 0 &&
    (!limit || rows * columns <= limit)
  );
}

type Insertion = Omit<WordInsertionActions, 'image' | 'takeFocus' | 'byteLimit'> & {
  image: (file: File) => void;
};

/** How the pages of the document stand, and the command that turns them all. */
export interface PageSetup {
  /** The orientation every page shares; null when unknown or when pages differ. */
  value: PageOrientation | null;
  disabled: boolean;
  onChange: (value: PageOrientation) => void;
}

const ORIENTATIONS: Readonly<Record<PageOrientation, LucideIcon>> = {
  portrait: RectangleVertical,
  landscape: RectangleHorizontal,
};

/** One command of the row: its icon alone, its name spoken and shown on hover. */
function ToolButton({
  icon: Icon,
  label,
  hint,
  blocked,
  children,
  ...props
}: {
  icon: LucideIcon;
  label: string;
  /** Why the command waits, shown in place of its name while it is refused. */
  hint?: string;
  blocked: boolean;
  children?: ReactNode;
  onClick: () => void;
  'aria-pressed'?: boolean;
  'aria-expanded'?: boolean;
  'aria-controls'?: string;
  'aria-describedby'?: string;
}) {
  // A phone's panel gives every command a touch target's size (owner request 2026-12-05).
  const { mobile } = useWritingToolPresentation();
  return (
    // Never `disabled`: the command it starts may take the focus away from it.
    <Button
      type="button"
      size="icon"
      variant="outline"
      aria-label={label}
      title={blocked && hint ? hint : label}
      aria-disabled={blocked || undefined}
      className={cn(
        mobile ? 'size-10' : 'size-8',
        'aria-expanded:bg-primary/15 aria-pressed:bg-primary/15'
      )}
      onMouseDown={event => event.preventDefault()}
      {...props}
      onClick={() => {
        if (!blocked) props.onClick();
      }}
    >
      <Icon aria-hidden="true" />
      {children}
    </Button>
  );
}

/** The legacy Word editor's insertions, placed at its own selection. */
export function WordInsertBar({
  lng,
  selection,
}: {
  lng: Language;
  selection: WritingSelection | null;
}) {
  const actions = useContext(WordInsertionContext);
  if (!actions) return null;
  return (
    <WordDocumentTools
      lng={lng}
      hasCursor={selection !== null}
      insertion={{
        ...actions,
        image: file => {
          if (selection) actions.image(file, selection);
        },
      }}
    />
  );
}

/**
 * Which figure's line is open under the row: the one the person opened, else the one a figure
 * under way, kept or refused keeps open — what it says is never hidden.
 */
function useFigureLine(figures: FigureControls | undefined, onOpen: () => void) {
  const [asked, setAsked] = useState<WritingFigureKind | null>(null);
  const moving = figures && figures.state.phase !== 'idle' ? figures.state.kind : null;
  const shown = asked ?? moving;
  return {
    shown,
    close: () => setAsked(null),
    toggle: (kind: WritingFigureKind) => {
      onOpen();
      setAsked(shown === kind ? null : kind);
      if (shown === kind) figures?.onDismiss();
    },
  };
}

/** The two figures LIA produces, as commands of the insertion row. */
function FigureTools({
  lng,
  figures,
  shown,
  panelId,
  onToggle,
}: {
  lng: Language;
  figures: FigureControls;
  shown: WritingFigureKind | null;
  panelId: string;
  onToggle: (kind: WritingFigureKind) => void;
}) {
  const { t } = useTranslation(lng);
  const kinds: readonly [WritingFigureKind, LucideIcon][] = [
    ['image', WandSparkles],
    ['chart', BarChart3],
  ];
  return kinds
    .filter(([kind]) => kind === 'chart' || figures.imageOffered)
    .map(([kind, icon]) => (
      <ToolButton
        key={kind}
        icon={icon}
        label={t(`writing.figure.${kind}.title`)}
        blocked={figures.locked}
        aria-expanded={shown === kind}
        aria-controls={shown === kind ? panelId : undefined}
        onClick={() => onToggle(kind)}
      />
    ));
}

/** The line asking a table's size, under the row. The size typed lives above: kept folded. */
function TableSizeLine({
  lng,
  id,
  insertion,
  hint,
  size,
  onSize,
  onInserted,
}: {
  lng: Language;
  id: string;
  insertion: Insertion;
  /** Why the command waits, when it does. */
  hint: string | undefined;
  size: { rows: number; columns: number };
  onSize: (size: { rows: number; columns: number }) => void;
  onInserted: () => void;
}) {
  const { t } = useTranslation(lng);
  const blocked =
    insertion.disabled || !validTableSize(size.rows, size.columns, insertion.cellLimit);
  return (
    <div
      id={id}
      role="group"
      aria-label={t('writing.insertion.table')}
      className="basis-full space-y-2 rounded-lg border p-2"
    >
      <div className="flex flex-wrap items-end gap-2">
        {(['rows', 'columns'] as const).map(side => (
          <div key={side} className="w-24 shrink-0 space-y-3">
            <Label htmlFor={`${id}-${side}`}>{t(`writing.insertion.${side}`)}</Label>
            <Input
              id={`${id}-${side}`}
              type="number"
              min={1}
              value={size[side]}
              onChange={event => onSize({ ...size, [side]: Number(event.target.value) })}
            />
          </div>
        ))}
        <Button
          type="button"
          aria-disabled={blocked || undefined}
          title={hint}
          onClick={() => {
            if (blocked) return;
            insertion.table(size.rows, size.columns);
            onInserted();
          }}
        >
          {t('writing.insertion.insert')}
        </Button>
      </div>
      {insertion.cellLimit > 0 && (
        <p className="text-xs text-muted-foreground">
          {t('writing.insertion.cellLimit', {
            cells: formatNumber(insertion.cellLimit, lng),
          })}
        </p>
      )}
    </div>
  );
}

/**
 * What is placed in a Word document (a picture, a table, a figure LIA produces) and how its
 * pages stand: icons that continue the row of formatting tools they are given to. The table
 * asks its size, and a figure its request, in a line that opens under that row; a failed
 * insertion is told there.
 */
export function WordDocumentTools({
  lng,
  hasCursor,
  insertion,
  page,
  figures,
}: {
  lng: Language;
  hasCursor: boolean;
  insertion: Insertion;
  page?: PageSetup;
  /** The figures LIA produces for the document; absent where the editor offers none. */
  figures?: FigureControls;
}) {
  const { t } = useTranslation(lng);
  const file = useRef<HTMLInputElement>(null);
  const [sizing, setSizing] = useState(false);
  // One line at a time under the row: opening a figure folds the table's size.
  const figure = useFigureLine(figures, () => setSizing(false));
  const [size, setSize] = useState({ rows: 2, columns: 2 });
  const id = useId();
  const cursorHint = hasCursor ? undefined : t('writing.insertion.cursor');
  // The groups are told apart by the room the row leaves between them: a line drawn between
  // two of them would be left alone at the end of a row that wraps.
  return (
    <>
      <div
        role="group"
        aria-label={t('writing.dock.insert')}
        aria-describedby={`${id}-insert`}
        className="flex flex-wrap items-center gap-1"
      >
        <span id={`${id}-insert`} className="sr-only">
          {cursorHint ?? insertion.message}
        </span>
        <ToolButton
          icon={ImagePlus}
          label={t('writing.insertion.image')}
          hint={cursorHint}
          blocked={insertion.disabled}
          onClick={() => file.current?.click()}
        />
        <input
          ref={file}
          type="file"
          accept="image/png,image/jpeg,image/gif,image/webp,image/bmp,image/tiff"
          className="hidden"
          tabIndex={-1}
          aria-label={t('writing.insertion.image')}
          onChange={event => {
            const image = event.target.files?.[0];
            if (image && hasCursor) insertion.image(image);
            event.target.value = '';
          }}
        />
        <ToolButton
          icon={Table}
          label={t('writing.insertion.table')}
          hint={cursorHint}
          blocked={insertion.disabled}
          aria-expanded={sizing}
          aria-controls={sizing ? `${id}-table` : undefined}
          onClick={() => {
            figure.close();
            setSizing(open => !open);
          }}
        />
        {figures && (
          <FigureTools
            lng={lng}
            figures={figures}
            shown={figure.shown}
            panelId={`${id}-figure`}
            onToggle={figure.toggle}
          />
        )}
      </div>
      {page && (
        <div
          role="group"
          aria-label={t('writing.native.layout')}
          aria-describedby={`${id}-page`}
          title={t('writing.native.layoutHint')}
          className="flex flex-wrap items-center gap-1"
        >
          <span id={`${id}-page`} className="sr-only">
            {t('writing.native.layoutHint')}
          </span>
          {(Object.keys(ORIENTATIONS) as PageOrientation[]).map(value => (
            <ToolButton
              key={value}
              icon={ORIENTATIONS[value]}
              label={t(`writing.native.${value}`)}
              blocked={page.disabled}
              aria-pressed={page.value === value}
              onClick={() => page.onChange(value)}
            />
          ))}
        </div>
      )}
      {sizing && (
        <TableSizeLine
          lng={lng}
          id={`${id}-table`}
          insertion={insertion}
          hint={cursorHint}
          size={size}
          onSize={setSize}
          onInserted={() => setSizing(false)}
        />
      )}
      {figures && figure.shown && (
        <WordFigurePanel
          // One form per figure kind: what was typed for one is not the other's.
          key={figure.shown}
          lng={lng}
          id={`${id}-figure`}
          kind={figure.shown}
          hasCursor={hasCursor}
          controls={figures}
        />
      )}
      {insertion.failed && (
        <div role="alert" className="flex basis-full items-center gap-2 text-sm text-destructive">
          {t('writing.insertion.failed')}
          {insertion.retryable && (
            <RetryButton type="button" size="sm" busy={insertion.busy} onRetry={insertion.retry}>
              {t('writing.retry')}
            </RetryButton>
          )}
        </div>
      )}
    </>
  );
}
