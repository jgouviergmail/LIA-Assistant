'use client';
/**
 * The contract « Terminé quand… » in a ticket's detail (lot 29b).
 *
 * The owner writes when the ticket is done, one point per line. When LIA runs
 * it alone, a check reads what the ticket holds — LIA's answers on it, the
 * actions of its runs — and the SERVER decides what follows; this panel writes
 * the owner's words and shows what the last check found, and decides nothing.
 *
 * Three rules the rights and the rule impose:
 *
 * - **The points are the OWNER's words**, like the title and the description:
 *   whoever holds the ticket for them reads the points and is offered no field
 *   the service would refuse (`workboard_peer_cannot_edit_field`).
 * - **The bound is stated where the words are typed** (ADR-184): the field
 *   stops at the published length, and its hint names how many points fit.
 *   What counts as a point is the server's rule alone — no second parser here.
 * - **Closing the ticket is asked only once it has a contract**, per ticket,
 *   off unless the owner said so (owner decision 2026-11-16): a kept contract
 *   otherwise waits for their validation.
 */
import { useId } from 'react';
import { useTranslation } from 'react-i18next';

import { Badge } from '@/components/ui/badge';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { Panel } from '@/components/workboard/TicketDetailSections';
import { CircleCheck, CircleDashed, CircleHelp, ListChecks } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { criterionStatus, hasContract, verdictHeadline } from '@/lib/workboard/contract';
import type {
  ContractLimits,
  ContractVerdict,
  CriterionStatus,
  TicketRow,
  TicketUpdateBody,
} from '@/types/workboard';

export interface TicketContractProps {
  ticket: TicketRow;
  /** Whether the reader owns the ticket: the points are the owner's words. */
  iAmOwner: boolean;
  /** The bounds the board published; null while no page said them. */
  limits: ContractLimits | null;
  onPatch: (id: string, body: TicketUpdateBody) => Promise<{ ok: boolean }>;
}

/**
 * How one point's status is drawn: a mark, a tone and a word — never the
 * colour alone. `Record` over the vocabulary, so a status the backend adds
 * fails to compile here rather than falling back to a look.
 */
const STATUS_LOOK: Record<
  CriterionStatus,
  { icon: typeof CircleCheck; tone: 'success' | 'destructive' | 'warning'; mark: string }
> = {
  met: { icon: CircleCheck, tone: 'success', mark: 'text-success' },
  missing: { icon: CircleDashed, tone: 'destructive', mark: 'text-destructive' },
  blocked: { icon: CircleHelp, tone: 'warning', mark: 'text-warning' },
};

/** What the last check found: the decision first, then each point. */
export function ContractVerdictBlock({ verdict }: { verdict: ContractVerdict }) {
  const { t } = useTranslation();
  const headingId = useId();
  const headline = verdictHeadline(verdict);
  return (
    <div className="mt-3 space-y-2 border-t border-border pt-3">
      <p id={headingId} className="text-xs font-semibold text-muted-foreground">
        {t('workboard.contract.last_check')}
      </p>
      <p className="text-sm">{t(headline.key, headline.values)}</p>
      {verdict.question && (
        // LIA's own question to the person, as written: what they must answer.
        <p className="whitespace-pre-line rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          {verdict.question}
        </p>
      )}
      {verdict.criteria.length > 0 && (
        <ul aria-labelledby={headingId} className="space-y-2">
          {verdict.criteria.map((point, index) => {
            const status = criterionStatus(point.status);
            const look = STATUS_LOOK[status];
            const Mark = look.icon;
            return (
              // The index is the point's place in the owner's own list: two
              // points may read alike, and the order is the identity.
              <li key={index} className="flex items-start gap-2 text-sm">
                <Mark className={cn('mt-0.5 h-4 w-4 shrink-0', look.mark)} aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="min-w-0 break-words">{point.text}</span>
                    <Badge variant={look.tone}>{t(`workboard.contract.status.${status}`)}</Badge>
                  </p>
                  {point.evidence && (
                    <p className="mt-0.5 break-words text-xs text-muted-foreground">
                      {point.evidence}
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/** The owner's field and their choice for a kept contract. */
function ContractFields({ ticket, limits, onPatch }: Omit<TicketContractProps, 'iAmOwner'>) {
  const { t } = useTranslation();
  const hintId = useId();
  const stored = ticket.done_when ?? '';
  return (
    <div className="mt-2 space-y-3">
      <div className="space-y-2">
        <Label htmlFor="wb-done-when">{t('workboard.contract.field')}</Label>
        <Textarea
          id="wb-done-when"
          rows={3}
          defaultValue={stored}
          maxLength={limits?.maxChars}
          aria-describedby={hintId}
          onBlur={event => {
            // Compared as typed against as stored: leaving the field untouched
            // writes nothing, and an emptied one is sent EMPTY — an absent
            // field means « unchanged » on this wire.
            const next = event.target.value.trim();
            if (next !== stored.trim()) void onPatch(ticket.id, { done_when: next });
          }}
        />
        <p id={hintId} className="text-xs text-muted-foreground">
          {limits
            ? t('workboard.contract.hint', { max: limits.maxCriteria })
            : t('workboard.contract.hint_plain')}
        </p>
      </div>
      {hasContract(ticket) && (
        <div className="flex items-center gap-3">
          <Switch
            id="wb-close-when-met"
            checked={ticket.close_when_met}
            onCheckedChange={close => void onPatch(ticket.id, { close_when_met: close })}
            aria-label={t('workboard.contract.close_when_met')}
          />
          <Label htmlFor="wb-close-when-met">{t('workboard.contract.close_when_met')}</Label>
        </div>
      )}
    </div>
  );
}

export function TicketContract({ ticket, iAmOwner, limits, onPatch }: TicketContractProps) {
  const { t } = useTranslation();
  const verdict = ticket.contract_verdict;
  // A holder with nothing to read is shown no panel: a heading over nothing is
  // a question with no answer.
  if (!iAmOwner && !hasContract(ticket) && !verdict) return null;
  return (
    <Panel icon={ListChecks} title={t('workboard.contract.title')}>
      {iAmOwner ? (
        <ContractFields ticket={ticket} limits={limits} onPatch={onPatch} />
      ) : (
        hasContract(ticket) && (
          <p className="mt-2 whitespace-pre-line break-words text-sm text-foreground/90">
            {ticket.done_when}
          </p>
        )
      )}
      {verdict && <ContractVerdictBlock verdict={verdict} />}
    </Panel>
  );
}
