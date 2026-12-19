'use client';

import { useRef, useState, type ReactNode } from 'react';
import Link from 'next/link';
import {
  Boxes,
  Brain,
  Eye,
  FileText,
  MessagesSquare,
  ShieldCheck,
  Tags,
  Workflow,
  type LucideIcon,
} from '@/lib/icons';
import { JevFigure, JevFigures } from '@/components/settings/JevFigures';
import { JevUsageRow } from '@/components/settings/JevUsageRow';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Button } from '@/components/ui/button';
import { HeadingRule } from '@/components/ui/heading-rule';
import { InfoBox } from '@/components/ui/info-box';
import { Label } from '@/components/ui/label';
import { ListSkeleton, Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import { JEV_STATISTICS_WINDOW_DAYS, useJevStatistics } from '@/hooks/useJevStatistics';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatEuro, formatNumber } from '@/lib/format';
import { groupByFamily, type JevFamilyKey } from '@/lib/jev-families';
import { settingsSectionHref } from '@/lib/settings-sections';
import type {
  JevSettings,
  JevStatisticsResponse,
  JevThresholdUpdate,
  JevToggleUpdate,
  JevUsage,
  JevUsageStatus,
} from '@/types/jev';
import type { BaseSettingsProps } from '@/types/settings';

const ENDPOINT = '/admin/llm-config/jev';
const THRESHOLDS_ENDPOINT = `${ENDPOINT}/thresholds`;
const PREFIX = 'settings.admin.jev';
const FAMILY_ICON: Record<JevFamilyKey, LucideIcon> = {
  turn: MessagesSquare,
  confirmation: ShieldCheck,
  labelling: Tags,
  memory: Brain,
  content: FileText,
  observation: Eye,
  other: Boxes,
};

/** The switch every usage answers to: off, each one keeps its own preference. */
function GlobalSwitch({
  lng,
  checked,
  busy,
  onChange,
}: {
  lng: Language;
  checked: boolean;
  busy: boolean;
  onChange: (enabled: boolean) => void;
}) {
  const { t } = useTranslation(lng, 'translation');
  return (
    <div className="flex items-center justify-between gap-4 rounded-lg border border-border bg-background p-4">
      <div className="min-w-0 space-y-1">
        <Label htmlFor="jev-global" className="cursor-pointer text-sm font-medium">
          {t(`${PREFIX}.globalLabel`)}
        </Label>
        <p id="jev-global-help" className="text-sm text-muted-foreground">
          {t(`${PREFIX}.globalHelp`)}
        </p>
      </div>
      <Switch
        id="jev-global"
        checked={checked}
        busy={busy}
        aria-describedby="jev-global-help"
        onCheckedChange={onChange}
        className="shrink-0"
      />
    </div>
  );
}

/**
 * One family of usages: a rubrique of the section, titled like its neighbour's (the LLM
 * configuration's categories) — theme icon, how many of its usages run, the rule that
 * carries it to the edge — then its usages as rows split by a hairline, never a panel
 * inside the section's card: on a phone a nested panel takes the width a chart needs.
 */
function JevFamily({
  lng,
  family,
  usages,
  children,
}: {
  lng: Language;
  family: JevFamilyKey;
  usages: JevUsageStatus[];
  children: ReactNode;
}) {
  const { t } = useTranslation(lng, 'translation');
  const Icon = FAMILY_ICON[family];
  const titleId = `jev-family-${family}`;
  return (
    <section aria-labelledby={titleId} className="pt-2">
      <h3 id={titleId} className="mb-1 flex items-center gap-2 text-sm font-semibold">
        <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        <span className="min-w-0 break-words">{t(`${PREFIX}.families.${family}`)}</span>
        <span className="shrink-0 text-xs font-normal tabular-nums text-muted-foreground">
          {t(`${PREFIX}.overview.activeValue`, {
            active: usages.filter(item => item.effective).length,
            total: usages.length,
          })}
        </span>
        <HeadingRule />
      </h3>
      <ul role="list" className="min-w-0">
        {children}
      </ul>
    </section>
  );
}

/**
 * The screen at a glance: how many usages run, how often they were asked and what they
 * cost over the window. The two window figures are the server's totals.
 */
function JevOverview({
  lng,
  usages,
  statistics,
  pending,
}: {
  lng: Language;
  usages: JevUsageStatus[];
  /** Undefined while the first read is pending or after it failed. */
  statistics: JevStatisticsResponse | undefined;
  pending: boolean;
}) {
  const { t } = useTranslation(lng, 'translation');
  const windowFigure = (value: (read: JevStatisticsResponse) => string) => {
    if (statistics) return value(statistics);
    return pending ? (
      <Skeleton className="h-5 w-12 sm:mx-auto" />
    ) : (
      t(`${PREFIX}.statistics.noValue`)
    );
  };
  return (
    <div className="space-y-2">
      <JevFigures>
        <JevFigure ground="card" label={t(`${PREFIX}.overview.activeUsages`)}>
          {t(`${PREFIX}.overview.activeValue`, {
            active: usages.filter(item => item.effective).length,
            total: usages.length,
          })}
        </JevFigure>
        <JevFigure ground="card" label={t(`${PREFIX}.overview.operations`)}>
          {windowFigure(read => formatNumber(read.operations, lng))}
        </JevFigure>
        <JevFigure ground="card" label={t(`${PREFIX}.overview.cost`)}>
          {windowFigure(read => formatEuro(read.cost_eur, 4, lng))}
        </JevFigure>
      </JevFigures>
      <p className="text-xs text-muted-foreground">
        {t(`${PREFIX}.overview.window`, { count: statistics?.days ?? JEV_STATISTICS_WINDOW_DAYS })}
      </p>
    </div>
  );
}

export default function AdminJevSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const { data, loading, refreshing, error, setData, refetch } = useApiQuery<JevSettings>(
    ENDPOINT,
    {
      componentName: 'AdminJevSection',
    }
  );
  const { mutate, loading: saving } = useApiMutation<JevToggleUpdate, JevSettings>({
    method: 'PATCH',
    componentName: 'AdminJevSection',
  });
  const { mutate: mutateThresholds, loading: savingThresholds } = useApiMutation<
    JevThresholdUpdate,
    JevSettings
  >({ method: 'PATCH', componentName: 'AdminJevSection' });
  const statistics = useJevStatistics();
  const inFlight = useRef(false);
  const [saveError, setSaveError] = useState(false);
  const [saved, setSaved] = useState(false);
  // A change waits for any read in flight: one decided on a re-read's stale answer would be undone.
  const busy = saving || savingThresholds || loading || refreshing;
  const statisticsPending = !statistics.data && statistics.loading;

  /** One write at a time, whichever control asked: the server serializes them too. */
  const save = async (send: () => Promise<JevSettings | undefined>) => {
    if (inFlight.current || busy) return;
    inFlight.current = true;
    setSaveError(false);
    setSaved(false);
    try {
      const response = await send();
      if (response) {
        setData(response);
        setSaved(true);
      } else {
        setSaveError(true);
      }
    } catch {
      setSaveError(true);
    } finally {
      inFlight.current = false;
    }
  };
  const toggle = (usage: JevUsage | null, enabled: boolean) =>
    save(() => mutate(ENDPOINT, { usage, enabled }));
  const moveThresholds = (usage: JevUsage, values: Record<string, number>) =>
    save(() => mutateThresholds(THRESHOLDS_ENDPOINT, { usage, values }));

  return (
    <SettingsSection
      value="admin-jev"
      title={t('settings.admin.jev.title')}
      description={t('settings.admin.jev.description')}
      icon={Workflow}
    >
      <div className="space-y-4" aria-busy={busy}>
        {!data && loading && <ListSkeleton rows={3} label={t('common.loading')} />}
        {error && (
          <InfoBox role="alert" variant="error">
            {t(`${PREFIX}.loadError`)}
          </InfoBox>
        )}
        {saveError && (
          <InfoBox role="alert" variant="error">
            {t(`${PREFIX}.saveError`)}
          </InfoBox>
        )}
        {statistics.error && (
          <InfoBox role="alert" variant="error">
            {t(`${PREFIX}.statistics.error`)}
          </InfoBox>
        )}
        {data && (
          <>
            <GlobalSwitch
              lng={lng}
              checked={data.enabled}
              busy={busy}
              onChange={enabled => void toggle(null, enabled)}
            />
            <JevOverview
              lng={lng}
              usages={data.usages}
              statistics={statistics.data ?? undefined}
              pending={statisticsPending}
            />
          </>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p role="status" className="min-w-0 text-sm text-muted-foreground">
            {saved ? t(`${PREFIX}.saved`) : null}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="ghost"
              aria-disabled={busy}
              onClick={() => {
                if (busy) return;
                void refetch();
                void statistics.refetch();
              }}
            >
              {t(`${PREFIX}.refresh`)}
            </Button>
            <Button variant="outline" asChild>
              <Link href={settingsSectionHref(lng, 'admin-llm-config')}>
                {t(`${PREFIX}.configure`)}
              </Link>
            </Button>
          </div>
        </div>
        {data &&
          groupByFamily(data.usages).map(group => (
            <JevFamily key={group.family} lng={lng} family={group.family} usages={group.usages}>
              {group.usages.map(item => (
                <JevUsageRow
                  key={item.usage}
                  lng={lng}
                  item={item}
                  busy={busy}
                  days={statistics.data?.days ?? JEV_STATISTICS_WINDOW_DAYS}
                  statistics={statistics.data?.usages.find(entry => entry.usage === item.usage)}
                  statisticsPending={statisticsPending}
                  onToggle={(usage, enabled) => void toggle(usage, enabled)}
                  onMoveThresholds={moveThresholds}
                />
              ))}
            </JevFamily>
          ))}
        {data && (
          <InfoBox className="text-sm text-muted-foreground">{t(`${PREFIX}.fallbackHelp`)}</InfoBox>
        )}
      </div>
    </SettingsSection>
  );
}
