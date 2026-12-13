'use client';

/**
 * The person's own count of days for passing facts (ADR-415).
 *
 * A memory has two lifetimes: pinned it lasts, unpinned it is a passing fact that
 * fades once nothing recalled it for this many days. The count stands in the part of
 * the screen that lists those facts, on that part's ground: it draws no panel of its
 * own. The count and its bounds are the API's (published because enforced, ADR-184);
 * a shorter count is announced with what it does that night.
 */
import { DaysCountField } from '@/components/settings/DaysCountField';
import { Card } from '@/components/ui/card';
import { RetryButton } from '@/components/ui/retry-button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import type { MemoryLifetimes } from '@/lib/memories/lifetimes';

export interface MemoryLifetimeFieldProps {
  lng: Language;
  lifetimes: MemoryLifetimes;
  /** Long-term memory is off: nothing fades meanwhile, and the block says so. */
  paused: boolean;
  /** The count is being written. */
  saving: boolean;
  onSave: (days: number) => void;
}

export interface MemoryLifetimeBlockProps extends Omit<MemoryLifetimeFieldProps, 'lifetimes'> {
  /** Undefined until the settings are read. */
  lifetimes: MemoryLifetimes | undefined;
  /** The settings could not be read, and nothing of them is on screen. */
  failed: boolean;
  /** A read of the settings is on its way again. */
  retrying: boolean;
  onRetry: () => void;
}

/**
 * The count's field once the settings are read; a failed read is said, with its
 * retry; a first read on its way shows nothing yet.
 */
export function MemoryLifetimeBlock({
  lifetimes,
  failed,
  retrying,
  onRetry,
  ...field
}: MemoryLifetimeBlockProps) {
  const { t } = useTranslation(field.lng);
  if (lifetimes) return <MemoryLifetimeField lifetimes={lifetimes} {...field} />;
  if (!failed) return null;
  return (
    <Card variant="flat" className="flex items-center justify-between gap-3 p-3">
      <p role="alert" className="text-sm text-destructive">
        {t('memories.lifetimes.load_error')}
      </p>
      <RetryButton size="sm" busy={retrying} onRetry={onRetry}>
        {t('common.retry')}
      </RetryButton>
    </Card>
  );
}

export function MemoryLifetimeField({
  lng,
  lifetimes,
  paused,
  saving,
  onSave,
}: MemoryLifetimeFieldProps) {
  const { t } = useTranslation(lng);
  const bounds = {
    min: lifetimes.passing_retention_days_min,
    max: lifetimes.passing_retention_days_max,
  };
  const written = { min: formatNumber(bounds.min, lng), max: formatNumber(bounds.max, lng) };

  return (
    <div className="space-y-3">
      <p className="text-xs text-muted-foreground">{t('memories.lifetimes.description')}</p>
      {paused && <p className="text-xs text-warning">{t('memories.lifetimes.paused_note')}</p>}
      <DaysCountField
        lng={lng}
        days={lifetimes.passing_retention_days}
        bounds={bounds}
        saving={saving}
        label={t('memories.lifetimes.days_label')}
        help={t('memories.lifetimes.days_help', {
          ...written,
          trail: formatNumber(lifetimes.forgotten_retention_days, lng),
        })}
        invalid={t('memories.lifetimes.days_invalid', written)}
        shorterNote={t('memories.lifetimes.shorter_note')}
        onSave={onSave}
      />
    </div>
  );
}
