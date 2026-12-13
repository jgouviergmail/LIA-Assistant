'use client';

/**
 * What LIA does with the person's directives, said above their list (ADR-415).
 *
 * They are read at every turn and never fade. Past a size the API states, they can
 * no longer all be read at once: the note then says so with the API's own figures,
 * and what to do about it.
 */
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import type { MemoryLifetimes } from '@/lib/memories/lifetimes';

export interface MemoryDirectivesNoteProps {
  lng: Language;
  /** How the directives are read; undefined until the settings are read. */
  directives: MemoryLifetimes['directives'] | undefined;
}

export function MemoryDirectivesNote({ lng, directives }: MemoryDirectivesNoteProps) {
  const { t } = useTranslation(lng);
  return (
    <>
      <p className="text-xs text-muted-foreground">{t('memories.procedural_note')}</p>
      {directives !== undefined && !directives.read_whole && (
        <p className="text-xs text-warning">
          {t('memories.directives_over_budget', {
            total: formatNumber(directives.total_chars, lng),
            max: formatNumber(directives.max_chars, lng),
          })}
        </p>
      )}
    </>
  );
}
