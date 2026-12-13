'use client';

/**
 * The passing facts that faded, and can still be restored (ADR-415).
 *
 * A fact nothing recalled for the person's count of days leaves their memories and
 * waits here until the trail lets it go. The block is an index entry that folds
 * closed: its count is the API's exact total, and a page shorter than the total
 * says so. It stands in the part that lists the passing facts, on that part's ground:
 * the fold is the card, a faded fact the page's background again.
 */
import { Disclosure } from '@/components/ui/disclosure';
import { RowActions } from '@/components/ui/row-actions';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { ArchiveRestore, History } from '@/lib/icons';
import { writtenInstant, type ForgottenMemory } from '@/lib/memories/lifetimes';
import { rowName } from '@/lib/memories/text-bounds';

export interface ForgottenMemoriesProps {
  lng: Language;
  /** The most recently faded facts, newest first. */
  items: ForgottenMemory[];
  /** The exact number of faded facts still restorable. */
  total: number;
  /** Days a faded fact stays restorable. */
  retentionDays: number;
  /** The fact being restored, if any. */
  restoringId: string | null;
  onRestore: (memory: ForgottenMemory) => void;
}

const DAY: Intl.DateTimeFormatOptions = { dateStyle: 'medium' };

export function ForgottenMemories({
  lng,
  items,
  total,
  retentionDays,
  restoringId,
  onRestore,
}: ForgottenMemoriesProps) {
  const { t } = useTranslation(lng);
  if (total === 0) return null;

  return (
    <Disclosure
      icon={History}
      title={t('memories.forgotten.title')}
      description={t('memories.forgotten.description', {
        days: formatNumber(retentionDays, lng),
      })}
      badge={formatNumber(total, lng)}
    >
      <div className="space-y-2 pb-3">
        {items.length < total && (
          <p className="text-xs text-muted-foreground">
            {t('memories.forgotten.shown_of_total', {
              shown: formatNumber(items.length, lng),
              total: formatNumber(total, lng),
            })}
          </p>
        )}
        <ul className="space-y-2">
          {items.map(memory => (
            <li
              key={memory.id}
              className="flex items-start gap-3 rounded-lg border border-border bg-background p-3"
            >
              <div className="min-w-0 flex-1">
                <p className="text-sm">{memory.content}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {t('memories.forgotten.row_dates', {
                    forgotten: writtenInstant(memory.forgotten_at, lng, DAY),
                    until: writtenInstant(memory.restorable_until, lng, DAY),
                  })}
                </p>
              </div>
              <RowActions
                menuLabel={t('common.actions_for', { name: rowName(memory.content) })}
                actions={[
                  {
                    key: 'restore',
                    label: t('memories.forgotten.restore'),
                    icon: ArchiveRestore,
                    loading: restoringId === memory.id,
                    onSelect: () => onRestore(memory),
                  },
                ]}
              />
            </li>
          ))}
        </ul>
      </div>
    </Disclosure>
  );
}
