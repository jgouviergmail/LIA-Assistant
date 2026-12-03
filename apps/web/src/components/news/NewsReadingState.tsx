'use client';

/**
 * Whether an article was read: marked when its text comes into view, and toggled by an icon
 * in the reader's bar.
 *
 * The choice is written under the displayed revision and version (a compare-and-set): a
 * choice made while another is on its way waits for it, the last one wins (`NewsReadQueue`).
 * A refused write is said under the bar, with the way to read the article's state again.
 */

import { useEffect, useState, useSyncExternalStore, type RefObject } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import { Eye, EyeOff } from '@/lib/icons';
import { NewsReadQueue } from '@/lib/news/reader-state';
import { newsErrorKey } from '@/lib/news/errors';
import type { NewsStateView } from '@/types/news';

interface StateWrite {
  revision_id: string;
  expected_version: number;
  patch: { read: boolean };
}

interface NewsReadingProps {
  /** The live article; a kept copy has no reading state (`null`). */
  article: string | null;
  revision: string | null;
  version: number;
  read: boolean;
  /** The article's text: presented on screen, it is read. Absent until it is prepared. */
  bodyRef: RefObject<HTMLDivElement | null>;
  /** Whether the text is on the page: nothing is marked read before it is. */
  presented: boolean;
}

/** The article's reading state and the one way to change it. */
export function useNewsReading({
  article,
  revision,
  version,
  read,
  bodyRef,
  presented,
}: NewsReadingProps) {
  const writer = useNewsMutation<StateWrite, NewsStateView>('PATCH');
  const { run } = writer;
  const live = article !== null && revision !== null;
  const [queue] = useState(
    () =>
      new NewsReadQueue(read, version, async (choice, currentVersion) => {
        if (article === null || revision === null) return undefined;
        const answer = await run(`/news/articles/${article}/state`, {
          revision_id: revision,
          expected_version: currentVersion,
          patch: { read: choice },
        });
        return answer?.value;
      })
  );
  const snapshot = useSyncExternalStore(
    queue.subscribe,
    () => queue.snapshot,
    () => queue.snapshot
  );
  useEffect(() => {
    queue.open();
    return () => queue.close();
  }, [queue]);
  useEffect(() => queue.observe(read, version), [queue, read, version]);
  useEffect(() => {
    const node = bodyRef.current;
    if (!node || !live || !presented) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting) && document.visibilityState === 'visible') {
        void queue.presented();
        observer.disconnect();
      }
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [queue, bodyRef, live, presented]);
  return {
    /** Whether the article has a reading state to show and change. */
    available: live && presented,
    read: snapshot.read,
    busy: snapshot.busy,
    failed: snapshot.failed,
    error: writer.error,
    choose: (value: boolean) => void queue.choose(value),
  };
}

export type NewsReading = ReturnType<typeof useNewsReading>;

/** The bar's icon: pressed once read; a press marks the article unread again, or read. */
export function NewsReadToggle({ reading }: { reading: NewsReading }) {
  const { t } = useTranslation();
  const label = t(reading.read ? 'news.reader.mark_unread' : 'news.reader.mark_read');
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      aria-pressed={reading.read}
      aria-label={label}
      title={label}
      aria-busy={reading.busy || undefined}
      onClick={() => reading.choose(!reading.read)}
      className={reading.read ? 'text-primary' : undefined}
    >
      {reading.read ? <Eye aria-hidden="true" /> : <EyeOff aria-hidden="true" />}
    </Button>
  );
}

/** A refused reading-state write, and the way to read the article's state again. */
export function NewsReadFailure({
  reading,
  onReload,
}: {
  reading: NewsReading;
  onReload: () => Promise<void>;
}) {
  const { t } = useTranslation();
  if (!reading.failed) return null;
  return (
    <InfoBox variant="error" role="alert">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p>{t(newsErrorKey(reading.error))}</p>
        <Button
          variant="outline"
          size="sm"
          onClick={() =>
            void onReload().catch(() => {
              /* The reader displays the failure. */
            })
          }
        >
          {t('news.reader.reload')}
        </Button>
      </div>
    </InfoBox>
  );
}
