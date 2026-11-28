'use client';

/**
 * The messages on screen, by what they weigh (ADR-372).
 *
 * One chip among the list's chips, so a phone keeps it behind « Filters »: the page sorts what it
 * already shows, and nothing is asked until a line is chosen. The answer belongs to the rows it was
 * asked about: a re-read that only takes rows away or reorders them keeps it — a refresh never undoes
 * the sort (owner rule 2026-11-26) — while a page holding a message it never covered starts over.
 * What could not be read keeps its place and is counted; what is held costs nothing.
 *
 * Where the inbox analysis covers the list (it is on, and the list is the inbox), ITS categories
 * sort the list — one judgement of a mail, never a second one paid to disagree with it (owner,
 * 2026-11-25): no model is asked. A mail it has not analysed yet ranks after information, never
 * under what is known to be billing or noise.
 */
import { ChevronDown } from '@/lib/icons';
import { useState, type ReactNode } from 'react';
import { toast } from 'sonner';

import { FilterChip } from '@/components/ui/filter-chip';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { ASSIST_PATHS, type TriageAnswer, type TriagedMessage } from '@/lib/workbench/assist';
import type { MailLine } from '@/lib/workbench/mail';
import type { MailSummary } from '@/lib/workbench/types';
import type { MailAnalysisMarks, MailCategory } from '@/types/mail-analysis';

import { useAssistBounds } from '../WorkbenchShell';
import { AssistStars } from '@/components/selection-assist/AssistStars';
import { tellCost, useToldFailure } from './tellings';
import { useAssistCall } from '@/hooks/useAssistCall';

/** How a page can be read by what it weighs. */
export type TriageMode = 'important' | 'category' | 'priority';

const MODES: readonly TriageMode[] = ['important', 'category', 'priority'];
const IMPORTANCE: Readonly<Record<string, number>> = { high: 0, normal: 1, low: 2 };
const CATEGORIES: readonly string[] = [
  'work',
  'personal',
  'transactional',
  'notification',
  'newsletter',
  'other',
];

type Known = ReadonlyMap<string, TriagedMessage>;
/** What the analysis says of each listed mail; a mail it does not hold is absent. */
type Marks = ReadonlyMap<string, MailCategory | null>;
/** The analysis' own order; a mail not analysed yet stands after information. */
const ANALYSIS_ORDER: readonly (MailCategory | 'unknown')[] = [
  'urgent',
  'action',
  'important',
  'information',
  'unknown',
  'billing',
  'noise',
];
/** What « priority only » keeps of the analysis: what presses, and what is asked. */
const PRESSING: ReadonlySet<MailCategory> = new Set(['urgent', 'action']);

function analysisRank(line: MailLine, marks: Marks): number {
  return ANALYSIS_ORDER.indexOf(marks.get(line.message.id) ?? 'unknown');
}

/**
 * @param lines - The lines, in the mailbox's order.
 * @param marks - What the analysis says of each.
 * @param mode - How they are read.
 * @returns The lines to show, the analysis' order kept among equals' mailbox order.
 */
export function analysedLines(
  lines: readonly MailLine[],
  marks: Marks,
  mode: TriageMode
): readonly MailLine[] {
  if (mode === 'priority') {
    return lines.filter(line => PRESSING.has(marks.get(line.message.id) ?? 'information'));
  }
  return [...lines].sort((one, other) => analysisRank(one, marks) - analysisRank(other, marks));
}

function importanceOf(line: MailLine, known: Known): number {
  return IMPORTANCE[known.get(line.message.id)?.importance ?? 'normal'] ?? IMPORTANCE.normal;
}

function categoryOf(line: MailLine, known: Known): number {
  const category = known.get(line.message.id)?.category ?? 'other';
  const rank = CATEGORIES.indexOf(category);
  return rank < 0 ? CATEGORIES.length : rank;
}

/**
 * @param lines - The lines, in the mailbox's order.
 * @param known - What each message weighs.
 * @param mode - How they are read.
 * @returns The lines to show: a sort keeps the mailbox's order among equals.
 */
export function triagedLines(
  lines: readonly MailLine[],
  known: Known,
  mode: TriageMode
): readonly MailLine[] {
  if (mode === 'priority') return lines.filter(line => importanceOf(line, known) === 0);
  const rank = mode === 'category' ? categoryOf : importanceOf;
  return [...lines].sort((one, other) => rank(one, known) - rank(other, known));
}

export interface MailTriage {
  /** The lines the screen shows. */
  lines: readonly MailLine[];
  /** What a row says of its kind, sorted by kind. */
  noteOf: (message: MailSummary) => string | undefined;
  /** The chip; nothing where a click may not ask a model. */
  chip: ReactNode;
  /** It narrows or orders what is shown. */
  on: boolean;
}

/** When the mailbox received a mail, or null where it does not say. */
function receivedOf(message: MailSummary): number | null {
  const at = message.received_at === null ? Number.NaN : Date.parse(message.received_at);
  return Number.isNaN(at) ? null : at;
}

/**
 * Whether the mails it never covered come after every mail it kept in the mailbox's order: older
 * than all of them — the next page's first mails, wherever a grouping draws them (a refilled reply
 * joins its conversation's line) — or, where a mail says no date, later in the listing.
 */
function refilledAtTheEnd(
  messages: readonly MailSummary[],
  kept: readonly MailSummary[],
  refilled: readonly MailSummary[]
): boolean {
  const dated = (at: number | null): at is number => at !== null;
  const keptTimes = kept.map(receivedOf).filter(dated);
  const refilledTimes = refilled.map(receivedOf).filter(dated);
  if (keptTimes.length === kept.length && refilledTimes.length === refilled.length) {
    return Math.max(...refilledTimes) <= Math.min(...keptTimes);
  }
  const lastKept = Math.max(...kept.map(message => messages.indexOf(message)));
  return refilled.every(message => messages.indexOf(message) > lastKept);
}

/**
 * Whether the rows are still the page a triage weighed: its own messages — fewer of them, in any
 * order — and at most as many messages it never covered as left it, at the end: the next page's
 * first mails, refilled after an act took some away. A mail it never covered above one it did (a
 * new mail arrived), more of them than left (more were loaded), or none of its own (another page)
 * is another page.
 */
function samePage(messages: readonly MailSummary[], members: ReadonlySet<string>): boolean {
  const kept = messages.filter(message => members.has(message.id));
  const refilled = messages.filter(message => !members.has(message.id));
  if (refilled.length === 0) return true;
  if (kept.length === 0 || refilled.length > members.size - kept.length) return false;
  return refilledAtTheEnd(messages, kept, refilled);
}

/**
 * The page a triage answers for, in the listing it was asked in: it holds while the rows are that
 * page (`samePage`: an archived mail and the page refilled at its end, the newest of a
 * conversation gone, a re-read in another order), and becomes the list itself once a mail it
 * never covered arrives, or the person reads another listing (a folder, a search, another
 * grouping). A refilled mail was never weighed: it ranks as an ordinary one, as a mail the answer
 * left out does.
 *
 * @param lines - The lines, in the mailbox's order.
 * @param listing - What is listed, as the selection names it.
 * @returns The scope the answer, the analysis' marks and the chosen line are kept under.
 */
function useTriageScope(lines: readonly MailLine[], listing: string): string {
  const messages = lines.flatMap(line => line.members);
  const ids = messages.map(member => member.id);
  const current = `${listing}|${ids.join('|')}`;
  const [page, setPage] = useState(() => ({ listing, scope: current, members: new Set(ids) }));
  const covered = page.listing === listing && samePage(messages, page.members);
  // Derived during render, never in an effect: the new page is adopted before anything is shown.
  if (!covered) setPage({ listing, scope: current, members: new Set(ids) });
  return covered ? page.scope : current;
}

/** What the analysis says of a page, read once for it; null where it does not cover it. */
function useAnalysisMarks(
  scope: string,
  marksOf: ((ids: readonly string[]) => Promise<MailAnalysisMarks>) | undefined
) {
  const [read, setRead] = useState<{ scope: string; marks: Marks | null } | null>(null);
  // Only where the analysis may cover the list: marks read in the inbox never sort another one.
  const marks = marksOf && read?.scope === scope ? read.marks : undefined;
  /** The page's marks: a map where the analysis covers it, null where it does not. */
  const readMarks = async (ids: readonly string[]): Promise<Marks | null> => {
    if (!marksOf) return null;
    if (marks !== undefined) return marks;
    const answer = await marksOf(ids);
    const found = answer.covers
      ? new Map(answer.items.map(item => [item.message_id, item.category]))
      : null;
    setRead({ scope, marks: found });
    return found;
  };
  return { marks: marks ?? null, readMarks };
}

/**
 * @param lng - The reader's language.
 * @param lines - The lines, in the mailbox's order.
 * @param pageSize - How many messages one answer weighs.
 * @param marksOf - What the analysis says of a page, where it may cover it (the inbox).
 * @param listing - What is listed (a folder, a search, a grouping): another one starts over.
 * @returns What the list shows, and the chip that changes it.
 */
export function useMailTriage(
  lng: Language,
  lines: readonly MailLine[],
  pageSize: number,
  marksOf?: (messageIds: readonly string[]) => Promise<MailAnalysisMarks>,
  listing = ''
): MailTriage {
  const { t } = useTranslation(lng);
  const bounds = useAssistBounds();
  const scope = useTriageScope(lines, listing);
  const call = useAssistCall<TriageAnswer>(scope);
  const analysis = useAnalysisMarks(scope, marksOf);
  const [chosen, setChosen] = useState<{ scope: string; mode: TriageMode } | null>(null);
  useToldFailure(lng, call.state);
  const answer = call.state.status === 'done' ? call.state.value : null;
  const sorted = answer !== null || analysis.marks !== null;
  const known: Known = new Map(answer?.items.map(item => [item.id, item]));
  const shown = (byMode: TriageMode) =>
    analysis.marks
      ? analysedLines(lines, analysis.marks, byMode)
      : triagedLines(lines, known, byMode);
  const picked = sorted && chosen?.scope === scope ? chosen.mode : null;
  const { mode, view } = triageView(lines, picked, shown);
  // A pick « Priority » can no longer honour lets go, as the pick itself would have said.
  if (picked && !mode) setChosen(null);
  const running = call.state.status === 'running';

  const settled = (next: TriageMode, none: boolean) => {
    if (next === 'priority' && none) {
      toast.info(t('workbench.assist.triage.none_priority'));
      setChosen(null);
      return;
    }
    setChosen({ scope, mode: next });
  };
  const weighByModel = async (next: TriageMode) => {
    const weighed = answer
      ? answer
      : await call.run(ASSIST_PATHS.mailTriage, {
          message_ids: lines.slice(0, pageSize).map(line => line.message.id),
        });
    if (!weighed) return;
    if (!answer) {
      tellCost(weighed.usage);
      if (weighed.skipped > 0) {
        toast.info(t('workbench.assist.triage.skipped', { count: weighed.skipped }));
      }
    }
    settled(next, !weighed.items.some(item => item.importance === 'high'));
  };
  const pick = async (next: TriageMode) => {
    let marks: Marks | null;
    try {
      marks = await analysis.readMarks(lines.map(line => line.message.id));
    } catch {
      // The analysis may cover the list: no second judgement is paid on a read that failed.
      toast.error(t('workbench.assist.triage.analysis_unread'));
      return;
    }
    if (marks) {
      settled(next, analysedLines(lines, marks, 'priority').length === 0);
      return;
    }
    await weighByModel(next);
  };

  return {
    lines: view,
    noteOf: message => {
      if (mode !== 'category') return undefined;
      if (analysis.marks) {
        const marked = analysis.marks.get(message.id);
        return marked ? t(`workbench.mail.analysis.categories.${marked}`) : undefined;
      }
      const category = known.get(message.id)?.category;
      if (!category) return undefined;
      return t(`workbench.assist.triage.categories.${category}`, {
        defaultValue: t('workbench.assist.triage.categories.other'),
      });
    },
    on: mode !== null,
    chip: bounds && lines.length > 0 && (
      <TriageChip
        lng={lng}
        mode={mode}
        running={running}
        onPick={next => void pick(next)}
        onMailboxOrder={() => setChosen(null)}
      />
    ),
  };
}

/**
 * What the list shows for the mode picked. « Priority » never empties a page that holds mail:
 * its last pressing mail gone (archived, read elsewhere), the mailbox's order comes back.
 *
 * @param lines - The lines, in the mailbox's order.
 * @param picked - The mode the person picked for this page, if any.
 * @param shown - The lines a mode shows.
 * @returns The mode in force, and the lines it shows.
 */
function triageView(
  lines: readonly MailLine[],
  picked: TriageMode | null,
  shown: (mode: TriageMode) => readonly MailLine[]
): { mode: TriageMode | null; view: readonly MailLine[] } {
  if (!picked) return { mode: null, view: lines };
  const view = shown(picked);
  return view.length === 0 && lines.length > 0
    ? { mode: null, view: lines }
    : { mode: picked, view };
}

/** The chip and its menu: how the page is read, and the way back to the mailbox's order. */
function TriageChip({
  lng,
  mode,
  running,
  onPick,
  onMailboxOrder,
}: {
  lng: Language;
  mode: TriageMode | null;
  running: boolean;
  onPick: (mode: TriageMode) => void;
  onMailboxOrder: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <FilterChip
          size="compact"
          active={mode !== null}
          busy={running}
          icon={AssistStars}
          label={t(mode ? `workbench.assist.triage.${mode}` : 'workbench.assist.triage.label')}
          trail={<ChevronDown aria-hidden="true" />}
        />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <DropdownMenuRadioGroup
          value={mode ?? ''}
          onValueChange={value => {
            const next = MODES.find(item => item === value);
            if (next) onPick(next);
          }}
        >
          {MODES.map(item => (
            <DropdownMenuRadioItem key={item} value={item}>
              {t(`workbench.assist.triage.${item}`)}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        {mode && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={onMailboxOrder}>
              {t('workbench.assist.triage.mailbox_order')}
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
