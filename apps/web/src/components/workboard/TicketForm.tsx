'use client';
/**
 * Creating a ticket (ADR-276).
 *
 * A `Dialog`, so the form traps focus and `Esc` closes it. One field carries
 * its own hint because it is not obvious: the DESCRIPTION becomes the
 * instruction LIA follows when the ticket is handed to it. The mode and the
 * follow switch carry their name and nothing under it (owner, 2026-09-09).
 *
 * The contract « Terminé quand… » is written WITH the ticket (lot 29b), so the
 * very first run LIA makes of it is checked: one point per line, the bound it
 * is held to stated under the field and enforced by it (ADR-184). Whether a
 * kept contract closes the ticket is asked only once there are points to keep.
 *
 * The tickets it comes after are chosen HERE too (lot 29), and sent with the
 * creation: set by a second request, a ticket handed to LIA could be taken by
 * the sweep before it was told what it waits for.
 *
 * The LANE is always asked: beside the lane of what is filed nowhere and the
 * reader's own categories, every board has two built-in lanes. Choosing one of
 * those changes who reads the ticket, so the form says it where the choice is
 * made: the holder is the administration — stated as a fact, with no list —,
 * and a line under the lane says its administrators will read the ticket and
 * that its author is told what becomes of it. Neither the mode nor the follow
 * switch is asked there: LIA never runs such a ticket, and its author always
 * follows it. Opened from a lane's « + », the form starts in that lane.
 *
 * The submit button is guarded by a HANDLER, never by `disabled` on the control
 * that holds focus: disabling a focused button blurs it and drops the keyboard
 * user back on `<body>`.
 */
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { CategorySelect } from '@/components/workboard/CategorySelect';
import { ExecutionModeField } from '@/components/workboard/ExecutionModeField';
import { HeldByAdministration, HolderSelect } from '@/components/workboard/HolderSelect';
import { PrioritySelect } from '@/components/workboard/PrioritySelect';
import { OrderPicker } from '@/components/workboard/TicketOrder';
import { Textarea } from '@/components/ui/textarea';
import type { Language } from '@/i18n/settings';
import { creationBody } from '@/lib/workboard/creation';
import type { PeerName } from '@/lib/workboard/display';
import { UNFILED_LANE, isFeedbackLane } from '@/lib/workboard/lanes';
import {
  FEEDBACK_LANES,
  type CategoryOption,
  type ContractLimits,
  type ExecutionMode,
  type LinkedTicket,
  type TicketCreateBody,
} from '@/types/workboard';

export interface TicketFormProps {
  open: boolean;
  lng: Language;
  peers: readonly PeerName[];
  onClose: () => void;
  onCreate: (body: TicketCreateBody) => Promise<{ ok: boolean }>;
  initialDraft?: Pick<TicketCreateBody, 'title' | 'description'>;
  /** The reader's own categories, offered beside the built-in lanes. */
  categories?: readonly CategoryOption[];
  /** The key of the lane the form was opened from; absent for none. */
  initialLane?: string;
  /** The bounds a contract is held to, as the board published them. */
  contractLimits?: ContractLimits | null;
  /** The reader: the order's search offers only tickets of their own board. */
  meId?: string;
  /** How many tickets one may come after, as the board published it. */
  maxAfter?: number | null;
}

/**
 * Where the ticket is filed, and — for a built-in lane — who will read it.
 *
 * The line under the list is said where the choice is made: other people will
 * read this ticket, and its author is told what becomes of it.
 */
function LaneField({
  lane,
  categories,
  onChange,
}: {
  /** The key of the lane chosen. */
  lane: string;
  categories: readonly CategoryOption[];
  onChange: (lane: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="space-y-2">
      <CategorySelect
        id="wb-new-category"
        hideLabel={false}
        label={t('workboard.form.lane')}
        value={lane}
        categories={categories}
        feedbackLanes={FEEDBACK_LANES}
        className="h-10 px-3 text-sm"
        onChange={onChange}
      />
      {isFeedbackLane(lane) && (
        <p role="note" className="text-xs text-muted-foreground">
          {t('workboard.lanes.admins_will_read')}
        </p>
      )}
    </div>
  );
}

/**
 * The contract « Terminé quand… », and what happens once it is kept.
 *
 * The switch that closes the ticket only exists while there is a point to
 * keep: with no contract there is nothing to close it on.
 */
function ContractFields({
  doneWhen,
  closeWhenMet,
  limits,
  onDoneWhen,
  onCloseWhenMet,
}: {
  /** One point per line; empty for none. */
  doneWhen: string;
  closeWhenMet: boolean;
  limits: TicketFormProps['contractLimits'];
  onDoneWhen: (text: string) => void;
  onCloseWhenMet: (close: boolean) => void;
}) {
  const { t } = useTranslation();
  return (
    <>
      <div className="space-y-2">
        <Label htmlFor="wb-new-done-when">{t('workboard.contract.title')}</Label>
        <Textarea
          id="wb-new-done-when"
          rows={3}
          value={doneWhen}
          maxLength={limits?.maxChars}
          aria-describedby="wb-new-done-when-hint"
          onChange={event => onDoneWhen(event.target.value)}
        />
        <p id="wb-new-done-when-hint" className="text-xs text-muted-foreground">
          {limits
            ? t('workboard.contract.hint', { max: limits.maxCriteria })
            : t('workboard.contract.hint_plain')}
        </p>
      </div>

      {doneWhen.trim() && (
        <div className="flex items-center gap-3">
          <Switch
            id="wb-new-close-when-met"
            checked={closeWhenMet}
            onCheckedChange={onCloseWhenMet}
            aria-label={t('workboard.contract.close_when_met')}
          />
          <Label htmlFor="wb-new-close-when-met">{t('workboard.contract.close_when_met')}</Label>
        </div>
      )}
    </>
  );
}

/**
 * Who will hold the ticket: a choice, or the fact a built-in lane decides.
 *
 * In a built-in lane the administration holds it — stated, with no list. What
 * was chosen before is kept by the form, for a ticket that leaves the lane.
 */
function HolderField({
  decidedByLane,
  value,
  peers,
  onChange,
}: {
  /** The lane chosen is a built-in one: there is nothing to choose. */
  decidedByLane: boolean;
  value: string;
  peers: readonly PeerName[];
  onChange: (holder: string) => void;
}) {
  const { t } = useTranslation();
  if (decidedByLane) return <HeldByAdministration />;
  return (
    <div className="space-y-2">
      <HolderSelect
        id="wb-new-assignee"
        hideLabel={false}
        label={t('workboard.form.assignee')}
        value={value}
        peers={peers}
        className="h-10 px-3 text-sm"
        onChange={onChange}
      />
    </div>
  );
}

export function TicketForm({
  open,
  peers,
  onClose,
  onCreate,
  initialDraft,
  categories = [],
  initialLane = UNFILED_LANE,
  contractLimits = null,
  meId,
  maxAfter = null,
}: TicketFormProps) {
  const { t } = useTranslation();
  const [title, setTitle] = useState(initialDraft?.title ?? '');
  const [description, setDescription] = useState(initialDraft?.description ?? '');
  const [doneWhen, setDoneWhen] = useState('');
  const [closeWhenMet, setCloseWhenMet] = useState(false);
  const [after, setAfter] = useState<LinkedTicket[]>([]);
  const [priority, setPriority] = useState('medium');
  const [assignee, setAssignee] = useState('me');
  const [lane, setLane] = useState(initialLane);
  const [dueAt, setDueAt] = useState('');
  const [executionMode, setExecutionMode] = useState<ExecutionMode>('react');
  const [follow, setFollow] = useState(false);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);

  const reset = () => {
    setTitle('');
    setDescription('');
    setDoneWhen('');
    setCloseWhenMet(false);
    setAfter([]);
    setPriority('medium');
    setAssignee('me');
    setLane(initialLane);
    setDueAt('');
    setExecutionMode('react');
    setFollow(false);
  };

  // A built-in lane decides who holds the ticket and that its author follows it.
  const inBuiltInLane = isFeedbackLane(lane);

  const submit = async () => {
    if (!title.trim() || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    // What the body carries, and why, is `creationBody`'s: one rule per test.
    const result = await onCreate(
      creationBody(
        {
          title,
          description,
          doneWhen,
          closeWhenMet,
          after,
          priority,
          assignee,
          lane,
          dueAt,
          executionMode,
          follow,
        },
        peers,
        categories
      )
    );
    inFlight.current = false;
    setBusy(false);
    if (result.ok) reset();
  };

  return (
    <Dialog
      open={open}
      onOpenChange={next => {
        if (!next && !inFlight.current) {
          reset();
          onClose();
        }
      }}
    >
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{t('workboard.form.new_title')}</DialogTitle>
          <DialogDescription>{t('workboard.form.title_hint')}</DialogDescription>
        </DialogHeader>

        <div className="space-y-4" aria-busy={busy}>
          <div className="space-y-2">
            <Label htmlFor="wb-new-title">{t('workboard.form.title')}</Label>
            <Input
              id="wb-new-title"
              value={title}
              onChange={event => setTitle(event.target.value)}
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="wb-new-description">{t('workboard.form.description')}</Label>
            <Textarea
              id="wb-new-description"
              rows={4}
              value={description}
              onChange={event => setDescription(event.target.value)}
            />
            <p className="text-xs text-muted-foreground">{t('workboard.form.description_hint')}</p>
          </div>

          <ContractFields
            doneWhen={doneWhen}
            closeWhenMet={closeWhenMet}
            limits={contractLimits}
            onDoneWhen={setDoneWhen}
            onCloseWhenMet={setCloseWhenMet}
          />

          <LaneField lane={lane} categories={categories} onChange={setLane} />

          <div className="grid gap-3 sm:grid-cols-2">
            {/* The panel's own lists, not copies of them (D81): three surfaces,
                one vocabulary, one set of marks. */}
            <div className="space-y-2">
              <PrioritySelect
                id="wb-new-priority"
                hideLabel={false}
                label={t('workboard.form.priority')}
                value={priority}
                className="h-10 px-3 text-sm"
                onChange={setPriority}
              />
            </div>

            <HolderField
              decidedByLane={inBuiltInLane}
              value={assignee}
              peers={peers}
              onChange={setAssignee}
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="wb-new-due">{t('workboard.form.due_at')}</Label>
              <Input
                id="wb-new-due"
                type="date"
                value={dueAt}
                onChange={event => setDueAt(event.target.value)}
              />
            </div>
            {/* LIA never runs a ticket the administration holds: no mode to choose. */}
            {!inBuiltInLane && (
              <ExecutionModeField
                id="wb-new-mode"
                value={executionMode}
                onChange={setExecutionMode}
              />
            )}
          </div>

          <div className="space-y-2">
            <p className="text-sm font-medium">{t('workboard.order.title')}</p>
            <OrderPicker
              ticketId={null}
              meId={meId}
              chosen={after}
              maxAfter={maxAfter}
              onChange={setAfter}
            />
          </div>

          {/* In a built-in lane its author is always told what becomes of the
              ticket: the note under the lane says so, and a switch that cannot
              be turned off is no question to ask. */}
          {!inBuiltInLane && (
            <div className="flex items-center gap-3">
              <Switch
                id="wb-new-follow"
                checked={follow}
                onCheckedChange={setFollow}
                aria-label={t('workboard.form.follow')}
              />
              <Label htmlFor="wb-new-follow">{t('workboard.form.follow')}</Label>
            </div>
          )}

          <div className="flex justify-end gap-2">
            <Button
              variant="outline"
              onClick={() => {
                if (inFlight.current) return;
                reset();
                onClose();
              }}
            >
              {t('workboard.actions.cancel')}
            </Button>
            {/* `aria-disabled` plus a guard in the handler: `disabled` on a
                focused control blurs it and drops it from the tab order. */}
            <Button aria-disabled={!title.trim() || busy} isLoading={busy} onClick={submit}>
              {t('workboard.actions.create')}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
