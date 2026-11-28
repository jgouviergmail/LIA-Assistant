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
 * The category is asked only of a reader who HAS categories: a board with no
 * lane has nothing to file a ticket under, and a list holding « no category »
 * alone would be a question with one answer. Opened from a lane's « + », the
 * form starts in that lane.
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
import { HolderSelect } from '@/components/workboard/HolderSelect';
import { PrioritySelect } from '@/components/workboard/PrioritySelect';
import { OrderPicker } from '@/components/workboard/TicketOrder';
import { Textarea } from '@/components/ui/textarea';
import type { Language } from '@/i18n/settings';
import { dueAtFromInput } from '@/lib/workboard/dates';
import type { PeerName } from '@/lib/workboard/display';
import type {
  CategoryOption,
  ContractLimits,
  ExecutionMode,
  LinkedTicket,
  TicketCreateBody,
} from '@/types/workboard';

export interface TicketFormProps {
  open: boolean;
  lng: Language;
  peers: readonly PeerName[];
  onClose: () => void;
  onCreate: (body: TicketCreateBody) => Promise<{ ok: boolean }>;
  initialDraft?: Pick<TicketCreateBody, 'title' | 'description'>;
  /** The reader's own categories; empty or absent, the form asks for none. */
  categories?: readonly CategoryOption[];
  /** The lane the form was opened from; null or absent for none. */
  initialCategoryId?: string | null;
  /** The bounds a contract is held to, as the board published them. */
  contractLimits?: ContractLimits | null;
  /** The reader: the order's search offers only tickets of their own board. */
  meId?: string;
  /** How many tickets one may come after, as the board published it. */
  maxAfter?: number | null;
}

export function TicketForm({
  open,
  peers,
  onClose,
  onCreate,
  initialDraft,
  categories = [],
  initialCategoryId = null,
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
  const [categoryId, setCategoryId] = useState<string | null>(initialCategoryId);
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
    setCategoryId(initialCategoryId);
    setDueAt('');
    setExecutionMode('react');
    setFollow(false);
  };

  const submit = async () => {
    if (!title.trim() || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    const peer = peers.find(connection => connection.peer_id === assignee);
    const contract = doneWhen.trim();
    const result = await onCreate({
      title: title.trim(),
      description: description.trim() || null,
      // No points, no contract: nothing is sent, and the choice to close a
      // kept one goes with it.
      ...(contract ? { done_when: contract, close_when_met: closeWhenMet } : {}),
      // Sent with the creation, never after it: the ticket is born held back.
      ...(after.length > 0 ? { after: after.map(ticket => ticket.id) } : {}),
      priority,
      // `me` and `lia` are keywords; anything else is a connected peer's id.
      ...(peer ? { assignee_user_id: peer.peer_id } : { assignee: assignee as 'me' | 'lia' }),
      // Only a category the reader still has: one deleted while the form was
      // open is not sent, and the ticket is created unfiled.
      ...(categoryId !== null && categories.some(row => row.id === categoryId)
        ? { category_id: categoryId }
        : {}),
      due_at: dueAtFromInput(dueAt),
      execution_mode: executionMode,
      follow,
    });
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

          <div className="space-y-2">
            <Label htmlFor="wb-new-done-when">{t('workboard.contract.title')}</Label>
            <Textarea
              id="wb-new-done-when"
              rows={3}
              value={doneWhen}
              maxLength={contractLimits?.maxChars}
              aria-describedby="wb-new-done-when-hint"
              onChange={event => setDoneWhen(event.target.value)}
            />
            <p id="wb-new-done-when-hint" className="text-xs text-muted-foreground">
              {contractLimits
                ? t('workboard.contract.hint', { max: contractLimits.maxCriteria })
                : t('workboard.contract.hint_plain')}
            </p>
          </div>

          {doneWhen.trim() && (
            <div className="flex items-center gap-3">
              <Switch
                id="wb-new-close-when-met"
                checked={closeWhenMet}
                onCheckedChange={setCloseWhenMet}
                aria-label={t('workboard.contract.close_when_met')}
              />
              <Label htmlFor="wb-new-close-when-met">
                {t('workboard.contract.close_when_met')}
              </Label>
            </div>
          )}

          {categories.length > 0 && (
            <div className="space-y-2">
              <CategorySelect
                id="wb-new-category"
                hideLabel={false}
                label={t('workboard.form.category')}
                value={categoryId}
                categories={categories}
                className="h-10 px-3 text-sm"
                onChange={setCategoryId}
              />
            </div>
          )}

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

            <div className="space-y-2">
              <HolderSelect
                id="wb-new-assignee"
                hideLabel={false}
                label={t('workboard.form.assignee')}
                value={assignee}
                peers={peers}
                className="h-10 px-3 text-sm"
                onChange={setAssignee}
              />
            </div>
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
            <ExecutionModeField
              id="wb-new-mode"
              value={executionMode}
              onChange={setExecutionMode}
            />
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

          <div className="flex items-center gap-3">
            <Switch
              id="wb-new-follow"
              checked={follow}
              onCheckedChange={setFollow}
              aria-label={t('workboard.form.follow')}
            />
            <Label htmlFor="wb-new-follow">{t('workboard.form.follow')}</Label>
          </div>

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
