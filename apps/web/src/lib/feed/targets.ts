/**
 * Where a card of the feed leads (ADR-422): the page or item it names, on the address that page
 * already reads — a card's link works like any link of its section.
 *
 * An item opens in its section's own way: an appointment, a mail, a task or a contact in the
 * Tools (`briefing-tools`), a broadcast, a film or a work through Media's own link reader, an SMS
 * on its row. A section the instance does not offer now opens nothing: the card stays, without
 * a dead link. Pure.
 */
import type { AppConfig } from '@/hooks/useAppConfig';
import type { Language } from '@/i18n/settings';
import { birthdayHref, eventHref, mailHref, taskHref } from '@/lib/briefing-tools';
import { mediaAvailable } from '@/lib/media/availability';
import { mediaSearch, readMediaLink } from '@/lib/media/url-state';
import { meetingsAvailable } from '@/lib/meetings/availability';
import { newsRecordsAvailable } from '@/lib/news/availability';
import { newsArticleHref } from '@/lib/news/navigation';
import { settingsSectionHref } from '@/lib/settings-sections';
import { smsAvailable } from '@/lib/sms/availability';
import { workbenchAvailable } from '@/lib/workbench/availability';
import { remindersHref } from '@/lib/workbench/section-paths';
import { workboardAvailable } from '@/lib/workboard/availability';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

import type { FeedTarget } from './schemas';

export interface TargetContext {
  lng: Language;
  /** The person's zone: the day an appointment opens on is theirs. */
  zone?: string;
  /** The app configuration, possibly not loaded: what the instance offers now. */
  config: AppConfig | null | undefined;
}

type Params = FeedTarget['params'];
type Resolver = (params: Params, ctx: TargetContext) => string | null;

function page(path: string, ctx: TargetContext): string {
  return buildLocalizedPath(path, ctx.lng);
}

function item(path: string, id: string | undefined, ctx: TargetContext): string | null {
  return id ? page(`${path}/${encodeURIComponent(id)}`, ctx) : null;
}

/** A Media link read by Media's own reader: only what the page can open leaves here. */
function media(params: Params, ctx: TargetContext): string | null {
  if (!mediaAvailable(ctx.config)) return null;
  const query = new URLSearchParams();
  if (params.tab === 'cinema') {
    query.set('tab', 'cinema');
    if (params.film) query.set('film', params.film);
  } else if (params.tab === 'stream') {
    query.set('tab', 'stream');
    if (params.kind) query.set('kind', params.kind);
    if (params.id) query.set('work', params.id);
  } else {
    if (params.channel) query.set('channel', params.channel);
    if (params.start) query.set('at', params.start);
  }
  return `${page('/dashboard/media', ctx)}${mediaSearch(readMediaLink(query))}`;
}

/**
 * A News article opens in News as News opens it (`newsArticleHref`): the article at its
 * revision, or the person's saved copy. Named by less — the article alone — the reader has
 * nothing to show (measured 2026-12-16: its « no longer available » page), so nothing opens.
 */
function news(params: Params, ctx: TargetContext): string | null {
  if (!newsRecordsAvailable(ctx.config)) return null;
  if (params.saved_id) return newsArticleHref(ctx.lng, { saved_id: params.saved_id });
  if (params.article_id && params.revision_id)
    return newsArticleHref(ctx.lng, {
      article_id: params.article_id,
      revision_id: params.revision_id,
    });
  return null;
}

function tools(ctx: TargetContext, href: () => string | null): string | null {
  return workbenchAvailable(ctx.config) ? href() : null;
}

const SHARES: Readonly<Record<string, (ctx: TargetContext) => string>> = {
  image: ctx => settingsSectionHref(ctx.lng, 'generated-assets'),
  capability: ctx => settingsSectionHref(ctx.lng, 'skills'),
  access: ctx => page('/dashboard/relations', ctx),
};

/** A kind of share this page opens; only the table's own entries, never what an object inherits. */
function share(kind: string | undefined): ((ctx: TargetContext) => string) | undefined {
  return kind !== undefined && Object.hasOwn(SHARES, kind) ? SHARES[kind] : undefined;
}

const RESOLVERS: Readonly<Record<FeedTarget['type'], Resolver>> = {
  calendar_event: (params, ctx) =>
    tools(ctx, () =>
      eventHref(
        {
          id: params.id ?? null,
          calendar_id: params.calendar_id ?? null,
          start_at: params.start_at ?? null,
        },
        ctx.lng,
        ctx.zone
      )
    ),
  mail: (params, ctx) => tools(ctx, () => mailHref({ id: params.id ?? null }, ctx.lng)),
  task: (params, ctx) =>
    tools(ctx, () => taskHref({ id: params.id ?? null, list_id: params.list_id ?? null }, ctx.lng)),
  contact: (params, ctx) =>
    tools(ctx, () => birthdayHref({ contact_id: params.id ?? null }, ctx.lng)),
  sms: (params, ctx) =>
    smsAvailable(ctx.config) && params.id
      ? `${page('/dashboard/sms', ctx)}?message=${encodeURIComponent(params.id)}`
      : null,
  reminders: (_params, ctx) => remindersHref(ctx.lng, ctx.config),
  weather: (_params, ctx) => page('/dashboard/weather', ctx),
  media,
  news_article: news,
  meeting: (params, ctx) =>
    meetingsAvailable(ctx.config) ? item('/dashboard/meetings', params.id, ctx) : null,
  workboard_ticket: (params, ctx) =>
    workboardAvailable(ctx.config) ? item('/dashboard/workboard', params.id, ctx) : null,
  health: (_params, ctx) => page('/dashboard/health', ctx),
  routines: (_params, ctx) => settingsSectionHref(ctx.lng, 'scheduled-actions'),
  peer_messages: (_params, ctx) => page('/dashboard/notifications', ctx),
  peer_share: (params, ctx) => share(params.kind)?.(ctx) ?? null,
};

/**
 * @param target - What a card opens, or null for a card that opens nothing.
 * @param ctx - The language, the zone and what the instance offers now.
 * @returns The address the card leads to, or null.
 */
export function feedTargetHref(target: FeedTarget | null, ctx: TargetContext): string | null {
  return target ? RESOLVERS[target.type](target.params, ctx) : null;
}
