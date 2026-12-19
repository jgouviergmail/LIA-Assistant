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

import { useId, useRef, useState, type ReactNode } from 'react';
import {
  AlertTriangle,
  Check,
  CircleSlash,
  Clock,
  Hand,
  ListChecks,
  ListOrdered,
  Mail,
  ShieldAlert,
  Wrench,
  X,
} from '@/lib/icons';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import { HitlTakeoverBody } from '@/components/chat/HitlTakeoverBody';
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
  StandingOffer,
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

/** The draft type whose card is a page handed to the person (ADR-403): a pause, not a draft. */
const TAKEOVER_DRAFT = 'browser_takeover';

const KIND_ICONS = {
  tool_confirmation: Wrench,
  draft_critique: Mail,
  destructive_confirm: AlertTriangle,
  for_each_confirmation: ListChecks,
  entity_disambiguation: ListOrdered,
  // Not a kind of interrupt: the face of a draft card whose page the person takes.
  [TAKEOVER_DRAFT]: Hand,
} as const;

function isTakeover(payload: NormalizedHitlPayload): boolean {
  return payload.kind === 'draft_critique' && payload.draftType === TAKEOVER_DRAFT;
}

/** What the card shows itself as: its kind, or a page handed to the person. */
function faceOf(payload: NormalizedHitlPayload): keyof typeof KIND_ICONS {
  return isTakeover(payload) ? TAKEOVER_DRAFT : payload.kind;
}

/** The card's title: its kind's, or what the site needs when its page was handed over. */
function cardTitle(payload: NormalizedHitlPayload, t: TFunction): string {
  if (!isTakeover(payload)) return t(`chat.hitl.title.${payload.kind}`);
  const site = payload.draftContent?.site;
  return t('chat.browser_takeover.title', { site: typeof site === 'string' ? site : '' });
}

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
function CardBody({
  payload,
  answered,
  onAction,
}: {
  payload: NormalizedHitlPayload;
  /** The card awaits no more: an answer is on its way, or was given. */
  answered: boolean;
  onAction: HitlActionCardProps['onAction'];
}) {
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
  if (isTakeover(payload)) {
    return (
      <HitlTakeoverBody
        content={payload.draftContent ?? {}}
        answered={answered}
        onAction={onAction}
      />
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
  onStandingToggle,
  takeFocus = null,
}: {
  payload: NormalizedHitlPayload;
  submitting: boolean;
  onAction: HitlActionCardProps['onAction'];
  /** Present when the card supports inline edit — 'edit' toggles the form. */
  onEditToggle?: () => void;
  /** Present when the card offers « stop asking » (ADR-418) — its button opens what it grants. */
  onStandingToggle?: () => void;
  /** Drawn back in place of a panel: the keyboard returns to the button that opened it. */
  takeFocus?: 'edit' | 'confirm_always' | null;
}) {
  const { t } = useTranslation();
  const edit = useRef<HTMLButtonElement>(null);
  const standing = useRef<HTMLButtonElement>(null);
  useArrivalFocus(edit, takeFocus === 'edit');
  useArrivalFocus(standing, takeFocus === 'confirm_always');
  // The answer on its way says so on the button it was given with; the others refuse
  // meanwhile, focusable: `disabled` would blur the pressed one.
  const answer = usePressedButton<string>(submitting);
  return (
    <>
      {payload.actions.map(option => {
        const label = t(`chat.hitl.actions.${option.label}`);
        const toggle =
          option.action === 'edit'
            ? onEditToggle
            : option.action === 'confirm_always'
              ? onStandingToggle
              : undefined;
        return (
          <Button
            key={option.action}
            ref={
              option.action === 'edit'
                ? edit
                : option.action === 'confirm_always'
                  ? standing
                  : undefined
            }
            type="button"
            size="sm"
            variant={BUTTON_VARIANTS[option.style]}
            {...answer(option.action, () => (toggle ? toggle() : onAction(option.action, label)))}
          >
            {label}
          </Button>
        );
      })}
    </>
  );
}

/**
 * The second step of « Confirm and stop asking » (ADR-418): what LIA will no longer ask
 * about — the act and every target, as the server read them — and that the person stays
 * responsible, before the click that confirms this draft AND grants it. Escape or « Back »
 * returns to the buttons.
 */
function StandingOfferPanel({
  offer,
  submitting,
  onConfirm,
  onBack,
}: {
  offer: StandingOffer;
  submitting: boolean;
  onConfirm: (label: string) => void;
  onBack: () => void;
}) {
  const { t } = useTranslation();
  const confirm = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  useArrivalFocus(confirm, true);
  const confirmLabel = t('chat.hitl.standing.confirm');
  return (
    <div
      role="group"
      aria-labelledby={titleId}
      className="mt-1 w-full space-y-2 rounded-lg border border-border bg-background/80 px-3 py-2 text-xs"
      onKeyDown={e => {
        if (e.key === 'Escape' && !submitting) onBack();
      }}
    >
      <p id={titleId} className="font-medium text-foreground">
        {t('chat.hitl.standing.title')}
      </p>
      <p className="text-foreground">{t(`settings.act_authorizations.acts.${offer.act}`)}</p>
      <ul className="list-disc space-y-0.5 pl-5 text-foreground">
        {offer.targets.map(target => (
          <li key={`${target.kind}:${target.key}`} className="break-words">
            {target.kind === 'own' ? t('settings.act_authorizations.own_space') : target.key}
          </li>
        ))}
      </ul>
      <p className="text-muted-foreground">{t('chat.hitl.standing.responsible')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          ref={confirm}
          type="button"
          size="sm"
          isLoading={submitting}
          aria-disabled={submitting || undefined}
          onClick={() => {
            if (!submitting) onConfirm(confirmLabel);
          }}
        >
          {confirmLabel}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          aria-disabled={submitting || undefined}
          onClick={() => {
            if (!submitting) onBack();
          }}
        >
          {t('chat.hitl.standing.back')}
        </Button>
      </div>
    </div>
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

/** A panel a draft card's button opens in place of the buttons. */
type CardPanel = 'edit' | 'confirm_always';

/**
 * The buttons, or the panel one of them opened: the inline edit (P1-V2) or « stop asking »
 * (ADR-418). The panel is keyed by the card's message id: a re-presented draft (new
 * interrupt, last-wins) leaves it — derived state, no effect needed. A panel the person
 * closes (sent or cancelled) hands the keyboard back to the button that opened it, never on
 * a later card.
 */
function CardControls({
  payload,
  submitting,
  onAction,
}: {
  payload: NormalizedHitlPayload;
  submitting: boolean;
  onAction: HitlActionCardProps['onAction'];
}) {
  const [open, setOpen] = useState<{ messageId: string | null; panel: CardPanel } | null>(null);
  const [backFrom, setBackFrom] = useState<{ messageId: string | null; panel: CardPanel } | null>(
    null
  );
  const draft = payload.kind === 'draft_critique';
  const canEdit = draft && payload.actions.some(a => a.action === 'edit');
  const offer = draft ? payload.standingOffer : undefined;
  const panel = open?.messageId === payload.messageId ? open.panel : null;
  const opener = (which: CardPanel) => () =>
    setOpen({ messageId: payload.messageId, panel: which });
  const close = (which: CardPanel) => {
    setBackFrom({ messageId: payload.messageId, panel: which });
    setOpen(null);
  };

  if (panel === 'edit' && canEdit) {
    return (
      <DraftEditForm
        submitting={submitting}
        onSubmit={instructions => {
          close('edit');
          // The instructions double as the visible user message —
          // parity with the natural-language critique path.
          onAction('edit', instructions, instructions);
        }}
        onCancel={() => close('edit')}
      />
    );
  }
  if (panel === 'confirm_always' && offer) {
    return (
      <StandingOfferPanel
        offer={offer}
        submitting={submitting}
        onConfirm={label => onAction('confirm_always', label)}
        onBack={() => close('confirm_always')}
      />
    );
  }
  return (
    <ActionButtons
      payload={payload}
      submitting={submitting}
      onAction={onAction}
      onEditToggle={canEdit ? opener('edit') : undefined}
      onStandingToggle={offer ? opener('confirm_always') : undefined}
      takeFocus={backFrom?.messageId === payload.messageId ? backFrom.panel : null}
    />
  );
}

export function HitlActionCard({ hitl, onAction }: HitlActionCardProps) {
  const { t } = useTranslation();
  const { status, payload } = hitl;

  if (status === 'none' || !payload) return null;

  const Icon = KIND_ICONS[faceOf(payload)];
  const title = cardTitle(payload, t);
  const tone = toneFor(payload.severity);
  const showButtons = status === 'awaiting' || status === 'submitting';

  return (
    <CardSection label={title} actionPriority={showButtons} toneClassName={tone.section}>
      <div className="flex items-start gap-3">
        <div
          className={cn('flex h-8 w-8 shrink-0 items-center justify-center rounded-lg', tone.icon)}
        >
          <Icon className="h-4 w-4" aria-hidden="true" />
        </div>

        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-foreground">{title}</p>

          <CardBody payload={payload} answered={status !== 'awaiting'} onAction={onAction} />

          <div className="mt-3 flex flex-wrap items-center gap-2">
            {showButtons && payload.options && (
              <ChoiceOptions
                options={payload.options}
                submitting={status === 'submitting'}
                onAction={onAction}
              />
            )}
            {showButtons && (
              <CardControls
                payload={payload}
                submitting={status === 'submitting'}
                onAction={onAction}
              />
            )}
            <ResolutionBadge hitl={hitl} />
          </div>
        </div>
      </div>
    </CardSection>
  );
}
