'use client';

import { useContext, useId, useRef, useState, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  ImagePlus,
  RectangleHorizontal,
  RectangleVertical,
  Table,
  type LucideIcon,
} from '@/lib/icons';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { PageOrientation } from '@/lib/writing/native-editor';
import type { WritingSelection } from '@/types/writing';
import { WordInsertionContext, type WordInsertionActions } from './WordInsertionContext';
import { formatNumber } from '@/lib/format';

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
  return (
    // Never `disabled`: the command it starts may take the focus away from it.
    <Button
      type="button"
      size="icon"
      variant="outline"
      aria-label={label}
      title={blocked && hint ? hint : label}
      aria-disabled={blocked || undefined}
      className="size-8 aria-expanded:bg-primary/15 aria-pressed:bg-primary/15"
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
 * What is placed in a Word document (a picture, a table) and how its pages stand: icons that
 * continue the row of formatting tools they are given to. The table asks its size in a line
 * that opens under that row, and a failed insertion is told there.
 */
export function WordDocumentTools({
  lng,
  hasCursor,
  insertion,
  page,
}: {
  lng: Language;
  hasCursor: boolean;
  insertion: Insertion;
  page?: PageSetup;
}) {
  const { t } = useTranslation(lng);
  const file = useRef<HTMLInputElement>(null);
  const [sizing, setSizing] = useState(false);
  const [rows, setRows] = useState(2);
  const [columns, setColumns] = useState(2);
  const id = useId();
  const valid = validTableSize(rows, columns, insertion.cellLimit);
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
          onClick={() => setSizing(open => !open)}
        />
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
      {/* A line of its own under the row. The size typed lives above it: it is kept folded. */}
      {sizing && (
        <div
          id={`${id}-table`}
          role="group"
          aria-label={t('writing.insertion.table')}
          className="basis-full space-y-2 rounded-lg border p-2"
        >
          <div className="flex flex-wrap items-end gap-2">
            <div className="w-24 shrink-0 space-y-3">
              <Label htmlFor={`${id}-rows`}>{t('writing.insertion.rows')}</Label>
              <Input
                id={`${id}-rows`}
                type="number"
                min={1}
                value={rows}
                onChange={event => setRows(Number(event.target.value))}
              />
            </div>
            <div className="w-24 shrink-0 space-y-3">
              <Label htmlFor={`${id}-columns`}>{t('writing.insertion.columns')}</Label>
              <Input
                id={`${id}-columns`}
                type="number"
                min={1}
                value={columns}
                onChange={event => setColumns(Number(event.target.value))}
              />
            </div>
            <Button
              type="button"
              aria-disabled={insertion.disabled || !valid || undefined}
              title={cursorHint}
              onClick={() => {
                if (insertion.disabled || !valid) return;
                insertion.table(rows, columns);
                setSizing(false);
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
