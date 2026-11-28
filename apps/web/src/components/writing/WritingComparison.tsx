'use client';

import { useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import { describeTextChanges } from '@/lib/writing/text-changes';
import { ChangeWalk } from './ChangeWalk';

/** Words a version removed: struck, on the red of a deletion. */
export function Removed({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <del className={cn('rounded-sm bg-destructive/25 text-foreground', className)}>{children}</del>
  );
}

/** Words a version added: on the green of an insertion. */
export function Added({ children }: { children: ReactNode }) {
  return <mark className="rounded-sm bg-success/30 text-foreground">{children}</mark>;
}

/**
 * What one version changed, read in a single text: the words it removed struck in red where
 * they stood, the words it added in green. The text opens on its first change, and the changes
 * are walked one by one; a version with nothing before it (`before` null) is shown as it is.
 */
export function WritingComparison({
  before,
  after,
  lng,
  details,
}: {
  before: string | null;
  after: string;
  lng: Language;
  /** What else the version changed (its title, its protected passages, its formatting). */
  details?: ReactNode;
}) {
  const { t } = useTranslation(lng);
  const box = useRef<HTMLDivElement>(null);
  // The comparison is the costly part (a word alignment): once per pair of texts, never per
  // step of the walk.
  const spans = useMemo(
    () => (before === null ? [] : describeTextChanges(before, after)),
    [before, after]
  );
  const [walk, setWalk] = useState({ spans, at: 0 });
  // Another pair of texts starts on its own first change.
  const at = walk.spans === spans ? walk.at : 0;

  // Only the text turns: the page and the buttons stay under the pointer.
  useLayoutEffect(() => {
    const frame = box.current;
    const change = frame?.querySelector<HTMLElement>(`[data-change="${at}"]`);
    if (!frame || !change) return;
    frame.scrollTop = change.offsetTop - (frame.clientHeight - change.offsetHeight) / 2;
  }, [spans, at]);

  const step = (by: number) => setWalk({ spans, at: (at + by + spans.length) % spans.length });

  return (
    <section
      aria-label={t('writing.versionChanges')}
      className="min-w-0 space-y-2 rounded-lg border bg-background p-3"
    >
      {spans.length > 0 && <ChangeWalk lng={lng} at={at} total={spans.length} onStep={step} />}
      {/* `relative`: a change measures its place from the top of this text. The text turns in
          its own box, so the box is a stop of the keyboard: its arrows turn it too. */}
      <div
        ref={box}
        role="group"
        aria-label={t('writing.content')}
        tabIndex={0}
        className="relative max-h-[60svh] overflow-auto rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <p className="whitespace-pre-wrap break-words" dir="auto">
          {spans.length === 0 && (after || t('writing.emptyText'))}
          {spans.map((span, index) => (
            <span key={span.start}>
              {after.slice(spans[index - 1]?.end ?? 0, span.start)}
              <span
                data-change={index}
                aria-current={index === at || undefined}
                className="rounded-sm aria-[current]:ring-2 aria-[current]:ring-ring"
              >
                {span.removed && (
                  <Removed className={span.end > span.start ? 'me-1' : undefined}>
                    {span.removed}
                  </Removed>
                )}
                {span.end > span.start && <Added>{after.slice(span.start, span.end)}</Added>}
              </span>
            </span>
          ))}
          {spans.length > 0 && after.slice(spans.at(-1)?.end ?? 0)}
        </p>
      </div>
      {details}
    </section>
  );
}
