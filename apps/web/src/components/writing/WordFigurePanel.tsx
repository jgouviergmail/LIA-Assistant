'use client';

import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import type { FigureState } from '@/hooks/useWritingFigure';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { WritingFigureKind } from '@/types/writing';

/** What a person may type about a figure: the server's own bound, published to the field. */
export const FIGURE_DESCRIPTION_MAX_CHARS = 2000;

/** The sentence of each refusal the server names; any other code reads as the generic one. */
const REFUSALS: Readonly<Record<string, string | undefined>> = {
  writing_assist_busy: 'writing.usage.busy',
  writing_assist_quota: 'writing.usage.writingLimit',
  writing_assist_account_quota: 'writing.usage.accountLimit',
  writing_assist_instance_quota: 'writing.usage.instanceLimit',
  writing_assist_unknown: 'writing.figure.errors.unknown',
  writing_image_unavailable: 'writing.figure.errors.imageUnavailable',
  writing_image_switched_off: 'writing.figure.errors.imageSwitchedOff',
  writing_image_failed: 'writing.figure.errors.imageFailed',
  writing_chart_no_data: 'writing.figure.errors.chartNoData',
  writing_chart_unfaithful: 'writing.figure.errors.chartUnfaithful',
  writing_selection_too_long: 'writing.figure.errors.selectionTooLong',
  writing_figure_format: 'writing.figure.errors.format',
  writing_figure_rate: 'writing.figure.errors.rate',
  writing_figure_invalid: 'writing.figure.errors.invalid',
  writing_figure_gone: 'writing.figure.errors.gone',
  writing_figure_unreachable: 'writing.figure.errors.unreachable',
};

/** The sentence of a figure that produced no picture. */
function refusalKey(code: string): string {
  return REFUSALS[code] ?? 'writing.figure.errors.failed';
}

/**
 * Say, wherever the person is, a figure that ends badly long after it was asked for.
 *
 * The line a figure is asked in may be out of sight by then (a phone's Format sheet closed
 * to keep writing, a folded tool block): a picture that never arrives would then say
 * nothing. A refusal given at once is not told twice: the person is still reading the line.
 *
 * @param lng - The interface language.
 * @param state - Where the figure stands.
 */
export function useFigureNotice(lng: Language, state: FigureState): void {
  const { t } = useTranslation(lng);
  const awaited = useRef(false);
  useEffect(() => {
    if (state.phase === 'waiting' || state.phase === 'placing') {
      awaited.current = true;
      return;
    }
    const late = awaited.current;
    awaited.current = false;
    if (!late) return;
    if (state.phase === 'failed') toast.error(t(refusalKey(state.code)));
    else if (state.phase === 'kept') toast.warning(t('writing.figure.kept'));
  }, [state, t]);
}

/** What the figure commands of a Word document need from their editor. */
export interface FigureControls {
  /** The instance offers image generation: without it only the chart is offered. */
  imageOffered: boolean;
  /** The document cannot be edited now (archived, a proposal opening over it, a save). */
  locked: boolean;
  state: FigureState;
  /** The selection holds something a chart could read. */
  hasData: boolean;
  onImage: (description: string) => void;
  onChart: (request: string) => void;
  onInsertKept: () => void;
  onDismiss: () => void;
}

function busyOf(state: FigureState): boolean {
  return state.phase === 'asking' || state.phase === 'waiting' || state.phase === 'placing';
}

/** The key of what a command still waits for, or null when it can be sent. */
function missingFor(
  kind: WritingFigureKind,
  facts: { hasCursor: boolean; described: boolean; hasData: boolean }
): string | null {
  if (kind === 'chart') return facts.hasData ? null : 'writing.figure.chart.needsData';
  if (!facts.hasCursor) return 'writing.insertion.cursor';
  return facts.described ? null : 'writing.figure.image.needsDescription';
}

/** The key of what a figure under way is doing. */
function progressKey(state: Exclude<FigureState, { phase: 'idle' | 'failed' | 'kept' }>): string {
  if (state.phase === 'placed') return `writing.figure.placed.${state.kind}`;
  if (state.phase === 'placing') return 'writing.figure.placing';
  return `writing.figure.waiting.${state.kind}`;
}

/**
 * What a figure waits for from the person: a refusal to close, a picture to insert. Once
 * answered it leaves, and its pressed button with it: the focus is handed on, never dropped.
 */
function FigureAlert({ className, children }: { className: string; children: ReactNode }) {
  const region = useRef<HTMLDivElement>(null);
  useHandOnLeave(region);
  return (
    <div ref={region} role="alert" className={className}>
      {children}
    </div>
  );
}

/** What the figure is doing, said to every reader as it changes. */
function FigureStatus({
  lng,
  state,
  hasCursor,
  onInsertKept,
  onDismiss,
}: {
  lng: Language;
  state: FigureState;
  hasCursor: boolean;
  onInsertKept: () => void;
  onDismiss: () => void;
}) {
  const { t } = useTranslation(lng);
  if (state.phase === 'idle') return null;
  if (state.phase === 'failed') {
    return (
      <FigureAlert className="flex flex-wrap items-center gap-2 text-sm text-destructive">
        <span>{t(refusalKey(state.code))}</span>
        <Button type="button" size="sm" variant="outline" onClick={onDismiss}>
          {t('writing.figure.dismiss')}
        </Button>
      </FigureAlert>
    );
  }
  if (state.phase === 'kept') {
    return (
      <FigureAlert className="space-y-2 text-sm">
        <p>{t('writing.figure.kept')}</p>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            aria-disabled={!hasCursor || undefined}
            title={hasCursor ? undefined : t('writing.insertion.cursor')}
            onMouseDown={event => event.preventDefault()}
            onClick={() => {
              if (hasCursor) onInsertKept();
            }}
          >
            {t('writing.figure.insertKept')}
          </Button>
          <Button type="button" size="sm" variant="outline" onClick={onDismiss}>
            {t('writing.figure.dismiss')}
          </Button>
        </div>
      </FigureAlert>
    );
  }
  return (
    <p role="status" aria-live="polite" className="text-sm text-muted-foreground">
      {t(progressKey(state))}
    </p>
  );
}

/**
 * The line that opens under the insertion row for a figure: the description of an image the
 * model draws at the caret, or the request for a chart of the selected data.
 */
export function WordFigurePanel({
  lng,
  id,
  kind,
  hasCursor,
  controls,
}: {
  lng: Language;
  id: string;
  kind: WritingFigureKind;
  hasCursor: boolean;
  controls: FigureControls;
}) {
  const { t } = useTranslation(lng);
  const [description, setDescription] = useState('');
  const [request, setRequest] = useState('');
  const hintId = useId();
  const { state } = controls;
  const busy = busyOf(state);
  const image = kind === 'image';
  // What the command waits for, said under the field while it is refused.
  const missing = controls.locked
    ? null
    : missingFor(kind, {
        hasCursor,
        described: description.trim().length > 0,
        hasData: controls.hasData,
      });
  const blocked = controls.locked || busy || missing !== null;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (blocked) return;
    if (image) controls.onImage(description.trim());
    else controls.onChart(request.trim());
  };
  return (
    <form
      id={id}
      aria-label={t(`writing.figure.${kind}.title`)}
      className="basis-full space-y-2 rounded-lg border p-2"
      onSubmit={submit}
    >
      {image ? (
        <Textarea
          label={t('writing.figure.image.label')}
          value={description}
          maxLength={FIGURE_DESCRIPTION_MAX_CHARS}
          rows={3}
          aria-describedby={hintId}
          onChange={event => setDescription(event.target.value)}
        />
      ) : (
        <Input
          label={t('writing.figure.chart.label')}
          value={request}
          maxLength={FIGURE_DESCRIPTION_MAX_CHARS}
          aria-describedby={hintId}
          onChange={event => setRequest(event.target.value)}
        />
      )}
      <p id={hintId} className="text-xs text-muted-foreground">
        {t(missing ?? `writing.figure.${kind}.hint`)}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" isLoading={busy} aria-disabled={blocked || undefined}>
          {t(`writing.figure.${kind}.submit`)}
        </Button>
        <FigureStatus
          lng={lng}
          state={state}
          hasCursor={hasCursor}
          onInsertKept={controls.onInsertKept}
          onDismiss={controls.onDismiss}
        />
      </div>
    </form>
  );
}
