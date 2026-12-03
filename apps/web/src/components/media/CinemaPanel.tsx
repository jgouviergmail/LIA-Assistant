'use client';

/**
 * The films at the cinema in the person's country: the views, what narrows them (genres,
 * and where the films come from), the posters, and a film's details; and « My list », the
 * films the person keeps to watch (`WatchlistView`), each poster's bookmark saved through
 * the ONE writer of the list.
 *
 * A listing TMDB cut (`complete: false`) says so, and so does an origin's cut that left
 * films out because their origin could not be read (`origin_unread`): never a silent
 * absence. The list grows by pages, each its own read, and states how many it holds. A
 * cinema the instance does not offer says so. TMDB's credit stands in the section's
 * settings (`settings/MediaCredits`), not on the page.
 */

import { useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { RetryButton } from '@/components/ui/retry-button';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { Skeleton } from '@/components/ui/skeleton';
import {
  useCinemaGenres,
  useCinemaPage,
  useCinemaTitleSearch,
  useMediaPreferences,
} from '@/hooks/useMedia';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { Info, RefreshCw, Search, Ticket } from '@/lib/icons';
import { languageOf } from '@/i18n/settings';
import { shortDate } from '@/lib/media/format';
import { cn } from '@/lib/utils';
import {
  type CinemaCut,
  type CinemaFilm,
  type CinemaPage,
  type CinemaTabView,
  type CinemaView,
  type SearchAnswer,
} from '@/types/media';
import { CinemaFilmCard } from './CinemaFilmCard';
import { useLatest } from '@/hooks/useAssistCall';
import { searchedCinemaChoices } from './ai/apply-search';
import { MediaQueryControls } from './ai/MediaQueryControls';
import { CinemaChoices, WHOLE_CINEMA } from './CinemaChoices';
import { CinemaFilmDialog, type FilmPreview } from './CinemaFilmDialog';
import { movieWriter, type WatchlistWriter } from './use-watchlist-writer';
import { useMediaWatchlist } from './MediaWatchlistProvider';
import { useArrivingPageFocus } from './use-arriving-page-focus';
import type { MediaOpenRequest } from './open-request';
import { WatchlistView } from './WatchlistView';
import { WatchlistUnread } from './WatchlistUnread';
import { POSTER_GRID } from './poster-layout';
import { MediaTitleField } from './MediaQueryBar';
import { CinemaTitleResults } from './CinemaTitleResults';
import { SAVED_WORK_GRID } from './SavedWorkRow';

/** How many posters of the first page load at once (the first two rows on a wide screen). */
const EAGER_POSTERS = 12;

interface CinemaPanelProps {
  visible?: boolean;
  initialView: CinemaTabView | null;
  onLinkChange: (view: CinemaTabView | null) => void;
  /** Whether the section's AI is offered: its controls are drawn only then. */
  ai?: boolean;
  /** What the page adds to the AI corner, above the search in plain words (tonight's question). */
  assist?: ReactNode;
  /** A film another part of the page asks this panel to open. */
  request?: MediaOpenRequest | null;
}

/**
 * The film dialog's target: the one the panel opened, or a request it has not closed.
 *
 * Derived during render: a request is shown until its own number is closed.
 */
function useFilmTarget(request: MediaOpenRequest | null | undefined) {
  const [opened, setOpened] = useState<FilmPreview | null>(null);
  const [closed, setClosed] = useState<number | null>(null);
  const asked = request?.kind === 'film' && request.id !== closed ? request : null;
  const close = () => (asked ? setClosed(asked.id) : setOpened(null));
  return { film: asked ? asked.film : opened, setOpened, close };
}

function RowsSkeleton({ count }: { count: number }) {
  return (
    <>
      {Array.from({ length: count }, (_, index) => (
        <Skeleton key={index} className="h-[7.5rem] w-full rounded-surface" />
      ))}
    </>
  );
}

function PostersSkeleton({ count }: { count: number }) {
  return (
    <>
      {Array.from({ length: count }, (_, index) => (
        <Skeleton key={index} className="aspect-[2/3] w-full rounded-surface" />
      ))}
    </>
  );
}

function CinemaSlice({
  view,
  cut,
  offset,
  render,
}: {
  view: CinemaView | null;
  cut: CinemaCut;
  offset: number;
  render: (films: CinemaFilm[], first: boolean) => ReactNode;
}) {
  const { t } = useTranslation();
  const slice = useCinemaPage(view, cut, offset);
  useArrivingPageFocus(slice.data?.items[0]?.tmdb_id ?? null);
  if (slice.error) {
    return (
      <div className="col-span-full flex flex-wrap items-center justify-between gap-2 rounded-surface border bg-card p-3 text-sm">
        <span>{t('media.cinema.states.error_title')}</span>
        <RetryButton
          size="sm"
          busy={slice.loading || slice.refreshing}
          onRetry={() => void slice.refetch()}
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          {t('media.cinema.states.retry')}
        </RetryButton>
      </div>
    );
  }
  if (slice.loading || !slice.data) return <PostersSkeleton count={6} />;
  return <>{render(slice.data.items, false)}</>;
}

function WeekLine({ page }: { page: CinemaPage }) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  if (page.view !== 'this_week' || !page.week_start || !page.week_end) return null;
  return (
    <p className="text-sm text-muted-foreground">
      {t('media.cinema.week', {
        start: shortDate(page.week_start, lang),
        end: shortDate(page.week_end, lang),
      })}
    </p>
  );
}

function Unread({
  page,
  failed,
  retrying,
  onRetry,
}: {
  page: CinemaPage | undefined;
  failed: boolean;
  /** The failed read is on its way again: the failure stays said until it lands. */
  retrying: boolean;
  onRetry: () => void;
}) {
  const { t } = useTranslation();
  if (!failed && page?.state === 'unavailable') {
    return (
      <EmptyState
        icon={Ticket}
        title={t('media.cinema.states.unavailable_title')}
        description={t('media.cinema.states.unavailable')}
      />
    );
  }
  return (
    <EmptyState
      variant="page"
      icon={Ticket}
      title={t('media.cinema.states.error_title')}
      description={t('media.cinema.states.error')}
      action={{
        label: t('media.cinema.states.retry'),
        icon: RefreshCw,
        onClick: onRetry,
        busy: retrying,
      }}
    />
  );
}

/** What a listing says beside its films: the week it covers, a cut, films it could not place. */
function ListingNotes({ page }: { page: CinemaPage }) {
  const { t } = useTranslation();
  return (
    <>
      <WeekLine page={page} />
      {!page.complete ? (
        <InfoBox role="status" className="flex items-start gap-2 text-xs text-muted-foreground">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          {t('media.cinema.cut')}
        </InfoBox>
      ) : null}
      {page.origin_unread > 0 ? (
        // Said, never read as « not from there »: the films nobody could place.
        <InfoBox role="status" className="flex items-start gap-2 text-xs text-muted-foreground">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          {t('media.cinema.origin_unread', { count: page.origin_unread })}
        </InfoBox>
      ) : null}
    </>
  );
}

/** A view that holds no film: nothing showing, or nothing the filters left (with its way out). */
function NoFilm({
  page,
  narrowed,
  onWhole,
}: {
  page: CinemaPage;
  /** Whether a genre or an origin narrows the view. */
  narrowed: boolean;
  onWhole: () => void;
}) {
  const { t } = useTranslation();
  if (!narrowed) {
    return (
      <EmptyState reason="no-data" icon={Ticket} description={t('media.cinema.states.empty')} />
    );
  }
  return (
    <div className="space-y-3">
      {/* An origin's cut may be empty BECAUSE films could not be placed: that is said first. */}
      <ListingNotes page={page} />
      <EmptyState
        reason="no-match"
        icon={Search}
        description={t('media.cinema.states.no_match')}
        action={{ label: t('media.tv.filters.reset'), onClick: onWhole }}
      />
    </div>
  );
}

interface FilmPagesProps {
  view: CinemaView | null;
  cut: CinemaCut;
  /** The listing's first page, which holds at least one film. */
  page: CinemaPage;
  writer: WatchlistWriter;
  onOpen: (film: FilmPreview) => void;
}

/** The films of a view: its first page, then one more page a press, each its own read. */
function FilmPages({ view, cut, page, writer, onOpen }: FilmPagesProps) {
  const { t } = useTranslation();
  const requestKey = JSON.stringify([view, [...cut.genres].sort((a, b) => a - b), cut.origin]);
  // The pages asked beyond the first belong to ONE request: another view or cut starts over.
  const [more, setMore] = useState({ key: requestKey, pages: 0 });
  const extraPages = more.key === requestKey ? more.pages : 0;
  const posters = (films: CinemaFilm[], eagerFirst: boolean) =>
    films.map((film, index) => (
      <CinemaFilmCard
        key={film.tmdb_id}
        film={film}
        eager={eagerFirst && index < EAGER_POSTERS}
        // A film still to come says when; one showing needs no date on its poster.
        showRelease={view === 'upcoming'}
        onOpen={onOpen}
        writer={writer}
      />
    ));
  const shown = Math.min(page.total, page.limit * (extraPages + 1));
  return (
    <div className="space-y-3">
      <ListingNotes page={page} />
      <div className={POSTER_GRID}>
        {posters(page.items, true)}
        {Array.from({ length: extraPages }, (_, index) => (
          <CinemaSlice
            key={index}
            view={view}
            cut={cut}
            offset={(index + 1) * page.limit}
            render={posters}
          />
        ))}
      </div>
      {shown < page.total ? (
        <div className="flex justify-center">
          <Button
            variant="outline"
            onClick={() => setMore({ key: requestKey, pages: extraPages + 1 })}
          >
            {t('media.cinema.more_films', { shown, total: page.total })}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

interface CinemaListingProps {
  view: CinemaView | null;
  cut: CinemaCut;
  /** The listing's first page, read by the panel (it names the person's default view). */
  first: ReturnType<typeof useCinemaPage>;
  writer: WatchlistWriter;
  onOpen: (film: FilmPreview) => void;
  /** Take every filter away (what an empty cut offers). */
  onWhole: () => void;
}

/** What the listing shows of its first read: being read, unread, empty, or its films. */
function ListingBody({ view, cut, first, writer, onOpen, onWhole }: CinemaListingProps) {
  const page = first.data;
  if (page === undefined && first.loading) {
    return (
      <div className={POSTER_GRID} aria-hidden="true">
        <PostersSkeleton count={12} />
      </div>
    );
  }
  if (!page || first.error || page.state !== 'ready') {
    return (
      <Unread
        page={page}
        failed={first.error !== null}
        retrying={first.loading || first.refreshing}
        onRetry={() => void first.refetch()}
      />
    );
  }
  if (page.items.length === 0) {
    const narrowed = cut.genres.length > 0 || cut.origin !== null;
    return <NoFilm page={page} narrowed={narrowed} onWhole={onWhole} />;
  }
  return <FilmPages view={view} cut={cut} page={page} writer={writer} onOpen={onOpen} />;
}

/** The films at the cinema: the listing's pages, what it says of a cut or empty one. */
function CinemaListing(props: CinemaListingProps) {
  const { first } = props;
  const page = first.data;
  return (
    <>
      {page === undefined && first.loading ? <LoadingAnnouncement /> : null}
      <div
        aria-busy={first.loading || first.refreshing}
        className={cn('transition-opacity', first.loading && page && 'opacity-60')}
      >
        <ListingBody {...props} />
      </div>
    </>
  );
}

/**
 * The panel's choices: the view (the address follows it), what narrows it, and how a search
 * in plain words lands on them — on the view as it is when the answer lands, never as it was
 * when the words were sent.
 */
function useCinemaChoices(
  initialView: CinemaTabView | null,
  onLinkChange: CinemaPanelProps['onLinkChange']
) {
  const [view, setView] = useState<CinemaTabView | null>(initialView);
  const [cut, setCut] = useState<CinemaCut>(WHOLE_CINEMA);
  const latestView = useLatest(view);
  const chooseView = (next: CinemaTabView) => {
    setView(next);
    onLinkChange(next);
  };
  const applySearch = (answer: SearchAnswer) => {
    if (!answer.cinema) return;
    const current = latestView.current;
    const next = searchedCinemaChoices(current, answer.cinema);
    if (next.view !== null && next.view !== current) chooseView(next.view);
    setCut({ genres: next.genres, origin: next.origin });
  };
  return { view, cut, setCut, chooseView, applySearch };
}

export function CinemaPanel({
  initialView,
  onLinkChange,
  ai = false,
  visible = true,
  assist = null,
  request = null,
}: CinemaPanelProps) {
  const { t } = useTranslation();
  const region = useRef<HTMLDivElement>(null);
  useFocusKeeper(region, {
    fallbacks: () => [region.current?.querySelector<HTMLButtonElement>('button[type="submit"]')],
  });
  const [title, setTitle] = useState('');
  const [query, setQuery] = useState('');
  const { view, cut, setCut, chooseView, applySearch } = useCinemaChoices(
    initialView,
    onLinkChange
  );
  const dialog = useFilmTarget(request);
  const onList = view === 'watchlist';
  const searching = Boolean(query) && !onList;
  const titleRead = useCinemaTitleSearch(query, visible && !onList);
  // The person's list is not the cinema: no listing nor genres are read for it.
  const cinemaView: CinemaView | null = onList ? null : view;
  const first = useCinemaPage(cinemaView, cut, 0, !onList && !searching);
  const genreList = useCinemaGenres(!onList);
  // The genres the person prefers, for « My genres »: unread, the chip shows where to choose.
  const preferences = useMediaPreferences(!onList);
  const { writer: sharedWriter } = useMediaWatchlist();
  const writer = movieWriter(sharedWriter);

  return (
    <div ref={region} className="space-y-3">
      <MediaQueryControls
        ai={ai}
        offered={!onList}
        visible={visible}
        assist={assist}
        tab="cinema"
        onSearch={answer => {
          setQuery('');
          applySearch(answer);
        }}
      >
        {toggle => (
          <CinemaChoices
            shownView={view ?? first.data?.view ?? null}
            filterable={!onList && !searching}
            searching={searching}
            search={
              !onList ? (
                <MediaTitleField
                  scope="cinema-search"
                  value={title}
                  onChange={next => {
                    setTitle(next);
                    if (!next) setQuery('');
                  }}
                  onSearch={() => setQuery(title.trim())}
                  label={t('media.cinema.search_label')}
                  placeholder={t('media.cinema.search_placeholder')}
                />
              ) : null
            }
            genreList={genreList.data}
            preferredGenres={preferences.data?.favorite_cinema_genres}
            cut={cut}
            onView={next => {
              setQuery('');
              chooseView(next);
            }}
            onCut={setCut}
            beside={toggle}
          />
        )}
      </MediaQueryControls>
      <WatchlistUnread />
      {onList ? (
        <WatchlistView
          writer={writer}
          grid={SAVED_WORK_GRID}
          skeleton={count => <RowsSkeleton count={count} />}
          onOpen={dialog.setOpened}
          onBrowse={() => chooseView('all')}
        />
      ) : searching ? (
        <CinemaTitleResults
          read={titleRead}
          writer={writer}
          onOpen={dialog.setOpened}
          onClose={() => setQuery('')}
        />
      ) : (
        <CinemaListing
          view={cinemaView}
          cut={cut}
          first={first}
          writer={writer}
          onOpen={dialog.setOpened}
          onWhole={() => setCut(WHOLE_CINEMA)}
        />
      )}
      <CinemaFilmDialog film={dialog.film} writer={writer} ai={ai} onClose={dialog.close} />
    </div>
  );
}
