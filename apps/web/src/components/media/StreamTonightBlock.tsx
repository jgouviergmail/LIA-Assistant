'use client';

/** Shared dated suggestions: navigation is typed; nothing here prepares or buys a read. */
import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { DashboardLink } from '@/components/dashboard/DashboardNavigation';
import { languageOf } from '@/i18n/settings';
import { Film } from '@/lib/icons';
import { offerLogo } from '@/lib/media/platforms';
import { FreshnessClock } from '@/lib/media/stream-clock';
import { mediaSearch } from '@/lib/media/url-state';
import {
  workKey,
  type StreamTonight,
  type StreamTonightPick,
  type WorkRef,
} from '@/types/media-stream';
import { MediaImage } from './MediaImage';
import { PlatformMark } from './PlatformMark';
import { StreamOfferStamp } from './StreamOffers';

interface Props {
  data?: StreamTonight;
  country: string;
  onOpenWork?: (ref: WorkRef, country: string) => void;
  headingLevel?: 3 | 4;
}
const KEY = 'media.stream.tonight';
const ROW =
  'flex w-full min-w-0 items-start gap-3 rounded-lg py-2 text-left hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

function WorkWords({ pick }: { pick: StreamTonightPick }) {
  const { t } = useTranslation();
  const { work } = pick;
  return (
    <>
      <MediaImage
        src={work.poster_url}
        icon={Film}
        variant="row"
        className="aspect-[2/3] w-12 shrink-0 rounded"
      />
      <span className="min-w-0 flex-1 space-y-1 break-words hyphens-auto">
        <span className="block text-xs text-muted-foreground">
          {t(`media.stream.kinds.${work.ref.kind}`)} · {t(`${KEY}.${pick.source}`)}
        </span>
        <span className="block text-sm font-medium">{work.title}</span>
        <span className="flex flex-wrap gap-x-2.5 gap-y-1 text-xs text-muted-foreground">
          {work.platforms.map(offer => (
            <PlatformMark
              key={offer.platform}
              platform={offer.platform}
              logoUrl={offerLogo(offer, work.provider_logos)}
            />
          ))}
        </span>
        {pick.reason ? <span className="block text-sm">{pick.reason}</span> : null}
        {work.availability ? <StreamOfferStamp availability={work.availability} /> : null}
      </span>
    </>
  );
}

function DatedSelection({
  data,
  country,
  onOpenWork,
  headingLevel = 3,
}: Props & { data: StreamTonight }) {
  const { t, i18n } = useTranslation();
  const heading = useId();
  const Heading = headingLevel === 4 ? 'h4' : 'h3';
  const region = useRef<HTMLElement>(null);
  const open = useRef<HTMLAnchorElement>(null);
  // A cached payload's old timestamp is never treated as the server's present.
  // Wall time admits it once; monotonic elapsed time can only shorten that deadline.
  const [clock] = useState(
    () => new FreshnessClock(new Date().toISOString(), data.fresh_until, performance.now())
  );
  const [fresh, setFresh] = useState(() => clock.fresh(performance.now()));
  useEffect(() => {
    const check = () => {
      if (
        clock.fresh(performance.now()) &&
        data.fresh_until &&
        Date.now() < Date.parse(data.fresh_until)
      )
        return;
      if (region.current?.contains(document.activeElement)) open.current?.focus();
      setFresh(false);
    };
    const timer = setTimeout(check, clock.remaining(performance.now()));
    window.addEventListener('focus', check);
    document.addEventListener('visibilitychange', check);
    return () => {
      clearTimeout(timer);
      window.removeEventListener('focus', check);
      document.removeEventListener('visibilitychange', check);
    };
  }, [clock, data.fresh_until]);
  const state = !fresh && (data.state === 'used' || data.state === 'empty') ? 'stale' : data.state;
  const lng = languageOf(i18n.language);
  const href = `/${lng}/dashboard/media${mediaSearch({ tab: 'stream', view: null, country })}`;
  return (
    <section ref={region} aria-labelledby={heading} className="space-y-2 border-t pt-3">
      <Heading id={heading} className="text-xs font-medium">
        {t(`${KEY}.title`)}
      </Heading>
      {state === 'used' ? (
        <>
          <p className="text-xs text-muted-foreground">{t(`${KEY}.observed`)}</p>
          <ul>
            {data.picks.map(pick => (
              <li key={workKey(pick.work.ref)}>
                {onOpenWork ? (
                  <button
                    type="button"
                    className={ROW}
                    onClick={() => onOpenWork(pick.work.ref, country)}
                  >
                    <WorkWords pick={pick} />
                  </button>
                ) : (
                  <DashboardLink
                    className={ROW}
                    href={`/${lng}/dashboard/media${mediaSearch({ tab: 'stream', view: null, country, work: pick.work.ref })}`}
                  >
                    <WorkWords pick={pick} />
                  </DashboardLink>
                )}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">{t(`${KEY}.${state}`)}</p>
      )}
      {!data.complete && (state === 'used' || state === 'empty') ? (
        <p className="text-xs text-muted-foreground">{t(`${KEY}.partial`)}</p>
      ) : null}
      <DashboardLink
        ref={open}
        href={href}
        className="inline-flex min-h-9 items-center rounded-lg px-2 text-xs font-medium text-primary hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {t(`${KEY}.open`)}
      </DashboardLink>
    </section>
  );
}

export function StreamTonightBlock(props: Props) {
  if (!props.data) return null;
  return (
    <DatedSelection
      key={`${props.country}:${props.data.fresh_until}`}
      {...props}
      data={props.data}
    />
  );
}
