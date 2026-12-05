'use client';

/**
 * A model conversation as it was sent or written: each message's role, its words, the
 * tools it called, its reasoning and why the provider stopped. A message folds to one
 * line (role, first words, size) so a long input reads as an index; the last one, the
 * question or the newest result, opens on arrival. Inert text only: never markup.
 */
import { useState, type ReactNode } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Bot, ChevronRight, Settings2, User, Wrench, type LucideIcon } from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import {
  isFactRecord,
  markerOf,
  type FactRecord,
  type FactValue,
  type Marker,
  type MessageFact,
} from './facts';
import { formatCount } from './format';
import {
  InlineValue,
  MarkerNote,
  TextBlock,
  fieldLabel,
  observationKey as key,
} from './FactValues';

export type RenderFacts = (facts: FactRecord) => ReactNode;

const ROLE_ICONS: Record<string, LucideIcon> = {
  system: Settings2,
  human: User,
  ai: Bot,
  tool: Wrench,
};
/** Provider stop reasons that mean the answer was cut at its output budget. */
const CUT_ANSWER = new Set(['length', 'max_tokens', 'MAX_TOKENS']);
const PREVIEW = 140;

interface Parts {
  texts: FactValue[];
  reasoning: FactValue[];
  kinds: string[];
  /** Losses the copy declared in place of content (blocks left out, unreadable). */
  losses: Marker[];
}

/** A loss marker other than a cut text, which reads as the text it keeps. */
function lossOf(value: FactValue | undefined): Marker | null {
  const marker = markerOf(value);
  return marker && marker.kind !== 'cut' ? marker : null;
}

/** One content block in its place: a loss, a text, a reasoning, or the kind of anything else. */
function addBlock(parts: Parts, block: FactValue): void {
  const loss = lossOf(block);
  if (loss) {
    parts.losses.push(loss);
    return;
  }
  // A plain string or a cut text reads as text.
  if (!isFactRecord(block) || markerOf(block)) {
    parts.texts.push(block);
    return;
  }
  if (block.type !== 'text' && block.type !== 'reasoning') {
    parts.kinds.push(typeof block.type === 'string' ? block.type : '?');
    return;
  }
  const words = block.text;
  if (words === null || words === undefined) return;
  (block.type === 'text' ? parts.texts : parts.reasoning).push(words);
}

/** A message's content: its texts, its reasoning blocks and the kinds of anything else. */
function partsOf(content: FactValue): Parts {
  const parts: Parts = { texts: [], reasoning: [], kinds: [], losses: [] };
  const whole = lossOf(content);
  if (whole) parts.losses.push(whole);
  else if (Array.isArray(content)) for (const block of content) addBlock(parts, block);
  else if (content !== null && content !== '') parts.texts.push(content);
  return parts;
}

function preview(value: FactValue | undefined): string {
  const marker = markerOf(value);
  const text = marker?.kind === 'cut' ? marker.head : typeof value === 'string' ? value : '';
  const line = text.replace(/\s+/g, ' ').trim();
  return line.length > PREVIEW ? `${line.slice(0, PREVIEW)}…` : line;
}

function length(value: FactValue): number {
  const marker = markerOf(value);
  if (marker?.kind === 'cut') return marker.head.length + marker.omitted + marker.tail.length;
  return typeof value === 'string' ? value.length : 0;
}

function ToolCalls({ calls, renderFacts }: { calls: FactValue; renderFacts: RenderFacts }) {
  const { t } = useTranslation();
  const whole = lossOf(calls);
  if (!Array.isArray(calls) && !whole) return null;
  return (
    <div className="space-y-1.5">
      <p className="text-xs font-medium text-muted-foreground">{fieldLabel(t, 'tool_calls')}</p>
      {whole && (
        <p className="text-xs">
          <MarkerNote marker={whole} />
        </p>
      )}
      {Array.isArray(calls) && (
        <ol className="space-y-1.5">
          {calls.map((call, index) => {
            // Calls left out by the copy are counted in place, never drawn as a call.
            const loss = lossOf(call);
            return (
              <li key={index} className="rounded-lg border bg-card px-2.5 py-2">
                {loss ? (
                  <span className="text-xs">
                    <MarkerNote marker={loss} />
                  </span>
                ) : isFactRecord(call) ? (
                  <>
                    <p className="mb-1 flex flex-wrap items-baseline gap-x-2 text-xs">
                      <Wrench className="h-3.5 w-3.5 self-center text-primary" aria-hidden="true" />
                      <code className="font-mono font-semibold [overflow-wrap:anywhere]">
                        {typeof call.name === 'string' ? call.name : '?'}
                      </code>
                      {typeof call.id === 'string' && (
                        <code className="font-mono text-px-10 text-muted-foreground [overflow-wrap:anywhere]">
                          {call.id}
                        </code>
                      )}
                    </p>
                    {isFactRecord(call.args) ? (
                      renderFacts(call.args)
                    ) : (
                      <InlineValue name="args" value={call.args ?? null} />
                    )}
                  </>
                ) : (
                  <InlineValue name="" value={call} />
                )}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

/** What a message card reads: its parts, its calls, its other fields, its size and stop. */
interface MessageView {
  role: string;
  parts: Parts;
  calls: FactValue | undefined;
  others: FactRecord;
  size: number;
  cutAnswer: boolean;
}

function messageView(message: MessageFact): MessageView {
  const { role, content, tool_calls: calls, reasoning, finish_reason: finish, ...rest } = message;
  const parts = partsOf(content);
  if (reasoning !== undefined && reasoning !== null) parts.reasoning.push(reasoning);
  return {
    role,
    parts,
    calls,
    // The stop reason stays among the fields too: « end_turn » is a fact, not only a badge.
    others: finish === undefined ? rest : { ...rest, finish_reason: finish },
    size: parts.texts.reduce<number>((total, text) => total + length(text), 0),
    cutAnswer: typeof finish === 'string' && CUT_ANSWER.has(finish),
  };
}

/** A folded message's index line: its first words, else how many tools it called. */
function foldedLine(view: MessageView, t: TFunction, lng: string): string {
  const words = preview(view.parts.texts[0]);
  if (words) return words;
  const calls = Array.isArray(view.calls) ? view.calls.length : 0;
  return calls
    ? t(key + 'markers.toolCalls', { count: calls, formatted: formatCount(calls, lng) })
    : '';
}

function MessageSummary({ view, open }: { view: MessageView; open: boolean }) {
  const { t, i18n } = useTranslation();
  const Icon = ROLE_ICONS[view.role] ?? Bot;
  return (
    <summary className="flex min-h-9 cursor-pointer list-none items-center gap-2 rounded-lg px-2.5 py-1 text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
      <ChevronRight
        className="h-3.5 w-3.5 shrink-0 text-primary transition-transform group-open/message:rotate-90"
        aria-hidden="true"
      />
      <span className="inline-flex shrink-0 items-center gap-1 font-semibold text-primary">
        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
        {t(key + 'roles.' + view.role, { defaultValue: view.role })}
      </span>
      {/* Folded, a message is indexed by its first words; open, its body says them. */}
      <span className="min-w-0 flex-1 truncate text-muted-foreground">
        {!open && foldedLine(view, t, i18n.language)}
      </span>
      {view.cutAnswer && (
        <Badge variant="warning" size="sm">
          {t(key + 'cutAnswer')}
        </Badge>
      )}
      {view.size > 0 && (
        <span className="shrink-0 text-px-10 text-muted-foreground tabular-nums">
          {t(key + 'markers.characters', {
            count: view.size,
            formatted: formatCount(view.size, i18n.language),
          })}
        </span>
      )}
    </summary>
  );
}

function MessageBody({ view, renderFacts }: { view: MessageView; renderFacts: RenderFacts }) {
  const { t } = useTranslation();
  const { parts } = view;
  const roleLabel = t(key + 'roles.' + view.role, { defaultValue: view.role });
  return (
    <div className="space-y-2.5 border-t px-2.5 py-2">
      {parts.texts.map((text, index) => (
        <TextBlock key={index} value={text} label={roleLabel} showLength={false} />
      ))}
      {parts.reasoning.map((text, index) => (
        <div key={index} className="space-y-1">
          <p className="text-xs font-medium text-muted-foreground">{t(key + 'reasoning')}</p>
          <TextBlock value={text} label={t(key + 'reasoning')} />
        </div>
      ))}
      {parts.kinds.length > 0 && (
        <p className="flex flex-wrap gap-1 text-px-11">
          {parts.kinds.map((kind, index) => (
            <code key={index} className="rounded-md border bg-muted/40 px-1.5 font-mono">
              {kind}
            </code>
          ))}
        </p>
      )}
      {parts.losses.map((loss, index) => (
        <p key={index} className="text-xs">
          <MarkerNote marker={loss} />
        </p>
      ))}
      {view.calls !== undefined && <ToolCalls calls={view.calls} renderFacts={renderFacts} />}
      {Object.keys(view.others).length > 0 && renderFacts(view.others)}
    </div>
  );
}

function MessageCard({
  message,
  open: initiallyOpen,
  renderFacts,
}: {
  message: MessageFact;
  open: boolean;
  renderFacts: RenderFacts;
}) {
  const [open, setOpen] = useState(initiallyOpen);
  const view = messageView(message);
  return (
    <li className="min-w-0 rounded-lg border bg-background">
      <details
        open={open}
        onToggle={event => setOpen(event.currentTarget.open)}
        className="group/message"
      >
        <MessageSummary view={view} open={open} />
        {open && <MessageBody view={view} renderFacts={renderFacts} />}
      </details>
    </li>
  );
}

export function MessageThread({
  messages,
  omitted,
  renderFacts,
}: {
  messages: readonly MessageFact[];
  omitted: number;
  renderFacts: RenderFacts;
}) {
  return (
    <ol className="space-y-1.5">
      {messages.map((message, index) => (
        <MessageCard
          key={index}
          message={message}
          open={index === messages.length - 1}
          renderFacts={renderFacts}
        />
      ))}
      {omitted > 0 && (
        <li className="text-xs">
          <MarkerNote marker={{ kind: 'omitted', count: omitted }} />
        </li>
      )}
    </ol>
  );
}
