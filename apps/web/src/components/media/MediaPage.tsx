'use client';

/**
 * The « Média » destination: the TV guide and the cinema of the person's country.
 *
 * The address names the tab, the view and the day (`lib/media/url-state.ts`), so
 * a link opens the page where it points and a reload keeps it there. A link may
 * also name a broadcast (the home card, the airing alert): it opens in its dialog
 * once, and the address then names the view alone. A tab is read the first time
 * it is opened and then kept: going back to it finds the view and the filters as
 * they were left, without a read. With the section's AI, tonight's card sits
 * above both tabs, and a pick opens its dialog in its own tab.
 *
 * Phone first (owner, 2026-11-27): the title and the two tabs share ONE line, the
 * page's sentence waits for a wider screen, and the first screen is the programmes'.
 */

import { useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { EmptyState } from '@/components/ui/empty-state';
import { SectionHeader } from '@/components/ui/section-header';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { CalendarClock, Clapperboard, Ticket } from '@/lib/icons';
import { mediaSearch, readMediaLink, type MediaLink } from '@/lib/media/url-state';
import type { CinemaTabView, TvView } from '@/types/media';
import { TonightAsk, TonightCard, useTonightPicks } from './ai/TonightCard';
import { CinemaPanel } from './CinemaPanel';
import type { MediaOpenRequest } from './open-request';
import { TvPanel } from './TvPanel';

type MediaTab = MediaLink['tab'];

interface MediaLinks {
  tab: MediaTab;
  tv: { view: TvView | null; day: string | null };
  cinema: { view: CinemaTabView | null };
}

function linksFrom(link: MediaLink): MediaLinks {
  return link.tab === 'cinema'
    ? { tab: 'cinema', tv: { view: null, day: null }, cinema: { view: link.view } }
    : { tab: 'tv', tv: { view: link.view, day: link.day }, cinema: { view: null } };
}

function activeLink(links: MediaLinks): MediaLink {
  return links.tab === 'cinema'
    ? { tab: 'cinema', view: links.cinema.view }
    : { tab: 'tv', view: links.tv.view, day: links.tv.day };
}

/** A broadcast the address names opens in its dialog, as a pick of tonight's card does. */
function addressRequest(link: MediaLink): MediaOpenRequest | null {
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
  | Omit<Extract<MediaOpenRequest, { kind: 'film' }>, 'id'>;

export function MediaPage({ available, aiAvailable = false }: MediaPageProps) {
  const { t } = useTranslation();
  const searchParams = useSearchParams();
  const [arrival] = useState(() => readMediaLink(new URLSearchParams(searchParams.toString())));
  const [links, setLinks] = useState<MediaLinks>(() => linksFrom(arrival));
  // A tab is mounted the first time it is opened, then kept (hidden) with its state.
  const [opened, setOpened] = useState<ReadonlySet<MediaTab>>(() => new Set([links.tab]));
  const [request, setRequest] = useState<MediaOpenRequest | null>(() => addressRequest(arrival));
  // Tonight's picks are the page's: asked from either tab's AI corner, shown above both.
  const picks = useTonightPicks();
  const assist = aiAvailable ? <TonightAsk picks={picks} /> : null;

  // The address follows what is shown, after each change; at the first render, only to drop
  // a broadcast it named, now open (a reload must not open it again). A panel's change is
  // folded into what IS shown then: an answer landing on a tab the person left updates that
  // tab's link without bringing it back.
  const opening = useRef(true);
  useEffect(() => {
    if (opening.current) {
      opening.current = false;
      if (arrival.tab === 'tv' && arrival.broadcast) writeAddress(activeLink(links));
      return;
    }
    writeAddress(activeLink(links));
  }, [arrival, links]);
  const chooseTab = (value: string) => {
    const tab: MediaTab = value === 'cinema' ? 'cinema' : 'tv';
    setOpened(current => new Set([...current, tab]));
    setLinks(current => ({ ...current, tab }));
  };
  // A pick of tonight's card: its tab comes forward and opens it.
  const openPick = (ask: OpenAsk) => {
    chooseTab(ask.kind === 'film' ? 'cinema' : 'tv');
    setRequest(current => ({ ...ask, id: (current?.id ?? 0) + 1 }));
  };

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
                <CalendarClock className="hidden h-4 w-4 sm:block" aria-hidden="true" />
                {t('media.tabs.tv')}
              </TabsTrigger>
              <TabsTrigger value="cinema" className="min-h-8 gap-1.5 px-3">
                <Ticket className="hidden h-4 w-4 sm:block" aria-hidden="true" />
                {t('media.tabs.cinema')}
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
        <>
          {aiAvailable ? (
            <TonightCard
              picks={picks}
              onOpenBroadcast={(pick, zone) =>
                openPick({
                  kind: 'broadcast',
                  ref: { channel: pick.broadcast.channel_id, start: pick.broadcast.start_at },
                  seen: { preview: pick.broadcast, channelName: pick.channel.name },
                  zone,
                })
              }
              onOpenFilm={film => openPick({ kind: 'film', film })}
            />
          ) : null}
          {opened.has('tv') ? (
            <TabsContent value="tv" forceMount className="mt-0 data-[state=inactive]:hidden">
              <TvPanel
                initialView={links.tv.view}
                initialDay={links.tv.day}
                onLinkChange={(view, day) =>
                  setLinks(current => ({ ...current, tv: { view, day } }))
                }
                ai={aiAvailable}
                assist={assist}
                request={request}
              />
            </TabsContent>
          ) : null}
          {opened.has('cinema') ? (
            <TabsContent value="cinema" forceMount className="mt-0 data-[state=inactive]:hidden">
              <CinemaPanel
                initialView={links.cinema.view}
                onLinkChange={view => setLinks(current => ({ ...current, cinema: { view } }))}
                ai={aiAvailable}
                assist={assist}
                request={request}
              />
            </TabsContent>
          ) : null}
        </>
      ) : (
        <EmptyState
          icon={Clapperboard}
          title={t('media.unavailable_title')}
          description={t('media.unavailable')}
        />
      )}
    </Tabs>
  );
}
