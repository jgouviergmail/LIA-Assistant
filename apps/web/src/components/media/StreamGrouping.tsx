'use client';

/**
 * How a Stream list is laid out: everything mixed, or under each platform offering it
 * (owner, 2026-12-01).
 *
 * The choice is the DEVICE's (`useDeviceChoice`), shared by the catalogue and the person's
 * list. By platform, the brands follow the ascending alphanumeric order of their names; a
 * work several brands offer stands under each; what no followed brand offers, then what
 * could not be verified, close the list under their own headings — never mixed with a brand,
 * never dropped.
 */

import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { HeadingRule } from '@/components/ui/heading-rule';
import { useDeviceChoice } from '@/hooks/useDeviceChoice';
import { languageOf } from '@/i18n/settings';
import { CircleHelp, CircleOff } from '@/lib/icons';
import { formatNumber } from '@/lib/format';
import {
  groupByPlatform,
  type PlatformGroupKey,
  type PlatformStanding,
} from '@/lib/media/platforms';
import { STREAM_GROUPINGS, type StreamGrouping, type StreamPlatform } from '@/types/media-stream';
import { PlatformLogo, usePlatformLogo } from './PlatformMark';
import { Segmented } from '@/components/ui/segmented';

export const STREAM_GROUPING_KEY = 'lia_media_stream_grouping';

/** The layout chosen on this device; mixed until the person chooses otherwise. */
export function useStreamGrouping(): [StreamGrouping, (value: StreamGrouping) => void] {
  return useDeviceChoice(STREAM_GROUPING_KEY, STREAM_GROUPINGS, 'all');
}

export function StreamGroupingToggle({
  value,
  onChange,
  className,
}: {
  value: StreamGrouping;
  onChange: (value: StreamGrouping) => void;
  className?: string;
}) {
  const { t } = useTranslation();
  return (
    <Segmented
      size="compact"
      label={t('media.stream.grouping.label')}
      segments={STREAM_GROUPINGS.map(grouping => ({
        value: grouping,
        label: t(`media.stream.grouping.${grouping}`),
      }))}
      value={value}
      onChange={onChange}
      className={className}
    />
  );
}

function BrandHeading({ platform, count }: { platform: StreamPlatform; count: string }) {
  const { t } = useTranslation();
  const name = t(`media.stream.brands.${platform}`);
  return (
    <>
      <PlatformLogo name={name} src={usePlatformLogo(platform)} size="md" />
      <span className="min-w-0 break-words">{name}</span>
      <span className="text-xs font-normal tabular-nums text-muted-foreground">{count}</span>
    </>
  );
}

function GroupHeading({ group, count }: { group: PlatformGroupKey; count: string }) {
  const { t } = useTranslation();
  if (group !== 'none' && group !== 'unverified') {
    return <BrandHeading platform={group} count={count} />;
  }
  const Icon = group === 'none' ? CircleOff : CircleHelp;
  return (
    <>
      <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
      <span className="min-w-0 break-words">{t(`media.stream.grouping.${group}`)}</span>
      <span className="text-xs font-normal tabular-nums text-muted-foreground">{count}</span>
    </>
  );
}

/**
 * A list under its platforms. `renderItem` receives the group's key: a work drawn under two
 * brands is two controls, and each needs its own keyboard identity.
 */
export function PlatformGroups<T>({
  items,
  standingOf,
  gridClassName,
  renderItem,
}: {
  items: readonly T[];
  standingOf: (item: T) => PlatformStanding;
  gridClassName: string;
  renderItem: (item: T, group: PlatformGroupKey, index: number) => ReactNode;
}) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const groups = groupByPlatform(
    items,
    standingOf,
    platform => t(`media.stream.brands.${platform}`),
    lang
  );
  return (
    <div className="space-y-6">
      {groups.map(group => (
        <section
          key={group.key}
          aria-labelledby={`stream-group-${group.key}`}
          className="space-y-3"
        >
          <h3
            id={`stream-group-${group.key}`}
            className="flex items-center gap-2 text-sm font-semibold"
          >
            <GroupHeading group={group.key} count={formatNumber(group.items.length, lang)} />
            <HeadingRule />
          </h3>
          <div className={gridClassName}>
            {group.items.map((item, index) => renderItem(item, group.key, index))}
          </div>
        </section>
      ))}
    </div>
  );
}
