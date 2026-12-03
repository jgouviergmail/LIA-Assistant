'use client';

import { FilterChip } from '@/components/ui/filter-chip';
import { FormSection } from '@/components/ui/form-section';
import { NativeSelect } from '@/components/ui/native-select';
import { RetryButton } from '@/components/ui/retry-button';
import { useStreamGenres, useStreamPlatforms } from '@/hooks/useMediaStream';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Clapperboard } from '@/lib/icons';
import { referenceLogos } from '@/lib/media/platforms';
import { oneOf } from '@/lib/media/url-state';
import type { MediaPreferences, MediaPreferencesChange } from '@/types/media';
import {
  STREAM_PLATFORMS,
  STREAM_VIEWS,
  WORK_KINDS,
  type StreamGenres,
  type WorkKind,
} from '@/types/media-stream';
import { PlatformLogo } from '../PlatformMark';

interface Props {
  lng: Language;
  shown: MediaPreferences;
  open: boolean;
  onChange: (change: MediaPreferencesChange) => void;
}

function GenreChoices({
  kind,
  genres,
  shown,
  onChange,
}: Pick<Props, 'shown' | 'onChange'> & { kind: WorkKind; genres: StreamGenres }) {
  const field = kind === 'movie' ? 'favorite_stream_movie_genres' : 'favorite_stream_tv_genres';
  const kept = shown[field];
  return (
    <div className="flex flex-wrap gap-1.5">
      {genres[kind].map(genre => {
        const active = kept.includes(genre.id);
        return (
          <FilterChip
            key={genre.id}
            size="compact"
            active={active}
            label={genre.name}
            disabled={!active && kept.length >= shown.favorite_stream_genres_max}
            onToggle={() =>
              onChange({
                [field]: active ? kept.filter(id => id !== genre.id) : [...kept, genre.id],
              })
            }
          />
        );
      })}
    </div>
  );
}

export function MediaStreamFields({ lng, shown, open, onChange }: Props) {
  const { t } = useTranslation(lng);
  const genres = useStreamGenres(open);
  // Each brand with its logo, as everywhere it is named; unread, its letter stands in.
  const logos = referenceLogos(useStreamPlatforms(shown.country, open).data);
  const kept = shown.favorite_stream_platforms;
  return (
    <FormSection icon={Clapperboard} title={t('media.stream.settings.title')} surface="nested">
      <div className="space-y-4">
        <NativeSelect
          label={t('media.stream.settings.view')}
          value={shown.stream_view}
          disabled={!open}
          onChange={event => {
            const view = oneOf(STREAM_VIEWS, event.target.value);
            if (view) onChange({ stream_view: view });
          }}
        >
          {STREAM_VIEWS.map(view => (
            <option key={view} value={view}>
              {t(`media.stream.views.${view}`)}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect
          label={t('media.stream.kind')}
          value={shown.stream_kind ?? 'all'}
          disabled={!open}
          onChange={event => onChange({ stream_kind: oneOf(WORK_KINDS, event.target.value) })}
        >
          <option value="all">{t('media.stream.kinds.all')}</option>
          {WORK_KINDS.map(kind => (
            <option key={kind} value={kind}>
              {t(`media.stream.kinds.${kind}`)}
            </option>
          ))}
        </NativeSelect>
        <div role="group" aria-label={t('media.stream.settings.platforms')} className="space-y-2">
          <p className="text-sm font-medium" aria-hidden="true">
            {t('media.stream.settings.platforms')}
          </p>
          <div className="flex flex-wrap gap-1.5">
            {STREAM_PLATFORMS.map(platform => (
              <FilterChip
                key={platform}
                size="compact"
                lead={
                  <PlatformLogo
                    name={t(`media.stream.brands.${platform}`)}
                    src={logos[platform] ?? null}
                  />
                }
                label={t(`media.stream.brands.${platform}`)}
                active={kept.includes(platform)}
                disabled={
                  !open ||
                  (!kept.includes(platform) && kept.length >= shown.favorite_stream_platforms_max)
                }
                onToggle={() =>
                  onChange({
                    favorite_stream_platforms: kept.includes(platform)
                      ? kept.filter(p => p !== platform)
                      : [...kept, platform],
                  })
                }
              />
            ))}
          </div>
          <p className="text-xs text-muted-foreground">{t('media.stream.settings.hint')}</p>
        </div>
        {genres.error && open ? (
          <div role="status" className="space-y-2 text-sm">
            <p>{t('media.settings.genres_unavailable')}</p>
            <RetryButton size="sm" busy={genres.refreshing} onRetry={() => void genres.refetch()}>
              {t('media.cinema.states.retry')}
            </RetryButton>
          </div>
        ) : null}
        {WORK_KINDS.map(kind => (
          <div
            key={kind}
            role="group"
            aria-label={t(`media.stream.kinds.${kind}`)}
            className="space-y-2"
          >
            <p className="text-sm font-medium" aria-hidden="true">
              {t(`media.stream.kinds.${kind}`)}
            </p>
            {open && genres.data ? (
              <GenreChoices kind={kind} genres={genres.data} shown={shown} onChange={onChange} />
            ) : (
              <p className="text-xs text-muted-foreground">
                {t('media.settings.genres_kept', {
                  count:
                    shown[
                      kind === 'movie'
                        ? 'favorite_stream_movie_genres'
                        : 'favorite_stream_tv_genres'
                    ].length,
                })}
              </p>
            )}
          </div>
        ))}
      </div>
    </FormSection>
  );
}
