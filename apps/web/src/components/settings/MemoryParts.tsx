'use client';

/**
 * The strong memory, in three parts from the strongest down (ADR-415): the person's
 * rules and directives, the facts that last, the facts that pass.
 *
 * Each part is an index entry that folds closed and states its exact size — the API's
 * own aggregate over the whole set, never the number of rows the page listed. A part
 * whose page is shorter than that size says so, and then counts no category: a count
 * shown is exact, or it does not exist (ADR-185). A directive is its text; a fact keeps
 * what qualifies and weights it, under its category. Changing a fact's lifetime moves
 * its row to the other part: the keyboard follows it, or stays where it stood.
 */
import { useRef, type ReactNode, type RefObject } from 'react';

import {
  ForgottenMemories,
  type ForgottenMemoriesProps,
} from '@/components/settings/ForgottenMemories';
import { MemoryDirectivesNote } from '@/components/settings/MemoryDirectivesNote';
import { CATEGORY_ICONS } from '@/components/settings/MemoryFormFields';
import {
  MemoryLifetimeBlock,
  type MemoryLifetimeBlockProps,
} from '@/components/settings/MemoryLifetimeField';
import { MemoryRow } from '@/components/settings/MemoryRow';
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion';
import { Disclosure } from '@/components/ui/disclosure';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { MEMORY_CATEGORIES, partOf, type Memory, type MemoryPartCounts } from '@/hooks/useMemories';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { Hourglass, Pin, ScrollText, type LucideIcon } from '@/lib/icons';

type PartKey = keyof MemoryPartCounts;

/** What the person can do on a row, and which of those acts is on its way. */
export interface MemoryRowActs {
  /** The memory whose lifetime is being written, if any. */
  pinBusyId: string | null;
  /** An edit is being written somewhere in the list. */
  editBusy: boolean;
  /** A deletion is being written somewhere in the list. */
  deleteBusy: boolean;
  onTogglePin: (memory: Memory) => void;
  onEdit: (memory: Memory) => void;
  onDelete: (memory: Memory) => void;
}

export interface MemoryPartsProps {
  lng: Language;
  /** The page of memories the API listed, the strongest first. */
  memories: Memory[];
  /** The exact size of each part; undefined when the API stated none. */
  parts: MemoryPartCounts | undefined;
  /** The page holds every memory of the account: what it lists may then be counted. */
  whole: boolean;
  /** The present, in milliseconds: tells a day still ahead from one already passed. */
  nowMs: number;
  acts: MemoryRowActs;
  /** The person's count of days, shown with the facts it makes fade. */
  lifetime: MemoryLifetimeBlockProps;
  /** The passing facts that faded and can still be restored. */
  trail: Omit<ForgottenMemoriesProps, 'lng'>;
}

function createdAt(memory: Memory): number {
  return memory.created_at ? new Date(memory.created_at).getTime() : 0;
}

/** Newest first, as every list of the screen reads. */
function newestFirst(memories: Memory[]): Memory[] {
  return [...memories].sort((a, b) => createdAt(b) - createdAt(a));
}

/** The rows of a part under their category, in the categories' own order. */
function byCategory(memories: Memory[]): Array<[string, Memory[]]> {
  const groups = new Map<string, Memory[]>();
  for (const memory of newestFirst(memories)) {
    groups.set(memory.category, [...(groups.get(memory.category) ?? []), memory]);
  }
  const known: readonly string[] = MEMORY_CATEGORIES;
  // A category this page does not know yet still shows its rows, after the others.
  const order = [...known, ...[...groups.keys()].filter(category => !known.includes(category))];
  return order.flatMap((category): Array<[string, Memory[]]> => {
    const rows = groups.get(category);
    return rows ? [[category, rows]] : [];
  });
}

/** A category's emoji; none for a category this page does not know yet. */
function categoryIcon(category: string): string | undefined {
  const known = MEMORY_CATEGORIES.find(name => name === category);
  return known && CATEGORY_ICONS[known];
}

interface PartRows {
  lng: Language;
  rows: Memory[];
  nowMs: number;
  acts: MemoryRowActs;
}

function Rows({ lng, rows, nowMs, acts }: PartRows) {
  return (
    <div className="space-y-2">
      {rows.map(memory => (
        <MemoryRow
          key={memory.id}
          lng={lng}
          memory={memory}
          nowMs={nowMs}
          pinBusy={acts.pinBusyId === memory.id}
          editBusy={acts.editBusy}
          deleteBusy={acts.deleteBusy}
          onTogglePin={acts.onTogglePin}
          onEdit={acts.onEdit}
          onDelete={acts.onDelete}
        />
      ))}
    </div>
  );
}

/** The facts of a part under their categories, each one folded until it is opened. */
function CategoryFolds({ lng, rows, nowMs, acts, counted }: PartRows & { counted: boolean }) {
  const { t } = useTranslation(lng);
  return (
    <Accordion type="multiple" defaultValue={[]}>
      {byCategory(rows).map(([category, facts]) => (
        <AccordionItem key={category} value={category} className="last:border-b-0">
          <AccordionTrigger className="py-3 hover:no-underline">
            <span className="flex items-center gap-2">
              <span aria-hidden="true">{categoryIcon(category)}</span>
              <span className="font-medium">{t(`memories.categories.${category}`)}</span>
              {counted && (
                <span className="text-sm text-muted-foreground">
                  ({formatNumber(facts.length, lng)})
                </span>
              )}
            </span>
          </AccordionTrigger>
          <AccordionContent>
            <Rows lng={lng} rows={facts} nowMs={nowMs} acts={acts} />
          </AccordionContent>
        </AccordionItem>
      ))}
    </Accordion>
  );
}

interface PartProps {
  lng: Language;
  icon: LucideIcon;
  title: string;
  description: string;
  /** The rows the page listed of this part. */
  listed: number;
  /** The part's exact size; undefined when the API stated none. */
  size: number | undefined;
  /** The page is shorter than the part: said, with both figures. */
  cut: boolean;
  /** What the part says when it holds nothing. */
  empty: string;
  summaryRef: RefObject<HTMLElement | null>;
  /** What stands above the rows: what LIA does with them, or their setting. */
  lead?: ReactNode;
  /** What stands under the rows. */
  trail?: ReactNode;
  children: ReactNode;
}

/** One part of the memory: an index entry with its exact size, opened on demand. */
function Part({
  lng,
  icon,
  title,
  description,
  listed,
  size,
  cut,
  empty,
  summaryRef,
  lead,
  trail,
  children,
}: PartProps) {
  const { t } = useTranslation(lng);
  return (
    <Disclosure
      surface="nested"
      icon={icon}
      title={title}
      description={description}
      badge={size === undefined ? undefined : formatNumber(size, lng)}
      summaryRef={summaryRef}
    >
      <div className="space-y-3">
        {lead}
        {cut && size !== undefined && (
          <p className="text-xs text-muted-foreground">
            {listed === 0
              ? t('memories.parts.none_listed', { total: formatNumber(size, lng) })
              : t('memories.forgotten.shown_of_total', {
                  shown: formatNumber(listed, lng),
                  total: formatNumber(size, lng),
                })}
          </p>
        )}
        {/* A part the page lists nothing of holds nothing — unless the page was cut
            before reaching it, which the line above has just said. */}
        {listed > 0 ? children : !cut && <p className="text-sm text-muted-foreground">{empty}</p>}
        {trail}
      </div>
    </Disclosure>
  );
}

export function MemoryParts({
  lng,
  memories,
  parts,
  whole,
  nowMs,
  acts,
  lifetime,
  trail,
}: MemoryPartsProps) {
  const { t } = useTranslation(lng);
  const region = useRef<HTMLDivElement>(null);
  const directivesSummary = useRef<HTMLElement>(null);
  const lastingSummary = useRef<HTMLElement>(null);
  const passingSummary = useRef<HTMLElement>(null);
  const summaries: Record<PartKey, RefObject<HTMLElement | null>> = {
    directives: directivesSummary,
    lasting: lastingSummary,
    passing: passingSummary,
  };
  // The part a row was last acted on in: where the keyboard goes when that act left
  // the part with no row to take it.
  const acted = useRef<PartKey | null>(null);
  useFocusKeeper(region, {
    fallbacks: () => (acted.current ? [summaries[acted.current].current] : []),
  });
  // Each act may take the row out of its part — a lifetime changed, a fact edited into
  // a rule, a deletion: it says where it was pressed.
  const followed: MemoryRowActs = {
    ...acts,
    onTogglePin: memory => {
      acted.current = partOf(memory);
      acts.onTogglePin(memory);
    },
    onEdit: memory => {
      acted.current = partOf(memory);
      acts.onEdit(memory);
    },
    onDelete: memory => {
      acted.current = partOf(memory);
      acts.onDelete(memory);
    },
  };

  const listed: Record<PartKey, Memory[]> = { directives: [], lasting: [], passing: [] };
  for (const memory of memories) listed[partOf(memory)].push(memory);
  // A part whose size the API stated is cut when the page lists fewer rows; one it
  // did not state is cut whenever the page itself is — any part may then hold the rows
  // the page left out, so none counts a category nor says it holds nothing.
  const cut = (part: PartKey) => (parts ? listed[part].length < parts[part] : !whole);
  // What the folded part says of how long a passing fact lasts: the person's own count
  // of days — never one that is not running (memory off), nor one that was not read.
  const days = lifetime.lifetimes?.passing_retention_days;
  let passingLine = t('memories.parts.passing_description_unknown');
  if (lifetime.paused) {
    passingLine = t('memories.parts.passing_description_paused');
  } else if (days !== undefined) {
    passingLine = t('memories.parts.passing_description', {
      count: days,
      formatted: formatNumber(days, lng),
    });
  }

  return (
    <div ref={region} className="space-y-2">
      <Part
        lng={lng}
        icon={ScrollText}
        title={t('memories.categories.procedural')}
        description={t('memories.parts.directives_description')}
        listed={listed.directives.length}
        size={parts?.directives}
        cut={cut('directives')}
        empty={t('memories.parts.directives_empty')}
        summaryRef={directivesSummary}
        lead={<MemoryDirectivesNote lng={lng} directives={lifetime.lifetimes?.directives} />}
      >
        <Rows lng={lng} rows={newestFirst(listed.directives)} nowMs={nowMs} acts={followed} />
      </Part>
      <Part
        lng={lng}
        icon={Pin}
        title={t('memories.parts.lasting_title')}
        description={t('memories.parts.lasting_description')}
        listed={listed.lasting.length}
        size={parts?.lasting}
        cut={cut('lasting')}
        empty={t('memories.parts.lasting_empty')}
        summaryRef={lastingSummary}
      >
        <CategoryFolds
          lng={lng}
          rows={listed.lasting}
          nowMs={nowMs}
          acts={followed}
          counted={!cut('lasting')}
        />
      </Part>
      <Part
        lng={lng}
        icon={Hourglass}
        title={t('memories.lifetimes.title')}
        description={passingLine}
        listed={listed.passing.length}
        size={parts?.passing}
        cut={cut('passing')}
        empty={t('memories.parts.passing_empty')}
        summaryRef={passingSummary}
        lead={<MemoryLifetimeBlock {...lifetime} />}
        trail={<ForgottenMemories lng={lng} {...trail} />}
      >
        <CategoryFolds
          lng={lng}
          rows={listed.passing}
          nowMs={nowMs}
          acts={followed}
          counted={!cut('passing')}
        />
      </Part>
    </div>
  );
}
