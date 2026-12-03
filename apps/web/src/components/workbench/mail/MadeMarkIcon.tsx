'use client';

/**
 * MadeMarkIcon — what was created from a mail, as a row's mark (owner, 2026-12-02).
 *
 * An event, a task or a reminder made from the mail through its forms (« Ask LIA », the inbox
 * analysis) draws its tool's own glyph, once whatever the number made: the person sees at a glance
 * that this mail was already turned into something. Like the row's other marks it is an image
 * with a name, never the only carrier, and its name is the mouse's title too.
 */
import { Bell, CalendarDays, ListChecks, type LucideIcon } from '@/lib/icons';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import type { RecordSourceKind } from '@/lib/workbench/record-sources';

/** The glyph of each kind: the one its tool wears in the rail. */
const MARKS: Record<RecordSourceKind, { icon: LucideIcon; name: string }> = {
  event: { icon: CalendarDays, name: 'workbench.mail.made_event' },
  task: { icon: ListChecks, name: 'workbench.mail.made_task' },
  reminder: { icon: Bell, name: 'workbench.mail.made_reminder' },
};

export function MadeMarkIcon({
  lng,
  kind,
  className,
}: {
  lng: Language;
  kind: RecordSourceKind;
  className?: string;
}) {
  const { t } = useTranslation(lng);
  const { icon: Icon, name } = MARKS[kind];
  const said = t(name);
  return (
    <span
      role="img"
      aria-label={said}
      title={said}
      className={cn('inline-flex shrink-0', className)}
    >
      <Icon className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
    </span>
  );
}
