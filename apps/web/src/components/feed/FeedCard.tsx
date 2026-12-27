'use client';

/**
 * One card of the feed (ADR-422): its kind in its domain's colour, when the feed added it, its
 * title, what its facts say, its words and what is reserved about them, its picture, the sources
 * it cites.
 *
 * The whole card opens its item through ONE link, its title's (stretched over the card): never a
 * handler on the card itself (ADR-208). What LIA said on its own opens nothing, so its card
 * carries the whole message, as a film's card its whole synopsis (`FEED_KINDS_READ_WHOLE`); the
 * sources a message cites are links named by their site, as the chat shows them. Removing it goes
 * through the row's actions — an icon from `sm`, its « ⋮ » below — and, under a finger, a slide
 * either way (`SwipeRow`, the neutral look: nothing is deleted, the card leaves the feed).
 *
 * Every card opens on the same line, its kind's icon and name at its top left (owner, 2026-12-14:
 * one regular presentation), what its item's state says as badges, the hour it was added and its
 * actions at the right. It wears the ground the person chose for its kind (`cardGround`). Then,
 * phone first, the picture across the card and the words under it; from `sm` the picture stands
 * beside the words (owner rule: content first, no horizontal scroll). The words a search found
 * are marked in its title, facts and excerpt (`MarkedText`, the application's one matcher).
 */
import Link from 'next/link';
import { Fragment, type MouseEvent } from 'react';
import { useTranslation } from 'react-i18next';

import { Badge } from '@/components/ui/badge';
import { MarkedText } from '@/components/ui/marked-text';
import { RowActions } from '@/components/ui/row-actions';
import { SwipeRow } from '@/components/ui/swipe-row';
import { meterFigures, UsageLine } from '@/components/ui/usage-line';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { languageOf } from '@/i18n/settings';
import { DOMAIN_ICON_TONE } from '@/lib/domain-tone';
import { cardBadges, cardFacts, cardReserve, cardTitle } from '@/lib/feed/facts';
import { cardGround, groundClasses } from '@/lib/feed/grounds';
import { FEED_KIND_LOOK, FEED_KINDS_READ_WHOLE } from '@/lib/feed/kinds';
import type { FeedCard as Card, FeedGrounds, FeedLink } from '@/lib/feed/schemas';
import { feedCardKey } from '@/lib/feed/view';
import { hourOf, type WhenContext } from '@/lib/feed/when';
import { EyeOff } from '@/lib/icons';
import { cn } from '@/lib/utils';

import { FeedIllustration } from './FeedIllustration';

export interface FeedCardProps {
  card: Card;
  /** Where the card leads, or null when it opens nothing. */
  href: string | null;
  /** Each kind's ground, as the person chose. */
  grounds: FeedGrounds;
  ctx: WhenContext;
  /** The words the person searched, marked where the card says them; empty for no search. */
  query?: string;
  /** The card's link was followed: the page leaves the point it comes back to. */
  onOpen?: (event: MouseEvent<HTMLAnchorElement>) => void;
  onDismiss: (card: Card) => void;
}

/** A web address a page may follow: an http(s) one, never a script. */
function webAddress(url: string): boolean {
  try {
    const { protocol } = new URL(url);
    return protocol === 'https:' || protocol === 'http:';
  } catch {
    return false;
  }
}

/** The sources a card cites, as the chat shows them: each named by its site, opened apart. */
function FeedSources({ links }: { links: readonly FeedLink[] }) {
  const { t } = useTranslation();
  const shown = links.filter(link => webAddress(link.url));
  if (shown.length === 0) return null;
  return (
    <p className="relative z-10 break-words text-sm text-muted-foreground [overflow-wrap:anywhere]">
      {t('feed.sources')}
      {t('common.label_separator')}
      {shown.map((link, index) => (
        <Fragment key={link.url}>
          {index > 0 ? ' · ' : null}
          <a
            href={link.url}
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {link.label}
          </a>
        </Fragment>
      ))}
    </p>
  );
}

export function FeedCard({
  card,
  href,
  grounds,
  ctx,
  query = '',
  onOpen,
  onDismiss,
}: FeedCardProps) {
  const { t, i18n } = useTranslation();
  const look = FEED_KIND_LOOK[card.kind];
  const Icon = look.icon;
  const title = cardTitle(card, ctx);
  const facts = cardFacts(card, ctx);
  const badges = cardBadges(card, ctx);
  const reserve = cardReserve(card, ctx);
  const kind = t(`feed.kinds.${card.kind}`);
  const ground = cardGround(card, grounds);
  const readWhole = FEED_KINDS_READ_WHOLE.has(card.kind);
  return (
    <SwipeRow
      onSwipe={() => onDismiss(card)}
      surfaceClassName="rounded-surface bg-card"
      look="neutral"
      markIcon={EyeOff}
      data-feed-kind={card.kind}
      // Keyed for the keyboard: a removed card hands the focus its control held to the card now
      // at its place (`useFocusKeeper`, in the page that removes it).
      {...focusKeyProps('feed-card', feedCardKey(card))}
    >
      <article
        aria-label={title}
        data-ground={ground}
        className={cn(
          'relative space-y-3 rounded-surface border p-3 transition-colors sm:p-4',
          groundClasses(ground)
        )}
      >
        {/* The kind's icon at 20 px, seen at a glance; its name keeps the line's size, both on
            one centre line (owner, 2026-12-14). */}
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Icon aria-hidden="true" className={cn('size-5 shrink-0', DOMAIN_ICON_TONE[look.tone])} />
          <span className="truncate font-medium">{kind}</span>
          {badges.map(badge => (
            <Badge key={badge} variant="success" className="shrink-0">
              {badge}
            </Badge>
          ))}
          <time dateTime={card.added_at} className="ml-auto shrink-0 tabular-nums">
            <span className="sr-only">{t('feed.added_at')} </span>
            {hourOf(card.added_at, ctx)}
          </time>
          {/* The row's actions, once, in the card's top line: an icon from `sm`, its « ⋮ »
              below, where a finger also slides the card away (ADR-208). */}
          <span className="relative z-10 -my-2 -mr-2 shrink-0">
            <RowActions
              menuLabel={t('feed.actions_for', { title })}
              actions={[
                {
                  key: 'dismiss',
                  label: t('feed.dismiss'),
                  icon: EyeOff,
                  onSelect: () => onDismiss(card),
                },
              ]}
            />
          </span>
        </div>
        <div
          className={cn(
            'grid min-w-0 gap-x-4 gap-y-3',
            card.illustration && 'sm:grid-cols-[9rem_minmax(0,1fr)]'
          )}
        >
          {card.illustration ? (
            <FeedIllustration
              picture={card.illustration}
              className="aspect-[16/9] w-full rounded-lg sm:aspect-auto sm:min-h-[6rem] sm:self-stretch"
            />
          ) : null}
          <div className="min-w-0 space-y-1">
            <h3 className="line-clamp-2 break-words text-[0.9375rem] font-semibold leading-snug [overflow-wrap:anywhere] sm:text-base">
              {href ? (
                <Link
                  href={href}
                  onClick={onOpen}
                  className="after:absolute after:inset-0 after:rounded-surface hover:text-primary focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-ring"
                >
                  <MarkedText text={title} query={query} />
                </Link>
              ) : (
                <MarkedText text={title} query={query} />
              )}
            </h3>
            {facts.length > 0 ? (
              <p className="break-words text-sm text-muted-foreground [overflow-wrap:anywhere]">
                <MarkedText text={facts.join(' · ')} query={query} />
              </p>
            ) : null}
            {card.excerpt ? (
              <p
                className={cn(
                  'break-words text-sm leading-relaxed text-muted-foreground [overflow-wrap:anywhere]',
                  readWhole ? 'whitespace-pre-line' : 'line-clamp-3 sm:line-clamp-2'
                )}
              >
                <MarkedText text={card.excerpt} query={query} />
              </p>
            ) : null}
            {/* Under the words it speaks of, never at the card's head with the item's state. */}
            {reserve ? (
              <div className="flex pt-0.5">
                <Badge variant="warning" size="sm">
                  {reserve}
                </Badge>
              </div>
            ) : null}
            <FeedSources links={card.links} />
            {/* What the read this card shows cost the platform, in the chat meter's own line
                (owner rule, ADR-272): where a read is billed, its price is shown with it. */}
            {card.cost ? (
              <UsageLine
                figures={meterFigures(card.cost)}
                cost={card.cost.cost_eur}
                decimals={6}
                locale={languageOf(i18n.language)}
                className="flex flex-wrap items-center gap-x-1.5 gap-y-1 pt-1 text-xs tabular-nums text-muted-foreground"
              />
            ) : null}
          </div>
        </div>
      </article>
    </SwipeRow>
  );
}
