'use client';

/**
 * The News magazine: one page of the feed composed as a front page, on a wide screen only
 * (owner, 2026-12-03).
 *
 * ONE sheet, the one surface: its stories have no edge, shadow or ground of their own and are
 * parted by rules, a hairline between modules, between rows and between stacked stories, a
 * column rule in the gutter between two cells. No column ends on a hole: a stack shorter than
 * its row spreads its stories, the rule between two of them in the middle of the space, and a
 * story alone in its cell lets its visual take what the row leaves. The sheet opens on its
 * edition: the day and the hour the selection was taken (`snapshot_at`), in the account's time
 * zone. The composition is `composeMagazine`'s — three columns, four from 98rem — in the feed's
 * order: a layout varies sizes, never the order.
 *
 * A change of columns (a window crossing 98rem) moves stories into other cells: the keyboard
 * stays on the article it was on (`useFocusKeeper`, every story keyed).
 */

import { Fragment, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { useAuth } from '@/hooks/useAuth';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import type { Language } from '@/i18n/settings';
import { accountTimezone } from '@/lib/account-timezone';
import {
  composeMagazine,
  type MagazineCell,
  type MagazineModule,
  type MagazineRow,
} from '@/lib/news/magazine';
import { NEWS_MAGAZINE_WIDE_QUERY, newsEdition } from '@/lib/news/presentation';
import { cn } from '@/lib/utils';
import type { NewsPageData } from '@/types/news';
import { NewsMagazineStory } from './NewsMagazineStory';

/** A row's equal tracks: one to four. */
const TRACKS: Readonly<Record<number, string>> = {
  1: 'grid-cols-1',
  2: 'grid-cols-2',
  3: 'grid-cols-3',
  4: 'grid-cols-4',
};
const SPANS: Readonly<Record<number, string>> = {
  1: 'col-span-1',
  2: 'col-span-2',
  3: 'col-span-3',
  4: 'col-span-4',
};
/** The column rule before a cell, in the middle of the 40 px gutter. */
const COLUMN_RULE = 'before:absolute before:inset-y-0 before:-left-5 before:w-px before:bg-border';

interface Shared {
  lng: Language;
  saveAllowed: boolean;
  onOpen?: (id: string) => void;
}

/** The sheet's head: the day and the hour this page was taken, between its rules. */
function Edition({ at, lng }: { at: string; lng: Language }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { date, time } = newsEdition(at, lng, accountTimezone(user));
  return (
    <p
      data-news-edition
      className="mb-8 border-b border-t-[3px] border-double py-2.5 text-center text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground"
    >
      <time dateTime={at}>{t('news.magazine.edition', { date, time })}</time>
    </p>
  );
}

function Cell({ cell, eager, shared }: { cell: MagazineCell; eager: boolean; shared: Shared }) {
  return (
    <div
      data-news-cell
      className={cn(
        'relative flex min-w-0 flex-col',
        SPANS[cell.span],
        cell.start > 1 && COLUMN_RULE
      )}
    >
      {cell.stories.map((story, index) => (
        <Fragment key={story.item.id}>
          {index > 0 ? (
            // Grows with what the row leaves, so that the rule stays between the two stories.
            <span aria-hidden="true" className="flex min-h-9 flex-1 items-center">
              <span className="h-px w-full bg-border" />
            </span>
          ) : null}
          <NewsMagazineStory
            story={story}
            eager={eager}
            // Alone in its cell, a story fills its row: no column ends on a hole.
            fill={cell.stories.length === 1}
            {...shared}
          />
        </Fragment>
      ))}
    </div>
  );
}

function Row({ row, eager, shared }: { row: MagazineRow; eager: boolean; shared: Shared }) {
  return (
    <div
      data-news-row
      className={cn('grid gap-x-10 py-7 first:pt-0 last:pb-0', TRACKS[row.tracks])}
    >
      {row.cells.map(cell => (
        <Cell key={cell.stories[0].item.id} cell={cell} eager={eager} shared={shared} />
      ))}
    </div>
  );
}

function Part({ part, eager, shared }: { part: MagazineModule; eager: boolean; shared: Shared }) {
  return (
    <div data-news-module={part.kind} className="divide-y py-9 first:pt-0 last:pb-0">
      {part.rows.map(row => (
        <Row key={row.cells[0].stories[0].item.id} row={row} eager={eager} shared={shared} />
      ))}
    </div>
  );
}

export function NewsMagazine({
  page,
  lng,
  saveAllowed,
  onOpen,
}: {
  page: NewsPageData;
  lng: Language;
  saveAllowed: boolean;
  onOpen?: (id: string) => void;
}) {
  const wide = useMediaQuery(NEWS_MAGAZINE_WIDE_QUERY);
  const sheet = useRef<HTMLDivElement>(null);
  useFocusKeeper(sheet);
  const shared: Shared = { lng, saveAllowed, onOpen };
  return (
    <div
      ref={sheet}
      data-news-magazine
      className="@container min-w-0 rounded-surface border bg-card p-6 shadow-[var(--lia-shadow-sm)] xl:p-8"
    >
      <Edition at={page.snapshot_at} lng={lng} />
      <div className="divide-y">
        {composeMagazine(page.items, wide ? 4 : 3).map((part, index) => (
          <Part
            key={`${part.kind}:${part.rows[0].cells[0].stories[0].item.id}`}
            part={part}
            // The front is the first screen: its pictures load at once.
            eager={index === 0}
            shared={shared}
          />
        ))}
      </div>
    </div>
  );
}
