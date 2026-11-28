'use client';

/**
 * The person's favourite channels: each one, removable, and one added from the
 * country's list — up to the number the API holds, said.
 *
 * The names come from the channels of the country shown (`GET /media/tv/channels`, read
 * again when the country changes); a favourite of another country keeps its source id. The
 * list of channels says why it is not there (being prepared, no source, a failed read with
 * its retry). That read is the section's own, which the operator's switch closes: switched
 * off, nothing is asked (a refusal with a Retry that could never work), no channel can be
 * added, and a favourite keeps its source id.
 */

import { useRef } from 'react';
import { FormSection } from '@/components/ui/form-section';
import { NativeSelect } from '@/components/ui/native-select';
import { ReadFailure } from '@/components/ui/read-failure';
import { RowActions } from '@/components/ui/row-actions';
import { Skeleton } from '@/components/ui/skeleton';
import { focusInto, focusIsLost } from '@/hooks/useFocusKeeper';
import { useTvChannels } from '@/hooks/useMedia';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { CalendarClock, Star, X } from '@/lib/icons';
import type { MediaPreferences, TvChannel, TvChannels } from '@/types/media';
import { MediaImage } from '../MediaImage';
import { useFavoriteChannels, type FavoriteChannels } from '../use-favorite-channels';
import type { MediaPreferencesWriter } from '../use-media-preferences-writer';

interface MediaFavoriteFieldsProps {
  lng: Language;
  shown: MediaPreferences;
  open: boolean;
  writer: MediaPreferencesWriter;
}

function FavoriteRow({
  lng,
  channel,
  sourceId,
  open,
  onRemove,
}: {
  lng: Language;
  channel: TvChannel | undefined;
  sourceId: string;
  open: boolean;
  onRemove: () => void;
}) {
  const { t } = useTranslation(lng);
  const name = channel?.name ?? sourceId;
  return (
    <li className="flex items-center gap-3 px-3 py-2">
      <MediaImage
        src={channel?.logo_url ?? null}
        icon={CalendarClock}
        fit="contain"
        className="h-8 w-8 shrink-0 rounded-lg border bg-background"
      />
      <span className="min-w-0 flex-1 truncate text-sm">{name}</span>
      <RowActions
        menuLabel={t('common.actions_for', { name })}
        actions={[
          {
            key: 'remove',
            label: t('media.tv.channel.favorite_remove', { name }),
            icon: X,
            tone: 'destructive',
            disabled: !open,
            onSelect: onRemove,
          },
        ]}
      />
    </li>
  );
}

/**
 * The keyboard the list's Retry held, once the list is read again: what replaced the failure
 * takes it, else the section's first control. Never a field, and only while the focus is lost.
 */
function handOnTo(place: HTMLElement | null): void {
  if (!place || !focusIsLost()) return;
  if (focusInto(place, { fields: false })) return;
  const section = place.closest<HTMLElement>('fieldset');
  if (section) focusInto(section, { fields: false });
}

/** Why the list of channels to add from is not there, or the list itself. */
function ChannelPicker({
  lng,
  read,
  favorites,
  max,
  open,
  onRecovered,
}: {
  lng: Language;
  read: ReturnType<typeof useTvChannels>;
  favorites: FavoriteChannels;
  max: number;
  open: boolean;
  /** The list was read again after a failure: its Retry has left. */
  onRecovered: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <>
      {/* Mounted whatever the read says: it shows nothing until the read fails, and stays
          mounted to hand the keyboard on once its Retry worked. */}
      <ReadFailure
        reads={[read]}
        message={t('media.settings.channels_failed')}
        retryLabel={t('media.tv.states.retry')}
        onRecovered={onRecovered}
      />
      {read.error ? null : (
        <ChannelChoice lng={lng} answer={read.data} favorites={favorites} max={max} open={open} />
      )}
    </>
  );
}

/** The list of channels to add from, or why it is not there yet. */
function ChannelChoice({
  lng,
  answer,
  favorites,
  max,
  open,
}: {
  lng: Language;
  answer: TvChannels | undefined;
  favorites: FavoriteChannels;
  max: number;
  open: boolean;
}) {
  const { t } = useTranslation(lng);
  if (!answer) return <Skeleton className="h-10 w-full" />;
  if (answer.state !== 'ready') {
    return (
      <p className="text-sm text-muted-foreground">
        {t(
          answer.state === 'preparing'
            ? 'media.settings.channels_preparing'
            : 'media.settings.channels_unavailable'
        )}
      </p>
    );
  }
  const full = favorites.list.length >= max;
  const addable = answer.channels.filter(channel => !favorites.set.has(channel.source_id));
  return (
    <div className="space-y-2">
      <NativeSelect
        label={t('media.settings.favorites_add')}
        value=""
        disabled={!open || full || addable.length === 0}
        onChange={event => {
          if (event.target.value) favorites.toggle(event.target.value);
        }}
      >
        <option value="">{t('media.settings.favorites_add_placeholder')}</option>
        {addable.map(channel => (
          <option key={channel.source_id} value={channel.source_id}>
            {channel.name}
          </option>
        ))}
      </NativeSelect>
      {full ? (
        <p className="text-xs text-muted-foreground">
          {t('media.tv.channel.favorite_limit', { max })}
        </p>
      ) : null}
    </div>
  );
}

export function MediaFavoriteFields({ lng, shown, open, writer }: MediaFavoriteFieldsProps) {
  const { t } = useTranslation(lng);
  // The section's reads close with the operator's switch: asking would only be refused.
  const channels = useTvChannels(shown.country, open);
  const favorites = useFavoriteChannels(writer);
  const picker = useRef<HTMLDivElement>(null);
  const byId = new Map(
    (channels.data?.channels ?? []).map(channel => [channel.source_id, channel] as const)
  );
  return (
    <FormSection icon={Star} title={t('media.settings.favorites_title')} surface="nested">
      <div className="space-y-3">
        <p className="text-xs text-muted-foreground">
          {t('media.settings.favorites_count', {
            number: favorites.list.length,
            max: shown.favorite_channels_max,
          })}
        </p>
        {favorites.list.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t('media.settings.favorites_empty')}</p>
        ) : (
          <ul className="divide-y rounded-lg border">
            {favorites.list.map(sourceId => (
              <FavoriteRow
                key={sourceId}
                lng={lng}
                channel={byId.get(sourceId)}
                sourceId={sourceId}
                open={open}
                onRemove={() => favorites.toggle(sourceId)}
              />
            ))}
          </ul>
        )}
        {open ? (
          <div ref={picker}>
            <ChannelPicker
              lng={lng}
              read={channels}
              favorites={favorites}
              max={shown.favorite_channels_max}
              open={open}
              onRecovered={() => handOnTo(picker.current)}
            />
          </div>
        ) : null}
      </div>
    </FormSection>
  );
}
