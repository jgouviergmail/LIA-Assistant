'use client';

/**
 * HitlActionCard — one-click approval card (Lot 1 P1-V1).
 *
 * Renders the pending HITL interrupt as an actionable card above the chat
 * input: backend-driven buttons (wire action ids pass through verbatim — the
 * server canonicalizes aliases), per-kind content preview, and the full
 * lifecycle (awaiting → submitting → resolved / expired). The card is a
 * progressive enhancement: the typed/voice reply channel stays fully
 * functional next to it, and answering by text resolves the card via_text.
 *
 * Kinds rendered: tool_confirmation, draft_critique, destructive_confirm,
 * for_each_confirmation, and the « which of these? » choice among shown items
 * (entity_disambiguation, ADR-367) whose options are buttons of their own
 * (the normalizer returns null for anything else).
 */

import { useRef, useState, type ReactNode } from 'react';
import {
  AlertTriangle,
  Check,
  CircleSlash,
  Clock,
  ListChecks,
  ListOrdered,
  Mail,
  ShieldAlert,
  Wrench,
  X,
} from '@/lib/icons';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/button';
import { useArrivalFocus } from '@/hooks/useArrivalFocus';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { usePressedButton } from '@/hooks/usePressedButton';
import { cn } from '@/lib/utils';
import type {
  HitlActionOption,
  HitlCardState,
  HitlChoiceOption,
  NormalizedHitlPayload,
} from '@/types/hitl';

export interface HitlActionCardProps {
  hitl: HitlCardState;
  /**
   * Button press: receives the VERBATIM wire action id and the translated
   * label (sent as the user-visible message content). For the draft inline
   * edit (P1-V2) the third argument carries the modification instructions —
   * they double as the visible message, mirroring the natural-language path.
   * A choice's option (ADR-367) sends 'select' with its position as the fourth.
   */
  onAction: (
    wireAction: string,
    labelText: string,
    modificationInstructions?: string,
    selectedIndex?: number
  ) => void;
}

const KIND_ICONS = {
  tool_confirmation: Wrench,
  draft_critique: Mail,
  destructive_confirm: AlertTriangle,
  for_each_confirmation: ListChecks,
  entity_disambiguation: ListOrdered,
} as const;

const BUTTON_VARIANTS: Record<
  HitlActionOption['style'],
  'default' | 'outline' | 'destructive' | 'ghost'
> = {
  primary: 'default',
  secondary: 'outline',
  destructive: 'destructive',
  ghost: 'ghost',
};

/** Compact key/value preview of tool arguments (strings/numbers only). */
function ToolArgsPreview({ args }: { args: Record<string, unknown> }) {
  const entries = Object.entries(args)
    .filter(([, v]) => typeof v === 'string' || typeof v === 'number')
    .slice(0, 4);
  if (entries.length === 0) return null;
  return (
    <dl className="mt-2 space-y-1">
      {entries.map(([key, value]) => (
        <div key={key} className="flex gap-2 text-xs">
          <dt className="shrink-0 font-medium text-muted-foreground">{key}</dt>
          <dd className="truncate text-foreground">{String(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Typed preview of a draft (email fields first, generic fallback). */
/** The egress question (ADR-298): the hosts nobody permitted yet, what the
 * run may reach already, the stated purpose and a COUNT of the data the run
 * would carry — never the code. */
function EgressPreview({ content }: { content: Record<string, unknown> }) {
  const { t } = useTranslation();
  const unknown = Array.isArray(content.hosts_unknown)
    ? content.hosts_unknown.filter((h): h is string => typeof h === 'string')
    : [];
  const hosts = Array.isArray(content.hosts)
    ? content.hosts.filter((h): h is string => typeof h === 'string' && !unknown.includes(h))
    : [];
  const purpose = typeof content.purpose === 'string' ? content.purpose : null;
  const summary =
    content.data_summary && typeof content.data_summary === 'object'
      ? (content.data_summary as { counts?: Record<string, number>; available?: boolean })
      : null;
  const counts = Object.entries(summary?.counts ?? {}).filter(([, n]) => typeof n === 'number');
  const available = summary?.available !== false;
  return (
    <dl className="mt-2 space-y-1 text-xs">
      {unknown.length > 0 && (
        <div className="flex gap-2">
          <dt className="shrink-0 font-medium text-muted-foreground">
            {t('chat.hitl.egress.hosts_unknown')}
          </dt>
          <dd className="min-w-0 break-all">{unknown.join(', ')}</dd>
        </div>
      )}
      {hosts.length > 0 && (
        <div className="flex gap-2">
          <dt className="shrink-0 font-medium text-muted-foreground">
            {t('chat.hitl.egress.hosts_known')}
          </dt>
          <dd className="min-w-0 break-all">{hosts.join(', ')}</dd>
        </div>
      )}
      {purpose && (
        <div className="flex gap-2">
          <dt className="shrink-0 font-medium text-muted-foreground">
            {t('chat.hitl.egress.purpose')}
          </dt>
          <dd className="min-w-0">{purpose}</dd>
        </div>
      )}
      <div className="flex gap-2">
        <dt className="shrink-0 font-medium text-muted-foreground">
          {t('chat.hitl.egress.turn_data')}
        </dt>
        <dd className="min-w-0">
          {!available
            ? t('chat.hitl.egress.data_too_large')
            : counts.length === 0
              ? t('chat.hitl.egress.data_none')
              : counts
                  .map(([kind, n]) =>
                    t('chat.hitl.egress.data_count', {
                      count: n,
                      kind: t(`treatments.domains.${kind}`, { defaultValue: kind }),
                    })
                  )
                  .join(', ')}
        </dd>
      </div>
    </dl>
  );
}

/** A skill written elsewhere asks (ADR-327): said above the answers, since
 * allowing WITH the turn's data hands that skill's command the files the
 * person attached. */
function ThirdPartySkillNote() {
  const { t } = useTranslation();
  return (
    <div
      role="note"
      className="mt-2 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-2 text-xs"
    >
      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden />
      <p>{t('chat.hitl.egress.third_party_skill')}</p>
    </div>
  );
}

function DraftPreview({ payload }: { payload: NormalizedHitlPayload }) {
  const { t } = useTranslation();
  const content = payload.draftContent ?? {};
  if (payload.draftType === 'sandbox_egress') {
    return (
      <>
        <EgressPreview content={content} />
        {content.third_party_skill === true && <ThirdPartySkillNote />}
      </>
    );
  }
  const to = typeof content.to === 'string' ? content.to : null;
  const subject = typeof content.subject === 'string' ? content.subject : null;
  const body = typeof content.body === 'string' ? content.body : null;

  return (
    <div className="mt-2 space-y-1 text-xs">
      {to && (
        <div className="flex gap-2">
          <span className="shrink-0 font-medium text-muted-foreground">
            {t('chat.hitl.draft.to')}
          </span>
          <span className="truncate">{to}</span>
        </div>
      )}
      {subject && (
        <div className="flex gap-2">
          <span className="shrink-0 font-medium text-muted-foreground">
            {t('chat.hitl.draft.subject')}
          </span>
          <span className="truncate">{subject}</span>
        </div>
      )}
      {body && <p className="line-clamp-3 whitespace-pre-line text-muted-foreground">{body}</p>}
    </div>
  );
}

function ResolutionBadge({ hitl }: { hitl: HitlCardState }) {
  const { t } = useTranslation();
  if (hitl.status === 'expired') {
    return (
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Clock className="h-3.5 w-3.5" aria-hidden="true" />
        {t('chat.hitl.expired')}
      </p>
    );
  }
  if (hitl.status !== 'resolved') return null;
  const resolution = hitl.resolution ?? 'via_text';
  const Icon = resolution === 'confirmed' ? Check : resolution === 'cancelled' ? X : CircleSlash;
  return (
    <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {t(`chat.hitl.resolved.${resolution}`)}
    </p>
  );
}

/** Severity → container/icon tone classes (single lookup, no ternary chains). */
const TONES = {
  critical: {
    section: 'border-destructive/40 bg-destructive/5',
    icon: 'bg-destructive/15 text-destructive',
  },
  warning: { section: 'border-warning/40 bg-warning/5', icon: 'bg-warning/15 text-warning' },
  default: { section: 'border-primary/30 bg-card/70', icon: 'bg-primary/15 text-primary' },
} as const;

function toneFor(severity: NormalizedHitlPayload['severity']) {
  if (severity === 'critical') return TONES.critical;
  if (severity === 'warning') return TONES.warning;
  return TONES.default;
}

/** Per-kind content body (tool identity / draft fields / scale line). */
function CardBody({ payload }: { payload: NormalizedHitlPayload }) {
  const { t } = useTranslation();

  if (payload.kind === 'tool_confirmation') {
    return (
      <>
        {payload.toolName && (
          <p className="mt-1 truncate text-xs text-muted-foreground">{payload.toolName}</p>
        )}
        {payload.toolArgs && <ToolArgsPreview args={payload.toolArgs} />}
      </>
    );
  }
  if (payload.kind === 'draft_critique') {
    return <DraftPreview payload={payload} />;
  }
  if (payload.kind === 'entity_disambiguation') return null; // The options ARE the body.
  return (
    <p className="mt-1 text-xs text-muted-foreground">
      {typeof payload.affectedCount === 'number' &&
        t('chat.hitl.affected_count', { count: payload.affectedCount })}
      {payload.operationType && <span className="ml-1 font-medium">{payload.operationType}</span>}
    </p>
  );
}

function ActionButtons({
  payload,
  submitting,
  onAction,
  onEditToggle,
  takeFocus = false,
}: {
  payload: NormalizedHitlPayload;
  submitting: boolean;
  onAction: HitlActionCardProps['onAction'];
  /** Present when the card supports inline edit — 'edit' toggles the form. */
  onEditToggle?: () => void;
  /** Drawn back in place of the edit form: the keyboard returns to the button that opened it. */
  takeFocus?: boolean;
}) {
  const { t } = useTranslation();
  const edit = useRef<HTMLButtonElement>(null);
  useArrivalFocus(edit, takeFocus);
  // The answer on its way says so on the button it was given with; the others refuse
  // meanwhile, focusable: `disabled` would blur the pressed one.
  const answer = usePressedButton<string>(submitting);
  return (
    <>
      {payload.actions.map(option => {
        const label = t(`chat.hitl.actions.${option.label}`);
        const isEditToggle = option.action === 'edit' && onEditToggle;
        return (
          <Button
            key={option.action}
            ref={isEditToggle ? edit : undefined}
            type="button"
            size="sm"
            variant={BUTTON_VARIANTS[option.style]}
            {...answer(option.action, () =>
              isEditToggle ? onEditToggle() : onAction(option.action, label)
            )}
          >
            {label}
          </Button>
        );
      })}
    </>
  );
}

/**
 * The options of « which of these? » (ADR-367): one button each, its number
 * and what tells it apart. The visible message a click sends names the
 * POSITION only (« Le numéro 2 »): a label quotes a third party (a sender, a
 * subject), and the person's bubble renders Markdown — a subject must never
 * draw an image there (ADR-316). Busy, an option stays focusable
 * (`aria-disabled` + guard): `disabled` would blur the control the click
 * landed on.
 */
function ChoiceOptions({
  options,
  submitting,
  onAction,
}: {
  options: HitlChoiceOption[];
  submitting: boolean;
  onAction: HitlActionCardProps['onAction'];
}) {
  const { t } = useTranslation();
  return (
    <div
      role="group"
      aria-label={t('chat.hitl.choice.options')}
      className="flex w-full flex-col gap-1.5"
    >
      {options.map(option => {
        const text = `${option.index}. ${option.label}`;
        return (
          <Button
            key={option.index}
            type="button"
            size="sm"
            variant="outline"
            aria-disabled={submitting || undefined}
            className="h-auto min-h-9 w-full justify-start whitespace-normal py-1.5 text-left"
            onClick={() => {
              if (submitting) return;
              const chosen = t('chat.hitl.choice.chosen', { index: option.index });
              onAction('select', chosen, undefined, option.index);
            }}
          >
            <span className="min-w-0 break-words">{text}</span>
          </Button>
        );
      })}
    </div>
  );
}

/**
 * Inline draft edit form (P1-V2): free-text modification instructions routed
 * as a structured 'edit' decision (classifier bypassed). Escape returns to
 * the buttons; submit requires non-blank instructions.
 */
function DraftEditForm({
  submitting,
  onSubmit,
  onCancel,
}: {
  submitting: boolean;
  onSubmit: (instructions: string) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [instructions, setInstructions] = useState('');
  const trimmed = instructions.trim();

  return (
    <div className="mt-1 w-full space-y-2">
      <textarea
        autoFocus
        rows={2}
        value={instructions}
        onChange={e => setInstructions(e.target.value)}
        onKeyDown={e => {
          // Busy, the field keeps the focus: Escape leaves no more than Cancel does.
          if (e.key === 'Escape' && !submitting) onCancel();
        }}
        placeholder={t('chat.hitl.edit.placeholder')}
        aria-label={t('chat.hitl.edit.placeholder')}
        readOnly={submitting}
        className="w-full resize-none rounded-lg border border-border bg-background/80 px-2.5 py-1.5 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      />
      <div className="flex items-center gap-2">
        <Button
          type="button"
          size="sm"
          disabled={!trimmed}
          isLoading={submitting}
          onClick={() => onSubmit(trimmed)}
        >
          {t('chat.hitl.edit.submit')}
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={submitting} onClick={onCancel}>
          {t('chat.hitl.edit.cancel')}
        </Button>
      </div>
    </div>
  );
}

/**
 * The card's region. Its own component so that it leaves the page when the card does: the
 * turn a decision opened ends, the card is cleared with the pressed option, and the keyboard
 * goes on to what follows its place (`useHandOnLeave`, native semantics lot 7), never back to
 * the page.
 */
function CardSection({
  label,
  actionPriority,
  toneClassName,
  children,
}: {
  label: string;
  actionPriority: boolean;
  toneClassName: string;
  children: ReactNode;
}) {
  const region = useRef<HTMLElement>(null);
  useHandOnLeave(region);
  return (
    <section
      ref={region}
      aria-label={label}
      data-application-action-priority={actionPriority}
      className={cn(
        'mx-auto mb-3 w-full max-w-4xl lg:max-w-chat-composer rounded-surface border px-4 py-3 shadow-sm backdrop-blur-sm',
        toneClassName
      )}
    >
      {children}
    </section>
  );
}

export function HitlActionCard({ hitl, onAction }: HitlActionCardProps) {
  const { t } = useTranslation();
  // Edit mode keyed by the card's message id: a re-presented draft (new
  // interrupt, last-wins) automatically leaves edit mode — derived state,
  // no effect needed.
  const [editingForMessageId, setEditingForMessageId] = useState<string | null>(null);
  // The edit form closed by the person (sent or cancelled): the buttons it hid take the keyboard.
  // Keyed by the card's message id, as the edit mode is: a later card never takes it.
  const [backFromEdit, setBackFromEdit] = useState<string | null>(null);
  const { status, payload } = hitl;

  if (status === 'none' || !payload) return null;

  const Icon = KIND_ICONS[payload.kind];
  const tone = toneFor(payload.severity);
  const showButtons = status === 'awaiting' || status === 'submitting';
  const canEdit =
    payload.kind === 'draft_critique' && payload.actions.some(a => a.action === 'edit');
  const editing = editingForMessageId !== null && editingForMessageId === payload.messageId;
  const showEditForm = showButtons && editing && canEdit;
  const setEditing = (on: boolean) => setEditingForMessageId(on ? payload.messageId : null);

  return (
    <CardSection
      label={t(`chat.hitl.title.${payload.kind}`)}
      actionPriority={showButtons}
      toneClassName={tone.section}
    >
      <div className="flex items-start gap-3">
        <div
          className={cn('flex h-8 w-8 shrink-0 items-center justify-center rounded-lg', tone.icon)}
        >
          <Icon className="h-4 w-4" aria-hidden="true" />
        </div>

        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-foreground">
            {t(`chat.hitl.title.${payload.kind}`)}
          </p>

          <CardBody payload={payload} />

          <div className="mt-3 flex flex-wrap items-center gap-2">
            {showButtons && payload.options && (
              <ChoiceOptions
                options={payload.options}
                submitting={status === 'submitting'}
                onAction={onAction}
              />
            )}
            {showButtons && !showEditForm && (
              <ActionButtons
                payload={payload}
                submitting={status === 'submitting'}
                onAction={onAction}
                onEditToggle={canEdit ? () => setEditing(true) : undefined}
                takeFocus={backFromEdit === payload.messageId}
              />
            )}
            {showEditForm && (
              <DraftEditForm
                submitting={status === 'submitting'}
                onSubmit={instructions => {
                  setBackFromEdit(payload.messageId);
                  setEditing(false);
                  // The instructions double as the visible user message —
                  // parity with the natural-language critique path.
                  onAction('edit', instructions, instructions);
                }}
                onCancel={() => {
                  setBackFromEdit(payload.messageId);
                  setEditing(false);
                }}
              />
            )}
            <ResolutionBadge hitl={hitl} />
          </div>
        </div>
      </div>
    </CardSection>
  );
}
