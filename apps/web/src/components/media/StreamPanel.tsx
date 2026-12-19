'use client';

/**
 * Stream: the selection of films and series the followed platforms offer in a country, a
 * title looked up beyond it, and the works the person keeps.
 *
 * A platform is drawn with its logo wherever it is named: the region's logos are published
 * once for the panel (`PlatformLogosProvider`). A list is laid out mixed or under each
 * platform, the device's choice, shared by the catalogue and « My list ». The sources'
 * credits stand in the section's settings (`settings/MediaCredits`), not on the page.
 */

import { useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useMediaPreferences } from '@/hooks/useMedia';
import { useMediaStream, useStreamGenres, useStreamTitleSearch } from '@/hooks/useMediaStream';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import type { MediaPreferences, SearchAnswer } from '@/types/media';
import { searchedStreamChoices } from './ai/apply-search';
import type { StreamFilters, StreamPagination, StreamTabView } from '@/types/media-stream';
import { WatchlistUnread } from './WatchlistUnread';
import type { MediaOpenRequest } from './open-request';
import { PlatformLogosProvider } from './PlatformMark';
import { StreamQueryControls } from './StreamQueryControls';
import { useStreamGrouping } from './StreamGrouping';
import { useStreamPageSize } from './stream-page-size';
import { StreamListing } from './StreamListing';
import { StreamTitleSearch } from './StreamTitleSearch';
import { MediaTitleField } from './MediaQueryBar';
import { FILTERS_BUTTON_FOCUS, panelFocusFallbacks } from './MediaFilters';
import { StreamWatchlist } from './StreamWatchlist';
import { StreamWorkDialog, type WorkPreview } from './StreamWorkDialog';
import { useRequestedDialog } from './use-requested-dialog';

interface Props {
  visible: boolean;
  ai?: boolean;
  assist?: ReactNode;
  initialView: StreamTabView | null;
  initialCountry: string | null;
  onLinkChange: (view: StreamTabView, country: string) => void;
  request?: MediaOpenRequest | null;
  /** The person closed the work's dialog (`useRequestedDialog`). */
  onDialogClosed?: () => void;
}
const FIRST_PAGE: StreamPagination = { generation: null, origin_revision: null, offset: 0 };

function ReadyStream({ preferences, ...props }: Props & { preferences: MediaPreferences }) {
  const { t } = useTranslation();
  const region = useRef<HTMLDivElement>(null);
  useFocusKeeper(region, { fallbacks: () => panelFocusFallbacks(region.current) });
  const [title, setTitle] = useState('');
  const [grouping, setGrouping] = useStreamGrouping();
  const { view, filters, pagination, setPagination, chooseView, change } = useStreamChoices(
    preferences,
    props
  );
  const target = useWorkTarget(props.request, filters.country, props.onDialogClosed);
  const kind = filters.kind === 'all' ? null : filters.kind;
  const onList = view === 'watchlist';
  const titleSearch = useStreamTitleSearch(props.visible && !onList);
  const searching = titleSearch.requested && !onList;
  const pageSize = useStreamPageSize();
  const read = useMediaStream(
    filters,
    pagination,
    props.visible && !onList && !searching,
    pageSize.size
  );
  const genres = useStreamGenres(props.visible && !onList);
  const applySearch = (answer: SearchAnswer, requestId: string) => {
    if (answer.tab !== 'stream' || !answer.stream) return;
    const next = searchedStreamChoices(filters, answer.stream);
    change(next, next.view ?? 'all');
    const words = answer.stream.title_words ?? '';
    setTitle(words);
    titleSearch.clear();
    if (words)
      titleSearch.search(words, next.country, next.kind === 'all' ? null : next.kind, requestId);
  };
  const refresh = async () => {
    // A generation read again starts at its first page; a platform's page is read in place.
    const inPlace = Boolean(read.data?.platform_window);
    try {
      await read.verify(
        Boolean(read.data?.origin_generation) || Boolean(read.data?.page?.origin_unread)
      );
      if (!inPlace) setPagination(FIRST_PAGE);
    } catch {
      /* useApiMutation retains the typed failure, rendered by StreamListing. */
    }
  };
  return (
    <PlatformLogosProvider country={filters.country} enabled={props.visible}>
      <div ref={region} className="space-y-3">
        <StreamQueryControls
          filters={filters}
          view={view}
          genres={genres.data}
          preferences={preferences}
          onChange={next => {
            titleSearch.clear();
            if (next.country !== filters.country || next.kind !== filters.kind) setTitle('');
            change(next);
          }}
          onView={next => {
            titleSearch.clear();
            chooseView(next);
          }}
          searching={searching}
          search={
            !onList ? (
              <MediaTitleField
                scope="stream-search"
                value={title}
                onChange={next => {
                  setTitle(next);
                  if (!next) titleSearch.clear();
                }}
                onSearch={() => titleSearch.search(title, filters.country, kind)}
                label={t('media.stream.search_label')}
                placeholder={t('common.search')}
              />
            ) : null
          }
          ai={props.ai}
          visible={props.visible}
          assist={props.assist}
          onSearch={applySearch}
        />
        {genres.error && !onList ? (
          <div role="status" className="flex flex-wrap items-center gap-2 text-sm">
            <span>{t('media.settings.genres_unavailable')}</span>
            <RetryButton size="sm" busy={genres.refreshing} onRetry={() => void genres.refetch()}>
              {t('media.cinema.states.retry')}
            </RetryButton>
          </div>
        ) : null}
        <WatchlistUnread />
        {onList ? (
          <StreamWatchlist
            kind={kind}
            country={filters.country}
            visible={props.visible}
            grouping={grouping}
            onGrouping={setGrouping}
            onOpen={target.open}
            onBrowse={() => chooseView('all')}
            onClearKind={() => {
              // The list re-reads its format; keep the keyboard on its filter control.
              region.current
                ?.querySelector<HTMLElement>(FILTERS_BUTTON_FOCUS)
                ?.focus({ preventScroll: true });
              change({ ...filters, kind: 'all' });
            }}
          />
        ) : searching ? (
          <StreamTitleSearch read={titleSearch} onOpen={target.open} />
        ) : (
          <StreamListing
            read={read}
            view={filters.view ?? 'all'}
            pageSize={pageSize.size}
            pageSizes={pageSize.sizes}
            onPageSize={size => {
              // Another page length starts the selection again: an offset belongs to a length.
              setPagination(FIRST_PAGE);
              pageSize.choose(size);
            }}
            onOpen={target.open}
            onPage={setPagination}
            onRefresh={() => void refresh()}
          />
        )}
        <StreamWorkDialog
          work={props.visible ? target.work : null}
          country={target.country}
          onClose={target.close}
          ai={props.ai}
        />
      </div>
    </PlatformLogosProvider>
  );
}

export function StreamPanel(props: Props) {
  const { t } = useTranslation();
  const preferences = useMediaPreferences();
  if (preferences.data) return <ReadyStream {...props} preferences={preferences.data} />;
  if (preferences.error)
    return (
      <div role="status" className="space-y-2">
        <p>{t('media.settings.read_failed')}</p>
        <RetryButton busy={preferences.refreshing} onRetry={() => void preferences.refetch()}>
          {t('media.cinema.states.retry')}
        </RetryButton>
      </div>
    );
  return <Skeleton className="h-72" />;
}

function useStreamChoices(preferences: MediaPreferences, props: Props) {
  const [view, setView] = useState<StreamTabView>(props.initialView ?? preferences.stream_view);
  const [filters, setFilters] = useState<StreamFilters>(() => ({
    country: props.initialCountry ?? preferences.country,
    view: view === 'watchlist' ? 'all' : view,
    kind: preferences.stream_kind ?? 'all',
    platform: null,
    genres: [],
    origin: null,
  }));
  const [pagination, setPagination] = useState(FIRST_PAGE);
  const chooseView = (next: StreamTabView) => {
    setView(next);
    setPagination(FIRST_PAGE);
    if (next !== 'watchlist') setFilters(current => ({ ...current, view: next }));
    props.onLinkChange(next, filters.country);
  };
  const change = (next: StreamFilters, nextView: StreamTabView = view) => {
    setView(nextView);
    setFilters(next);
    setPagination(FIRST_PAGE);
    props.onLinkChange(nextView, next.country);
  };
  return { view, filters, pagination, setPagination, chooseView, change };
}

/** The work dialog's target: a work the panel opened, or a request it has not closed. */
function useWorkTarget(
  request: Props['request'],
  country: string,
  onClosed: (() => void) | undefined
) {
  const dialog = useRequestedDialog<'work', WorkPreview>(
    request,
    'work',
    asked => ({ ref: asked.ref }),
    onClosed
  );
  return {
    work: dialog.target,
    country: dialog.asked?.country ?? country,
    open: dialog.open,
    close: dialog.close,
  };
}
