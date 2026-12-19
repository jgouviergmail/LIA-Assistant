'use client';

/**
 * The « Média » destination: TV, cinema and streaming in the person's country.
 *
 * The address names the tab, the view and the day (`lib/media/url-state.ts`), so
 * a link opens the page where it points and a reload keeps it there. A link may
 * also name a broadcast or film (the home card, the airing alert): it opens in its dialog
 * once, and the address then names the view alone. A tab is read the first time
 * it is opened and then kept: going back to it finds the view and the filters as
 * they were left, without a read. With the section's AI, tonight's card sits
 * above the tabs, and a pick opens its dialog in its own tab.
 *
 * Phone first (owner, 2026-11-27): the title and the tabs share ONE line, the
 * page's sentence waits for a wider screen, and the first screen is the programmes'.
 */

import { useRouter, useSearchParams } from 'next/navigation';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useFeedReturn } from '@/components/feed/FeedVisit';
import { EmptyState } from '@/components/ui/empty-state';
import { SectionHeader } from '@/components/ui/section-header';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { CalendarClock, Clapperboard, Ticket, Video } from '@/lib/icons';
import { mediaSearch, readMediaLink, type MediaLink } from '@/lib/media/url-state';
import type { CinemaTabView, TvView } from '@/types/media';
import type { StreamTabView } from '@/types/media-stream';
import { TonightAsk, TonightCard, useTonightPicks } from './ai/TonightCard';
import { CinemaPanel } from './CinemaPanel';
import { MediaWatchlistProvider } from './MediaWatchlistProvider';
import { MediaRecords } from './MediaRecords';
import { MediaUsageToday } from './MediaUsageToday';
import { askFor, MediaOpenerContext, type MediaOpener } from './media-opener';
import type { MediaOpenRequest } from './open-request';
import { TvPanel } from './TvPanel';
import { StreamPanel } from './StreamPanel';

type MediaTab = MediaLink['tab'];

interface MediaLinks {
  tab: MediaTab;
  tv: { view: TvView | null; day: string | null };
  cinema: { view: CinemaTabView | null };
  stream: { view: StreamTabView | null; country: string | null };
}

function linksFrom(link: MediaLink): MediaLinks {
  return {
    tab: link.tab,
    tv: link.tab === 'tv' ? { view: link.view, day: link.day } : { view: null, day: null },
    cinema: { view: link.tab === 'cinema' ? link.view : null },
    stream:
      link.tab === 'stream'
        ? { view: link.view, country: link.country }
        : { view: null, country: null },
  };
}

function activeLink(links: MediaLinks): MediaLink {
  if (links.tab === 'stream') return { tab: 'stream', ...links.stream };
  return links.tab === 'cinema'
    ? { tab: 'cinema', view: links.cinema.view }
    : { tab: 'tv', view: links.tv.view, day: links.tv.day };
}

/** The exact programme or film named by an address, independently of listing order. */
function addressRequest(link: MediaLink): MediaOpenRequest | null {
  if (link.tab === 'stream' && link.work)
    return { id: 1, kind: 'work', ref: link.work, country: link.country };
  if (link.tab === 'cinema' && link.film) {
    return { id: 1, kind: 'film', film: { tmdb_id: link.film } };
  }
  return link.tab === 'tv' && link.broadcast
    ? { id: 1, kind: 'broadcast', ref: link.broadcast, seen: null, zone: null }
    : null;
}

/** The address follows the page without a navigation: the back button leaves the page. */
function writeAddress(link: MediaLink) {
  const url = new URL(window.location.href);
  url.search = mediaSearch(link);
  window.history.replaceState(window.history.state, '', url);
}

interface MediaPageProps {
  /** Whether the instance offers the section now; `null` while the configuration loads. */
  available: boolean | null;
  /** Whether the section's AI is offered: its controls are drawn only then. */
  aiAvailable?: boolean;
}

/** What a pick of tonight's card asks a panel to open, before its number is given. */
type OpenAsk =
  | Omit<Extract<MediaOpenRequest, { kind: 'broadcast' }>, 'id'>
  | Omit<Extract<MediaOpenRequest, { kind: 'film' }>, 'id'>
  | Omit<Extract<MediaOpenRequest, { kind: 'work' }>, 'id'>;

export function MediaPage({ available, aiAvailable = false }: MediaPageProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [arrival] = useState(() => readMediaLink(new URLSearchParams(searchParams.toString())));
  const [links, setLinks] = useState<MediaLinks>(() => linksFrom(arrival));
  // A tab is mounted the first time it is opened, then kept (hidden) with its state.
  const [opened, setOpened] = useState<ReadonlySet<MediaTab>>(() => new Set([links.tab]));
  const [request, setRequest] = useState<MediaOpenRequest | null>(() => addressRequest(arrival));
  // The dialog an address opened, until the person closes it: opened by a card of the feed, it
  // is the feed's way back (ADR-422 amendment 2026-12-17), the frame's lying under it.
  const [arrivalDialog, setArrivalDialog] = useState(() => addressRequest(arrival) !== null);
  const feedReturn = useFeedReturn(arrivalDialog);
  const dialogClosed = () => {
    if (!arrivalDialog) return;
    setArrivalDialog(false);
    if (feedReturn) router.push(feedReturn.href, { scroll: false });
  };
  // Tonight's picks are the page's: asked from either tab's AI corner, shown above both.
  const picks = useTonightPicks();
  const assist = aiAvailable ? <TonightAsk picks={picks} /> : null;

  // The address follows what is shown, after each change; at the first render, only to drop
  // an item it named, now open (a reload must not open it again). A panel's change is
  // folded into what IS shown then: an answer landing on a tab the person left updates that
  // tab's link without bringing it back.
  const opening = useRef(true);
  useEffect(() => {
    if (opening.current) {
      opening.current = false;
      if (addressRequest(arrival)) writeAddress(activeLink(links));
      return;
    }
    writeAddress(activeLink(links));
  }, [arrival, links]);
  const chooseTab = useCallback((value: string) => {
    const tab: MediaTab = value === 'stream' || value === 'cinema' ? value : 'tv';
    setOpened(current => new Set([...current, tab]));
    setLinks(current => ({ ...current, tab }));
  }, []);
  // A pick of tonight's card, or a work a filmography names: its tab comes forward and opens it.
  const openPick = useCallback(
    (ask: OpenAsk) => {
      chooseTab(ask.kind === 'film' ? 'cinema' : ask.kind === 'work' ? 'stream' : 'tv');
      setRequest(current => ({ ...ask, id: (current?.id ?? 0) + 1 }));
    },
    [chooseTab]
  );
  // A work a filmography names opens in the sheet of its kind (`media-opener.ts`).
  const tab = links.tab;
  const opener = useMemo<MediaOpener>(
    () => ({ openWork: work => openPick(askFor(work, tab)) }),
    [openPick, tab]
  );

  return (
    <Tabs value={links.tab} onValueChange={chooseTab} className="space-y-3 pb-10 sm:space-y-4">
      <div className="space-y-1.5">
        {/* One line where it holds; at the narrowest width the tabs take the next one, and
            the title is never broken. */}
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
          <SectionHeader
            level={1}
            title={t('media.title')}
            icon={Clapperboard}
            className="shrink-0"
          />
          {available ? (
            <TabsList aria-label={t('media.tabs.label')} className="h-10">
              <TabsTrigger value="tv" className="min-h-8 gap-1.5 px-3">
                <CalendarClock className="h-4 w-4 shrink-0" aria-hidden="true" />
                {t('media.tabs.tv')}
              </TabsTrigger>
              <TabsTrigger value="cinema" className="min-h-8 gap-1.5 px-3">
                <Ticket className="h-4 w-4 shrink-0" aria-hidden="true" />
                {t('media.tabs.cinema')}
              </TabsTrigger>
              <TabsTrigger value="stream" className="min-h-8 gap-1.5 px-3">
                <Video className="h-4 w-4 shrink-0" aria-hidden="true" />
                {t('media.tabs.stream')}
              </TabsTrigger>
            </TabsList>
          ) : null}
        </div>
        <p className="hidden text-sm leading-relaxed text-muted-foreground sm:block">
          {t('media.description')}
        </p>
      </div>
      {available === null ? (
        <Skeleton className="h-96 w-full rounded-surface" />
      ) : available ? (
        <MediaOpenerContext.Provider value={opener}>
          <TonightCard
            picks={picks}
            enabled={aiAvailable}
            onOpenBroadcast={(pick, zone) =>
              openPick({
                kind: 'broadcast',
                ref: { channel: pick.broadcast.channel_id, start: pick.broadcast.start_at },
                seen: { preview: pick.broadcast, channelName: pick.channel.name },
                zone,
              })
            }
            onOpenFilm={film => openPick({ kind: 'film', film })}
            onOpenWork={(ref, country) => openPick({ kind: 'work', ref, country })}
          />
          {opened.has('tv') ? (
            <TabsContent value="tv" forceMount className="mt-0 data-[state=inactive]:hidden">
              <TvPanel
                visible={links.tab === 'tv'}
                initialView={links.tv.view}
                initialDay={links.tv.day}
                onLinkChange={(view, day) =>
                  setLinks(current => ({ ...current, tv: { view, day } }))
                }
                ai={aiAvailable}
                assist={assist}
                request={request}
                onDialogClosed={dialogClosed}
              />
            </TabsContent>
          ) : null}
          {opened.has('cinema') ? (
            <TabsContent value="cinema" forceMount className="mt-0 data-[state=inactive]:hidden">
              <MediaWatchlistProvider scope="cinema" enabled>
                <CinemaPanel
                  visible={links.tab === 'cinema'}
                  initialView={links.cinema.view}
                  onLinkChange={view => setLinks(current => ({ ...current, cinema: { view } }))}
                  ai={aiAvailable}
                  assist={assist}
                  request={request}
                  onDialogClosed={dialogClosed}
                />
              </MediaWatchlistProvider>
            </TabsContent>
          ) : null}
          {opened.has('stream') ? (
            <TabsContent value="stream" forceMount className="mt-0 data-[state=inactive]:hidden">
              <MediaWatchlistProvider scope="stream" enabled>
                <StreamPanel
                  ai={aiAvailable}
                  assist={assist}
                  visible={links.tab === 'stream'}
                  initialView={links.stream.view}
                  initialCountry={links.stream.country}
                  request={request}
                  onDialogClosed={dialogClosed}
                  onLinkChange={(view, country) =>
                    setLinks(current => ({ ...current, stream: { view, country } }))
                  }
                />
              </MediaWatchlistProvider>
            </TabsContent>
          ) : null}
          <MediaUsageToday />
        </MediaOpenerContext.Provider>
      ) : (
        <>
          <EmptyState
            icon={Clapperboard}
            title={t('media.unavailable_title')}
            description={t('media.unavailable')}
          />
          <MediaRecords />
        </>
      )}
    </Tabs>
  );
}
