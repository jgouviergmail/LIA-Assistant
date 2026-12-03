'use client';

import { useTranslation } from 'react-i18next';
import { useAuth } from '@/hooks/useAuth';
import { languageOf } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { countryName } from '@/lib/media/format';
import type { Availability, Monetization, StreamDetail, StreamWork } from '@/types/media-stream';
import { ExternalLinkText } from './ExternalLinkText';
import { PlatformLogo } from './PlatformMark';

const GROUPS: { key: string; modes: readonly Monetization[] }[] = [
  { key: 'flatrate', modes: ['flatrate'] },
  { key: 'free_ads', modes: ['free', 'ads'] },
  { key: 'rent', modes: ['rent'] },
  { key: 'buy', modes: ['buy'] },
];

function OfferGroups({ work }: { work: StreamWork }) {
  const { t } = useTranslation();
  return GROUPS.map(group => {
    const offers =
      work.availability?.offers.filter(offer => group.modes.includes(offer.monetization)) ?? [];
    if (!offers.length) return null;
    const label = t(`media.stream.modes.${group.key}`);
    return (
      <section key={group.key} aria-label={label} className="space-y-2">
        <h4 className="text-sm font-medium">{label}</h4>
        <ul className="flex flex-wrap gap-2 text-sm">
          {offers.map(offer => {
            const tracked = work.platforms.some(
              platform =>
                platform.provider_ids.includes(offer.provider_id) &&
                platform.monetizations.includes(offer.monetization)
            );
            const name = offer.provider_name ?? t('media.stream.offers.unnamed');
            return (
              <li
                key={`${offer.provider_id}:${offer.monetization}`}
                className="flex min-w-0 items-center gap-2 rounded-lg border bg-background px-3 py-2"
              >
                <PlatformLogo
                  name={name}
                  size="lg"
                  src={
                    work.provider_logos.find(logo => logo.provider_id === offer.provider_id)
                      ?.logo_url ?? null
                  }
                />
                <span className="min-w-0">
                  <span className="block break-words font-medium">{name}</span>
                  {tracked ? (
                    <span className="block text-xs text-muted-foreground">
                      {t('media.stream.offers.tracked')}
                    </span>
                  ) : null}
                </span>
              </li>
            );
          })}
        </ul>
      </section>
    );
  });
}

export function StreamOfferStamp({ availability }: { availability: Availability }) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const language = languageOf(i18n.language);
  return (
    <span className="block text-xs text-muted-foreground">
      {t('media.stream.offers.observed', {
        country: countryName(availability.country, language),
        date: formatDate(availability.observed_at, language, {
          dateStyle: 'medium',
          timeStyle: 'short',
          ...(user?.timezone ? { timeZone: user.timezone } : {}),
        }),
      })}
    </span>
  );
}

export function StreamOffers({ detail, fresh }: { detail: StreamDetail; fresh: boolean }) {
  const { t } = useTranslation();
  const availability = detail.work.availability;
  const unknown = detail.availability_unavailable || !availability;
  const state = unknown ? 'unknown' : fresh ? 'checked' : 'dated';
  return (
    <section
      className="space-y-3 rounded-surface border bg-card p-3"
      aria-label={t('media.stream.offers.title')}
    >
      <h3 className="text-sm font-semibold">{t('media.stream.offers.title')}</h3>
      <p className="text-xs text-muted-foreground">{t(`media.stream.offers.${state}`)}</p>
      {availability ? <StreamOfferStamp availability={availability} /> : null}
      {!unknown && availability.offers.length === 0 ? (
        <p className="text-sm">{t('media.stream.offers.empty')}</p>
      ) : null}
      <OfferGroups work={detail.work} />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        {availability?.url ? (
          <ExternalLinkText href={availability.url}>
            {t('media.stream.offers.open')}
          </ExternalLinkText>
        ) : null}
        {/* The offers' source is said where they are shown, as its provider asks. */}
        <ExternalLinkText href="https://www.justwatch.com/" className="text-muted-foreground">
          {t('media.stream.attribution')}
        </ExternalLinkText>
      </div>
    </section>
  );
}
