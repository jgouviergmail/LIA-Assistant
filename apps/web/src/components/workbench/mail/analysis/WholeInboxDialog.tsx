'use client';

/**
 * WholeInboxDialog — « Analyse » (the whole inbox): what it would take, told before the person asks.
 *
 * Two ways, each with its count and its cost: the inbox's mails the analysis does not know yet
 * (up to the covered bound, a cut said), or everything again — the mails analysed already sorted
 * anew beside those, what each shows staying until its new analysis replaces it. A cost is what
 * an analysed mail was billed lately, or no figure at all when nothing was billed yet to price it
 * on — never an invented one. Nothing is asked until the person confirms; a mailbox that cannot
 * be listed is refused as the Tools refuse it.
 */
import { useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { OptionCard } from '@/components/ui/option-card';
import { Skeleton } from '@/components/ui/skeleton';
import { useWholeInboxEstimate } from '@/hooks/useMailAnalysis';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatEuro, formatNumber } from '@/lib/format';
import type { MailAnalysisAct, MailAnalysisWholeInbox } from '@/types/mail-analysis';

import { CancelButton, ToolActions, ToolDialogHeader } from '../../ToolForm';
import { refusalWords } from './refusal-words';

const PREFIX = 'workbench.mail.analysis';

/** What the person asks: the mails not analysed yet, or everything again. */
type Way = 'new' | 'again';

export interface WholeInboxDialogProps {
  lng: Language;
  onAsk: (again: boolean) => Promise<MailAnalysisAct>;
  onClose: () => void;
  /** The act was asked: the caller says it. */
  onAsked: (again: boolean) => void;
}

/** How many mails a way analyses. */
function countOf(found: MailAnalysisWholeInbox, way: Way): number {
  return way === 'new' ? found.mails : found.mails + found.analysed;
}

/** A way's cost, as its card says it; nothing when no price is known. */
function costWords(t: TextTranslator, lng: Language, cost: number | null): string {
  if (cost === null) return '';
  return ` ${t(`${PREFIX}.whole_option_cost`, { amount: formatEuro(cost, 4, lng) })}`;
}

function WayCards({
  lng,
  found,
  chosen,
  onChoose,
}: {
  lng: Language;
  found: MailAnalysisWholeInbox;
  chosen: Way;
  onChoose: (way: Way) => void;
}) {
  const { t } = useTranslation(lng);
  const all = countOf(found, 'again');
  const fresh =
    found.mails === 0
      ? t(`${PREFIX}.whole_none`)
      : t(`${PREFIX}.whole_count`, { count: found.mails, shown: formatNumber(found.mails, lng) }) +
        costWords(t, lng, found.cost_eur);
  const again =
    t(`${PREFIX}.whole_again_count`, {
      count: all,
      shown: formatNumber(all, lng),
      analysed: formatNumber(found.analysed, lng),
    }) + costWords(t, lng, found.again_cost_eur);
  return (
    <div role="group" aria-label={t(`${PREFIX}.whole_title`)} className="grid gap-2">
      <OptionCard
        selected={chosen === 'new'}
        title={t(`${PREFIX}.whole_new`)}
        description={fresh}
        aria-disabled={found.mails === 0 || undefined}
        onClick={() => found.mails > 0 && onChoose('new')}
      />
      <OptionCard
        selected={chosen === 'again'}
        title={t(`${PREFIX}.whole_again`)}
        description={again}
        aria-disabled={all === 0 || undefined}
        onClick={() => all > 0 && onChoose('again')}
      />
    </div>
  );
}

/** What the person is told beside the ways: the cut, the price's basis, what stays out. */
function WayNotes({
  lng,
  found,
  chosen,
}: {
  lng: Language;
  found: MailAnalysisWholeInbox;
  chosen: Way;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-1.5 text-sm text-muted-foreground">
      {!found.complete && (
        <p>{t(`${PREFIX}.whole_cut`, { max: formatNumber(found.tracked_max, lng) })}</p>
      )}
      <p>
        {found.cost_eur === null
          ? t(`${PREFIX}.whole_cost_unknown`)
          : t(`${PREFIX}.whole_price_basis`)}
      </p>
      {chosen === 'again' && <p>{t(`${PREFIX}.whole_again_note`)}</p>}
    </div>
  );
}

export function WholeInboxDialog({ lng, onAsk, onClose, onAsked }: WholeInboxDialogProps) {
  const { t } = useTranslation(lng);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const [picked, setPicked] = useState<Way | null>(null);
  const confirm = useRef<HTMLButtonElement>(null);
  const estimate = useWholeInboxEstimate(true);
  const found = estimate.data;
  // Until the person picks, the mails not analysed yet — or everything, when there are none.
  const chosen: Way = picked ?? (found && found.mails === 0 ? 'again' : 'new');
  // Asked only once the inbox was counted and the way holds mails to analyse.
  const askable = !estimate.error && found !== undefined && countOf(found, chosen) > 0;

  const ask = async () => {
    if (busy || !askable) return;
    setBusy(true);
    setRefused(null);
    const again = chosen === 'again';
    const outcome = await onAsk(again);
    setBusy(false);
    if (outcome.done) {
      onAsked(again);
      onClose();
      return;
    }
    setRefused(refusalWords(t, outcome.error));
  };

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent
        className="sm:max-w-md"
        onOpenAutoFocus={event => {
          event.preventDefault();
          confirm.current?.focus();
        }}
      >
        <ToolDialogHeader>
          <DialogTitle>{t(`${PREFIX}.whole_title`)}</DialogTitle>
          <DialogDescription>{t(`${PREFIX}.whole_description`)}</DialogDescription>
        </ToolDialogHeader>
        <EstimateBody lng={lng} estimate={estimate} chosen={chosen} onChoose={setPicked} />
        {refused && (
          <p role="alert" className="text-sm text-destructive">
            {refused}
          </p>
        )}
        <ToolActions>
          <CancelButton lng={lng} onClick={onClose} />
          <Button
            ref={confirm}
            isLoading={busy}
            aria-disabled={!askable || undefined}
            onClick={() => void ask()}
          >
            {t(chosen === 'again' ? `${PREFIX}.whole_again_confirm` : `${PREFIX}.whole_confirm`)}
          </Button>
        </ToolActions>
      </DialogContent>
    </Dialog>
  );
}

/** The counted inbox: the ways and their notes, or why it could not be counted. */
function EstimateBody({
  lng,
  estimate,
  chosen,
  onChoose,
}: {
  lng: Language;
  estimate: ReturnType<typeof useWholeInboxEstimate>;
  chosen: Way;
  onChoose: (way: Way) => void;
}) {
  const { t } = useTranslation(lng);
  if (estimate.error) {
    return (
      <p role="alert" className="text-sm text-destructive">
        {refusalWords(t, estimate.error, `${PREFIX}.whole_failed`)}
      </p>
    );
  }
  if (!estimate.data) {
    return <Skeleton className="h-32 w-full" label={t(`${PREFIX}.whole_counting`)} />;
  }
  return (
    <>
      <WayCards lng={lng} found={estimate.data} chosen={chosen} onChoose={onChoose} />
      <WayNotes lng={lng} found={estimate.data} chosen={chosen} />
    </>
  );
}
