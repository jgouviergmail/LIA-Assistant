'use client';

/**
 * Captured facts read as a property sheet. Each short value stands on its label's line
 * (a two-column grid), so a step reads at a glance; a long text, a model conversation, a
 * list or a nested record stands below its own heading, after the short ones. Every loss
 * the server's copy declared (a text cut in its middle, members left out, a masked or
 * unreadable value) is said where it happened, and a real ``null`` reads « — », never
 * « not captured ». Values are inert text: never markup, links or replay instructions.
 */
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronRight } from '@/lib/icons';
import { LeavingButton } from '@/components/ui/leaving-button';
import {
  OMITTED,
  isFactRecord,
  markerOf,
  messagesOf,
  type FactRecord,
  type FactValue,
} from './facts';
import { formatCount } from './format';
import {
  FieldName,
  InlineValue,
  MarkerNote,
  TextBlock,
  fieldLabel,
  observationKey as key,
} from './FactValues';
import { MessageThread } from './MessageThread';

/** Short values per sheet before « show more »; the server bounds every sheet anyway. */
const PAGE = 50;
/** A text longer than this, or on several lines, reads as a block under its heading. */
const INLINE_TEXT = 160;
/** A list of at most this many short scalars reads inline, as tokens. */
const INLINE_ITEMS = 8;
const INLINE_ITEM_TEXT = 48;
/** A nested record or list this small opens on arrival at a sheet's first level. */
const OPEN_FIELDS = 12;

function isScalar(value: FactValue): value is string | number | boolean | null {
  return value === null || typeof value !== 'object';
}

/** Whether a value reads on its label's line rather than below its own heading. */
function isInline(value: FactValue): boolean {
  if (typeof value === 'string') return value.length <= INLINE_TEXT && !value.includes('\n');
  if (isScalar(value)) return true;
  const marker = markerOf(value);
  if (marker) return marker.kind !== 'cut';
  if (Array.isArray(value))
    return (
      value.length <= INLINE_ITEMS &&
      value.every(
        item => isScalar(item) && (typeof item !== 'string' || item.length <= INLINE_ITEM_TEXT)
      )
    );
  return Object.keys(value).length === 0;
}

function Fold({
  label,
  hint,
  defaultOpen,
  children,
}: {
  label: ReactNode;
  hint: string;
  defaultOpen: boolean;
  children: () => ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <details
      open={open}
      onToggle={event => setOpen(event.currentTarget.open)}
      className="group/fold min-w-0"
    >
      <summary className="flex min-h-8 cursor-pointer list-none items-center gap-1.5 rounded-lg text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
        <ChevronRight
          className="h-3.5 w-3.5 shrink-0 text-primary transition-transform group-open/fold:rotate-90"
          aria-hidden="true"
        />
        <span className="[overflow-wrap:anywhere]">{label}</span>
        <span className="font-normal text-muted-foreground tabular-nums">· {hint}</span>
      </summary>
      {open && <div className="mt-1 border-l-2 border-primary/20 pl-3">{children()}</div>}
    </details>
  );
}

function RecordList({ items, depth }: { items: readonly FactValue[]; depth: number }) {
  const { t } = useTranslation();
  return (
    <ol className="space-y-2">
      {items.map((item, index) => {
        const marker = markerOf(item);
        return (
          <li key={index} className="min-w-0 text-xs">
            {marker && marker.kind !== 'cut' ? (
              <MarkerNote marker={marker} />
            ) : isFactRecord(item) && !marker ? (
              <div className="rounded-lg border bg-background px-2.5 py-2">
                <p className="mb-1.5 text-px-11 font-semibold text-muted-foreground tabular-nums">
                  #{index + 1}
                </p>
                <FactList facts={item} depth={depth + 1} />
              </div>
            ) : isInline(item) ? (
              <span className="flex gap-2">
                <span className="text-muted-foreground tabular-nums">{index + 1}.</span>
                <InlineValue name="" value={item} />
              </span>
            ) : (
              <BlockValue
                name={String(index + 1)}
                label={t(key + 'item', { index: index + 1 })}
                value={item}
                depth={depth + 1}
              />
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** A value under its own heading: a text, a conversation, a list or a nested record. */
function BlockValue({
  name,
  label,
  value,
  depth,
}: {
  name: string;
  label: string;
  value: FactValue;
  depth: number;
}) {
  const { t, i18n } = useTranslation();
  const lng = i18n.language;
  const conversation = messagesOf(value);
  // The heading shows a key nobody labelled as code; the accessible names keep the text.
  const title = <FieldName name={name} />;
  if (conversation)
    return (
      <Fold
        label={title}
        hint={t(key + 'markers.messages', {
          count: conversation.messages.length,
          formatted: formatCount(conversation.messages.length, lng),
        })}
        defaultOpen
      >
        {() => (
          <MessageThread
            messages={conversation.messages}
            omitted={conversation.omitted}
            renderFacts={facts => <FactList facts={facts} depth={depth + 1} />}
          />
        )}
      </Fold>
    );
  if (typeof value === 'string' || markerOf(value)?.kind === 'cut')
    return (
      <div className="min-w-0 space-y-1">
        <p className="text-xs font-medium text-muted-foreground [overflow-wrap:anywhere]">
          {title}
        </p>
        <TextBlock value={value} label={label} />
      </div>
    );
  if (Array.isArray(value))
    return (
      <Fold
        label={title}
        hint={t(key + 'markers.items', {
          count: value.length,
          formatted: formatCount(value.length, lng),
        })}
        defaultOpen={depth === 0 && value.length <= OPEN_FIELDS}
      >
        {() => <RecordList items={value} depth={depth} />}
      </Fold>
    );
  if (isFactRecord(value)) {
    const size = Object.keys(value).filter(field => field !== OMITTED).length;
    return (
      <Fold
        label={title}
        hint={t(key + 'markers.fields', { count: size, formatted: formatCount(size, lng) })}
        defaultOpen={depth === 0 && size <= OPEN_FIELDS}
      >
        {() => <FactList facts={value} depth={depth + 1} />}
      </Fold>
    );
  }
  return <InlineValue name={name} value={value} />;
}

/** One sheet of facts: the short values first, each on its label's line, then the blocks. */
export function FactList({ facts, depth = 0 }: { facts: FactRecord; depth?: number }) {
  const { t, i18n } = useTranslation();
  const [limit, setLimit] = useState(PAGE);
  const entries = Object.entries(facts).filter(([name]) => name !== OMITTED);
  const inline = entries.filter(([, value]) => isInline(value));
  const blocks = entries.filter(([, value]) => !isInline(value));
  const left = facts[OMITTED];
  return (
    <div className="min-w-0 space-y-3">
      {inline.length > 0 && (
        <dl className="grid grid-cols-[minmax(6rem,40%)_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-xs leading-snug">
          {inline.slice(0, limit).map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted-foreground [overflow-wrap:anywhere]" title={name}>
                <FieldName name={name} />
              </dt>
              <dd className="min-w-0 [overflow-wrap:anywhere]">
                <InlineValue name={name} value={value} />
              </dd>
            </div>
          ))}
        </dl>
      )}
      {inline.length > limit && (
        <LeavingButton
          variant="outline"
          size="sm"
          className="w-full"
          onClick={() => setLimit(value => value + PAGE)}
        >
          {t(key + 'overview.moreFacts', {
            count: inline.length - limit,
            formatted: formatCount(inline.length - limit, i18n.language),
          })}
        </LeavingButton>
      )}
      {blocks.map(([name, value]) => (
        <BlockValue
          key={name}
          name={name}
          label={fieldLabel(t, name)}
          value={value}
          depth={depth}
        />
      ))}
      {typeof left === 'number' && left > 0 && (
        <p className="text-xs">
          <MarkerNote marker={{ kind: 'omitted', count: left }} />
        </p>
      )}
    </div>
  );
}
