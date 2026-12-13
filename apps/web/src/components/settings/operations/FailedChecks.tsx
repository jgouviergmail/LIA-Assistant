'use client';

/**
 * The rules a self-test found not holding (ADR-408), each by its sentence.
 *
 * One measurement, one wording: the host's card says it of the host's last
 * self-test, the journal of a self-test's own run. A rule this build does not
 * know yet is shown by its name, and a self-test whose every rule held adds
 * nothing — its state already says so.
 */

import type { TextTranslator } from '@/i18n/types';
import { failedChecks } from '@/lib/operations';

const KEYS = 'settings.admin.operations.hosts';

export function FailedChecks({
  checks,
  t,
}: {
  /** Each rule the self-test measured, by name: whether it held. */
  checks: Record<string, boolean>;
  t: TextTranslator;
}) {
  const failed = failedChecks(checks);
  if (failed.length === 0) return null;
  return (
    <div className="space-y-1">
      <p className="text-xs text-muted-foreground">{t(`${KEYS}.failed_checks`)}</p>
      <ul className="list-disc space-y-0.5 pl-5 text-sm">
        {failed.map(name => (
          <li key={name}>{t(`${KEYS}.checks.${name}`, { defaultValue: name })}</li>
        ))}
      </ul>
    </div>
  );
}
