'use client';

import { createContext, useContext, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { NativeSelect } from '@/components/ui/native-select';
import { Undo2, Redo2, Minus, Plus, Maximize2 } from '@/lib/icons';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { NativeEditorState, NativeWordSession } from '@/lib/writing/native-editor';
import type { FigureControls } from './WordFigurePanel';
import { WordFormatBar } from './WordFormatBar';
import { WordDocumentTools } from './WordInsertBar';
import { WritingToolSlot, useWritingToolPresentation } from './WritingTools';

/**
 * What opens the toolbar's first row beside the document, at its start (owner request
 * 2026-12-05): the content's name and its saving state, on the zoom's row. A phone keeps them
 * above its page, the row living in its Format panel.
 */
export const WritingToolbarLead = createContext<ReactNode>(null);

export function NativeWordTools({
  lng,
  state,
  session,
  run,
  readOnly,
  insertImage,
  cellLimit,
  figures,
}: {
  lng: Language;
  state: NativeEditorState;
  session: NativeWordSession | null;
  run: (action: (port: NativeWordSession) => Promise<void>) => Promise<void>;
  readOnly: boolean;
  insertImage: (file: File) => void;
  cellLimit: number;
  /** The figures LIA produces for this document (an image, a chart of the selection). */
  figures: FigureControls;
}) {
  const { t } = useTranslation(lng);
  const { mobile } = useWritingToolPresentation();
  const lead = useContext(WritingToolbarLead);
  const disabled = readOnly || !session;
  const icon = (Icon: typeof Minus, label: string, blocked: boolean, action: () => void) => (
    <Button
      type="button"
      size="icon"
      variant="outline"
      className={mobile ? 'size-10' : 'size-8'}
      aria-label={label}
      title={label}
      aria-disabled={blocked}
      onMouseDown={event => event.preventDefault()}
      onClick={() => {
        if (!blocked) action();
      }}
    >
      <Icon className="size-4" aria-hidden="true" />
    </Button>
  );
  return (
    <div className="sticky top-[var(--writing-header-bottom,0px)] z-30 space-y-2 bg-card pb-2">
      <WritingToolSlot name="format" lng={lng}>
        {/* What acts on the whole view (its history, its zoom) stands in the middle of the bar;
            on a phone, across the panel's top, the history at its start and the zoom at its
            end, a line under them (owner request 2026-12-05). */}
        <div
          className={
            mobile
              ? 'mb-1.5 flex items-center justify-between gap-2 border-b pb-1.5'
              : lead
                ? 'mb-2 grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 xl:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]'
                : 'mb-2 flex flex-wrap items-center justify-center gap-1'
          }
        >
          {/* The content's name and state at the row's start; the history and the zoom keep the
              middle of the bar where it is wide enough, its end otherwise. */}
          {mobile ? null : lead}
          <span className={lead && !mobile ? 'flex items-center gap-1' : 'contents'}>
            <span className="flex items-center gap-1">
              {icon(
                Undo2,
                t('writing.native.undo'),
                disabled || !state.canUndo,
                () => void run(port => port.command('undo'))
              )}
              {icon(
                Redo2,
                t('writing.native.redo'),
                disabled || !state.canRedo,
                () => void run(port => port.command('redo'))
              )}
            </span>
            {mobile ? null : <span className="mx-1 h-5 border-l" aria-hidden="true" />}
            <span className="flex items-center gap-1">
              {icon(Minus, t('writing.native.zoomOut'), !session || state.zoom <= 25, () =>
                session?.zoom(state.zoom - 10)
              )}
              <div className="w-20">
                <NativeSelect
                  aria-label={t('writing.native.zoom')}
                  className={mobile ? 'h-10 px-1 text-sm' : 'h-8 px-1 text-sm'}
                  value={Math.round(state.zoom)}
                  disabled={!session}
                  onChange={event => session?.zoom(Number(event.target.value))}
                >
                  {[...new Set([25, 50, 75, 100, 125, 150, 200, 250, 300, Math.round(state.zoom)])]
                    .sort((a, b) => a - b)
                    .map(value => (
                      <option key={value} value={value}>
                        {value}%
                      </option>
                    ))}
                </NativeSelect>
              </div>
              {icon(Plus, t('writing.native.zoomIn'), !session || state.zoom >= 300, () =>
                session?.zoom(state.zoom + 10)
              )}
              {icon(Maximize2, t('writing.native.fit'), !session, () => session?.fit())}
            </span>
          </span>
        </div>
        <WordFormatBar
          lng={lng}
          disabled={disabled || !state.hasCursor}
          hasSelection={state.hasSelection}
          formatting={state.formatting}
          paragraph={state.paragraph}
          onFormat={patch => void run(port => port.format(patch))}
          onParagraph={patch => void run(port => port.paragraph(patch))}
          link={{
            current: state.link,
            onLink: (href, text) => void run(port => port.link(href, text)),
          }}
          tools={
            <WordDocumentTools
              lng={lng}
              hasCursor={state.hasCursor}
              insertion={{
                image: insertImage,
                table: (rows, columns) => {
                  void run(port => port.table(rows, columns));
                },
                disabled: disabled || !state.hasCursor,
                busy: false,
                failed: false,
                retryable: false,
                retry: () => {},
                cellLimit,
                message: t('writing.insertion.hint'),
              }}
              page={{
                value: state.orientation,
                disabled,
                onChange: value => void run(port => port.orientation(value)),
              }}
              figures={figures}
            />
          }
        />
      </WritingToolSlot>
    </div>
  );
}
