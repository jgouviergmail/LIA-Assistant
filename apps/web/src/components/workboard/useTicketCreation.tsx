'use client';
/**
 * One creation form, whether opened by hand, from the « + » of a lane, or
 * from an account-owned AI proposal.
 *
 * `start` opens it in no lane and `startIn` in the lane it was asked from: two
 * verbs rather than one optional argument, because `start` is handed straight
 * to click handlers and a click event is not a lane.
 */
import { useState } from 'react';
import { toast } from 'sonner';
import { useHandoff } from '@/hooks/useHandoff';
import { useAuth } from '@/hooks/useAuth';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import type { UseWorkboardResult } from '@/hooks/useWorkboard';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { PeerName } from '@/lib/workboard/display';
import { toastWorkboardError } from '@/lib/workboard/errors';
import { UNFILED_LANE } from '@/lib/workboard/lanes';
import type { CategoryOption, ContractLimits, TicketCreateBody } from '@/types/workboard';
import { TicketForm } from './TicketForm';

export function useTicketCreation({
  lng,
  peers,
  board,
  embedded,
  blocked,
  categories,
  contractLimits,
  maxAfter,
}: {
  lng: Language;
  peers: readonly PeerName[];
  board: UseWorkboardResult;
  embedded: boolean;
  blocked: boolean;
  /** The reader's own categories, which the form offers beside the built-in lanes. */
  categories: readonly CategoryOption[];
  /** The bounds a contract is held to, as the board published them. */
  contractLimits: ContractLimits | null;
  /** How many tickets one may come after, as the board published it. */
  maxAfter: number | null;
}) {
  const { t } = useTranslation(lng);
  const { user } = useAuth();
  const { isCurrent } = useApplicationAccountLifetime(user?.id);
  const [open, setOpen] = useState(false);
  const [proposal, setProposal] = useState<Pick<TicketCreateBody, 'title' | 'description'>>();
  // The key of the lane the form was opened from.
  const [lane, setLane] = useState(UNFILED_LANE);
  const ready = !embedded && !board.firstLoad && !board.isUnavailable && !board.error;
  useHandoff(
    'ticket',
    ready,
    handed => {
      setProposal(handed.ticket);
      setLane(UNFILED_LANE);
      setOpen(true);
    },
    open || blocked
  );
  const startIn = (from: string) => {
    setProposal(undefined);
    setLane(from);
    setOpen(true);
  };
  return {
    start: () => startIn(UNFILED_LANE),
    startIn,
    form: open && (
      <TicketForm
        open
        lng={lng}
        peers={peers}
        initialDraft={proposal}
        categories={categories}
        initialLane={lane}
        contractLimits={contractLimits}
        meId={user?.id}
        maxAfter={maxAfter}
        onClose={() => setOpen(false)}
        onCreate={async body => {
          const result = await board.create(body);
          if (!isCurrent()) return { ok: false };
          if (result.ok) {
            toast.success(t('workboard.created'));
            setOpen(false);
          } else toastWorkboardError(t, result.errorCode);
          return result;
        }}
      />
    ),
  };
}
