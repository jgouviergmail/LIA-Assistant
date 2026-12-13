/**
 * The inbox analysis panel's decisions, pure: where a row stands, what the folded bar says,
 * whether the analysis is at work, and the received column's two words.
 *
 * The API already judged every row at the reading and ordered them the most pressing first
 * (`domains/mail_analysis/panel.py`); nothing here re-ranks or re-counts. A page is cut into
 * three sections the way the mock-ups draw them — what calls for the reader (the categories
 * that press, the mails being analysed or failed, those answered before their analysis), the
 * bills, the noise — each in the order the API sent it.
 */
import { getIntlLocale, type Language } from '@/i18n/settings';
import { daysBetween } from '@/lib/workbench/mail';
import { dayIn } from '@/lib/workbench/tasks';
import {
  MAIL_CATEGORIES,
  type MailAnalysisCounts,
  type MailAnalysisPanel,
  type MailAnalysisRow,
  type MailCategory,
} from '@/types/mail-analysis';

/** The sections a page is drawn in. */
export type MailAnalysisSection = 'main' | 'billing' | 'noise';

/** The categories a person is asked to look at first. */
const PRESSING: ReadonlySet<MailCategory> = new Set(['urgent', 'action', 'important']);

/** Where a row is drawn. */
export function sectionOf(row: MailAnalysisRow): MailAnalysisSection {
  if (row.category === 'billing') return 'billing';
  if (row.category === 'noise') return 'noise';
  return 'main';
}

/** A page's rows by section, each in the order the API sent them. */
export function sectioned(
  rows: readonly MailAnalysisRow[]
): Record<MailAnalysisSection, MailAnalysisRow[]> {
  const sections: Record<MailAnalysisSection, MailAnalysisRow[]> = {
    main: [],
    billing: [],
    noise: [],
  };
  for (const row of rows) sections[sectionOf(row)].push(row);
  return sections;
}

/** The row the folded bar names: the most pressing one not answered yet, if any. */
export function firstToSee(rows: readonly MailAnalysisRow[]): MailAnalysisRow | null {
  return (
    rows.find(row => row.category !== null && PRESSING.has(row.category) && !row.answered_at) ??
    null
  );
}

/** A category the bar counts, and how many rows it holds. */
export interface CategoryCount {
  category: MailCategory;
  count: number;
}

/** The categories holding a row, in their order, with their counts. */
export function heldCategories(counts: MailAnalysisCounts): CategoryCount[] {
  return MAIL_CATEGORIES.map(category => ({
    category,
    count: counts.by_category[category] ?? 0,
  })).filter(item => item.count > 0);
}

/** The counts a narrow bar has room for, and how many rows the rest hold. */
export function barCounts(
  counts: MailAnalysisCounts,
  room: number
): { shown: CategoryCount[]; others: number } {
  const held = heldCategories(counts);
  const shown = held.slice(0, room);
  const others = counts.total - shown.reduce((sum, item) => sum + item.count, 0);
  return { shown, others };
}

/** Whether the person stopped their analysis: its mails wait until they resume it. */
export function analysisStopped(panel: MailAnalysisPanel): boolean {
  return panel.enabled && panel.stopped;
}

/**
 * Whether the analysis is at work for the person: mails being analysed (a first time, or again),
 * a read asked and not made yet, or mails a read left for the next — never once they stopped it.
 */
export function analysisAtWork(panel: MailAnalysisPanel): boolean {
  if (!panel.enabled || panel.stopped) return false;
  const { requested_at: requested, synced_at: synced, more_to_read: more } = panel.read;
  const awaited = requested !== null && (synced === null || requested > synced);
  return panel.under_way > 0 || awaited || more;
}

/** A row analysed before and being analysed again: its former analysis is what it shows. */
export function beingReanalysed(row: MailAnalysisRow): boolean {
  return row.status === 'pending' && row.summary !== '';
}

/** The received column: the time, and the day in words. */
export interface ReceivedParts {
  time: string;
  day: string;
}

/**
 * When a mail arrived, as the table's two lines say it: its time, then « today », « yesterday »,
 * a weekday this week, else its date — in the app's language and the person's zone.
 */
export function receivedParts(
  iso: string,
  now: Date,
  zone: string | undefined,
  lng: Language
): ReceivedParts {
  const instant = new Date(iso);
  const locale = getIntlLocale(lng);
  const format = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat(locale, { ...options, timeZone: zone }).format(instant);
  const time = format({ hour: '2-digit', minute: '2-digit' });
  const age = daysBetween(dayIn(zone, instant), dayIn(zone, now));
  const relative = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' });
  if (age <= 1) return { time, day: relative.format(-Math.max(age, 0), 'day') };
  if (age < 7) return { time, day: format({ weekday: 'long' }) };
  return { time, day: format({ day: 'numeric', month: 'short' }) };
}

/** The part of the counts a row stands in: its category, else why it has none (the API's). */
function partOf(row: MailAnalysisRow): MailCategory | 'pending' | 'failed' | 'unjudged' {
  if (row.category !== null) return row.category;
  if (row.status === 'failed') return 'failed';
  return row.status === 'ready' ? 'unjudged' : 'pending';
}

/** The counts with one row moved from one part to another (null: out of the panel). */
function moved(
  counts: MailAnalysisCounts,
  from: ReturnType<typeof partOf>,
  to: ReturnType<typeof partOf> | null
): MailAnalysisCounts {
  const next: MailAnalysisCounts = { ...counts, by_category: { ...counts.by_category } };
  const shift = (part: ReturnType<typeof partOf>, delta: number) => {
    if (part === 'pending' || part === 'failed' || part === 'unjudged') next[part] += delta;
    else next.by_category[part] += delta;
  };
  shift(from, -1);
  if (to === null) next.total -= 1;
  else shift(to, 1);
  return next;
}

/**
 * The panel once a row was removed from the analysis: the row gone from the page, and the
 * counts it stood in — exact, so nothing shown is a guess while the panel is read again.
 */
export function withoutRow(panel: MailAnalysisPanel, rowId: string): MailAnalysisPanel {
  const row = panel.rows.find(item => item.id === rowId);
  if (!row) return panel;
  return {
    ...panel,
    rows: panel.rows.filter(item => item.id !== rowId),
    counts: moved(panel.counts, partOf(row), null),
    matching: Math.max(panel.matching - 1, 0),
  };
}

/**
 * The panel once a mail was filed: into a folder it left the inbox, its row leaves; under a
 * label it stays, its proposal settled (the server's own reading says the same).
 */
export function filed(panel: MailAnalysisPanel, rowId: string): MailAnalysisPanel {
  const row = panel.rows.find(item => item.id === rowId);
  if (!row?.label) return panel;
  if (row.label.kind === 'folder') return withoutRow(panel, rowId);
  return {
    ...panel,
    rows: panel.rows.map(item => (item.id === rowId ? { ...item, label: null } : item)),
  };
}

/** The panel once a failed row was asked again: it is being analysed. */
export function retried(panel: MailAnalysisPanel, rowId: string): MailAnalysisPanel {
  const row = panel.rows.find(item => item.id === rowId);
  if (!row || row.status !== 'failed') return panel;
  const again: MailAnalysisRow = { ...row, status: 'pending', error_code: null };
  return {
    ...panel,
    rows: panel.rows.map(item => (item.id === rowId ? again : item)),
    counts: moved(panel.counts, partOf(row), partOf(again)),
  };
}

/** A currency's mark in the app's language (`€`, `$`, `CHF`), its code when none is known. */
export function currencyMark(code: string, lng: Language): string {
  try {
    const parts = new Intl.NumberFormat(getIntlLocale(lng), {
      style: 'currency',
      currency: code,
    }).formatToParts(0);
    return parts.find(part => part.type === 'currency')?.value ?? code;
  } catch {
    // Not an ISO 4217 code the runtime knows: the code as the mail gave it.
    return code;
  }
}
