'use client';

/**
 * One memory of the list: what it says, how long it lasts, what the person can do.
 *
 * A pinned memory lasts and wears the theme tint. An unpinned one is a passing fact:
 * the row says the day it fades unless something recalls it before (ADR-415), the
 * API's own date. A directive is always pinned, so its row offers no pin to remove —
 * and it is its text alone: nothing qualifies a rule the person set, and nothing
 * weights it.
 */
import { Badge } from '@/components/ui/badge';
import { MarkedText } from '@/components/ui/marked-text';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { getEmotionalEmoji, type Memory } from '@/hooks/useMemories';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Clock, Hourglass, Pencil, Pin, PinOff, RefreshCw, Trash2 } from '@/lib/icons';
import { writtenInstant } from '@/lib/memories/lifetimes';
import { rowName } from '@/lib/memories/text-bounds';

export interface MemoryRowProps {
  lng: Language;
  memory: Memory;
  /** The present, in milliseconds: tells a day still ahead from one already passed. */
  nowMs: number;
  /** This row's pin is being written. */
  pinBusy: boolean;
  /** An edit is being written somewhere in the list. */
  editBusy: boolean;
  /** A deletion is being written somewhere in the list. */
  deleteBusy: boolean;
  onTogglePin: (memory: Memory) => void;
  onEdit: (memory: Memory) => void;
  onDelete: (memory: Memory) => void;
  /** Words a search found the row by, marked where its text, nuance or topic shows them. */
  search?: string;
}

const STAMP: Intl.DateTimeFormatOptions = {
  year: 'numeric',
  month: 'short',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
};
const DAY: Intl.DateTimeFormatOptions = { dateStyle: 'medium' };

function detailTone(pinned: boolean | undefined): string {
  return pinned ? 'text-foreground' : 'text-muted-foreground';
}

/** The day a passing fact fades, or that it does so at the next nightly pass. */
function FadeDay({ fadesAt, nowMs, lng }: { fadesAt: string; nowMs: number; lng: Language }) {
  const { t } = useTranslation(lng);
  const due = new Date(fadesAt).getTime() <= nowMs;
  return (
    <span className="flex items-center gap-1 text-xs" title={t('memories.fades_tooltip')}>
      <Hourglass className="h-3 w-3" aria-hidden="true" />
      {due
        ? t('memories.fades_next_pass')
        : t('memories.fades_on', { date: writtenInstant(fadesAt, lng, DAY) })}
    </span>
  );
}

/** When the memory was created: the one detail a directive's row keeps. */
function CreatedAt({ lng, createdAt }: { lng: Language; createdAt: string }) {
  const { t } = useTranslation(lng);
  return (
    <span className="text-xs flex items-center gap-1" title={t('memories.created_at')}>
      <Clock className="h-3 w-3" aria-hidden="true" />
      {writtenInstant(createdAt, lng, STAMP)}
    </span>
  );
}

/**
 * Metadata, ONE line worth reading: created date, recalls, importance, and for a
 * passing fact the day it fades.
 */
function Details({ lng, memory, nowMs }: Pick<MemoryRowProps, 'lng' | 'memory' | 'nowMs'>) {
  const { t } = useTranslation(lng);
  return (
    <div
      className={'flex flex-wrap items-center gap-x-2 gap-y-0.5 mt-1 ' + detailTone(memory.pinned)}
    >
      {memory.created_at && <CreatedAt lng={lng} createdAt={memory.created_at} />}
      {typeof memory.usage_count === 'number' && memory.usage_count > 0 && (
        <span className="text-xs flex items-center gap-1" title={t('memories.usage_count')}>
          <RefreshCw className="h-3 w-3" aria-hidden="true" />
          {memory.usage_count}×
        </span>
      )}
      {typeof memory.importance === 'number' && (
        <span className="text-xs" title={t('memories.field_importance')}>
          ★ {(memory.importance * 100).toFixed(0)}%
        </span>
      )}
      {memory.fades_at && <FadeDay fadesAt={memory.fades_at} nowMs={nowMs} lng={lng} />}
    </div>
  );
}

export function MemoryRow({
  lng,
  memory,
  nowMs,
  pinBusy,
  editBusy,
  deleteBusy,
  onTogglePin,
  onEdit,
  onDelete,
  search = '',
}: MemoryRowProps) {
  const { t } = useTranslation(lng);
  const directive = memory.category === 'procedural';
  const pin: RowAction = {
    key: 'pin',
    label: memory.pinned ? t('memories.unpin') : t('memories.pin'),
    icon: memory.pinned ? Pin : PinOff,
    loading: pinBusy,
    iconClassName: memory.pinned ? 'text-primary hover:text-primary' : undefined,
    onSelect: () => onTogglePin(memory),
  };
  const actions: RowAction[] = [
    // A directive is always pinned: there is no pin to offer on its row.
    ...(directive ? [] : [pin]),
    {
      key: 'edit',
      label: t('memories.edit'),
      icon: Pencil,
      disabled: editBusy,
      onSelect: () => onEdit(memory),
    },
    {
      key: 'delete',
      label: t('memories.delete'),
      icon: Trash2,
      tone: 'destructive',
      loading: deleteBusy,
      onSelect: () => onDelete(memory),
    },
  ];

  return (
    <div
      // Keyed for the keyboard: a row whose lifetime changes leaves its part, and the
      // focus its control held follows it, or stays at its place (`useFocusKeeper`).
      {...focusKeyProps('memory', memory.id)}
      // A pinned memory wears the theme tint (owner request 2026-08-05) — the
      // peer-bubble pair, solid enough against the plain bg-card of its neighbours.
      className={
        memory.pinned
          ? 'flex items-start gap-3 rounded-lg border p-3 bg-primary/10 border-primary/25'
          : 'flex items-start gap-3 rounded-lg border p-3 bg-card'
      }
    >
      {!directive && (
        <div className="flex shrink-0 items-center self-center sm:self-start">
          <span
            className="text-lg"
            title={`${t('memories.field_emotional_weight')}: ${memory.emotional_weight}`}
          >
            {getEmotionalEmoji(memory.emotional_weight)}
          </span>
        </div>
      )}

      <div className="flex-1 min-w-0">
        {/* The pin sits IN FRONT of the content, on the emoji's line (owner request
            2026-08-05) — inline, so wrapped text flows under it instead of opening a
            gutter. Every size: the ⋮ menu hides the pin BUTTON on phones, and on sm+
            the tinted action alone was a state easy to miss. */}
        <p className="text-sm">
          {memory.pinned && (
            <Pin
              className="mr-1 inline-block h-3.5 w-3.5 align-text-bottom text-primary"
              aria-hidden="true"
            />
          )}
          <MarkedText text={memory.content} query={search} everyWord />
        </p>
        {directive ? (
          // A rule is its text: neither a nuance, a topic, a weight nor an importance.
          memory.created_at && (
            <div className={'mt-1 ' + detailTone(memory.pinned)}>
              <CreatedAt lng={lng} createdAt={memory.created_at} />
            </div>
          )
        ) : (
          <>
            {memory.usage_nuance && (
              <p className={'text-xs mt-1 italic ' + detailTone(memory.pinned)}>
                <MarkedText text={memory.usage_nuance} query={search} everyWord />
              </p>
            )}
            {memory.trigger_topic && (
              <div className="mt-1">
                {/* Theme-coloured, not grey: an active trigger topic is not an inactive
                    element (owner rule 2026-08-05). */}
                <Badge variant="default" className="text-xs">
                  <MarkedText text={memory.trigger_topic} query={search} everyWord />
                </Badge>
              </div>
            )}
            <Details lng={lng} memory={memory} nowMs={nowMs} />
          </>
        )}
      </div>

      <RowActions
        menuLabel={t('common.actions_for', { name: rowName(memory.content) })}
        actions={actions}
      />
    </div>
  );
}
