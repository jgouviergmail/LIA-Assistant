'use client';

/**
 * MailAnalysisBar — the inbox analysis just above the Tools' mailbox.
 *
 * Nothing shows where the deployment does not mount the analysis, nor where it is off and the
 * operator does not offer it. Offered and off, one line says what it does and turns it on. On,
 * it is a bar folded to one line or the panel unfolded — the person's choice, kept on the device
 * — and the focus follows the control that replaced the one just used. Shown above the mailbox
 * at `lg`, it claims its height (`WORKBENCH_LEAD_HEIGHT_VAR`) and lowers the mailbox's floor
 * (`WORKBENCH_PANE_FLOOR_VAR`) so both stay on screen; the whole table gives the page its scroll
 * back instead.
 */
import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from 'react';
import { toast } from 'sonner';

import { AssistStars } from '@/components/selection-assist/AssistStars';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import type { MailAnalysisState } from '@/hooks/useMailAnalysis';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import {
  readMailAnalysisFold,
  subscribeMailAnalysisFold,
  writeMailAnalysisFold,
  type MailAnalysisFold,
} from '@/lib/workbench/mail';
import { WORKBENCH_LEAD_HEIGHT_VAR, WORKBENCH_PANE_FLOOR_VAR } from '@/lib/workbench/tools';
import type { MailAnalysisPanel, MailAnalysisRow, MailLabel } from '@/types/mail-analysis';

import { AnalysisFoldedBar } from './AnalysisFoldedBar';
import { AnalysisCorrectionDialog } from './AnalysisCorrectionDialog';
import { AnalysisPanel } from './AnalysisPanel';
import type { AnalysisGestures } from './AnalysisProposals';
import { AnalysisUnsubscribeDialog } from './AnalysisUnsubscribeDialog';
import { refusalWords } from './refusal-words';
import { WholeInboxDialog } from './WholeInboxDialog';

const PREFIX = 'workbench.mail.analysis';
/** The gap between the analysis and the mailbox under it. */
const GAP_PX = 8;
/** The mailbox's floor while the analysis stands above it. */
const PANE_FLOOR = '20rem';

/** Before hydration the server renders the bar folded. */
const folded = (): MailAnalysisFold => 'folded';

export interface MailAnalysisBarProps {
  lng: Language;
  zone: string | undefined;
  analysis: MailAnalysisState;
  /** The deployment mounts the analysis: its record can be read. */
  mounted: boolean;
  /** The operator offers it now: the acts that start work can be asked. */
  actsOpen: boolean;
  openHref: (messageId: string) => string;
  /** The Tools' own act: mails to the trash; the ones that went there. */
  trashMail: (messageIds: string[]) => Promise<readonly string[]>;
  /** The Tools' own act filing a mail under the label the analysis proposes; whether it was. */
  fileMail?: (messageId: string, label: MailLabel) => Promise<boolean>;
  /** The forms the proposals open: the mail tool's own. */
  gestures?: AnalysisGestures;
}

/** Publishes the height the analysis claims above the mailbox, while it claims one. */
function useLeadHeight(claims: boolean) {
  const root = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = root.current;
    const style = document.documentElement.style;
    // jsdom has no ResizeObserver: the variables stay unset, which is the same as absent.
    if (!claims || !element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => {
      style.setProperty(WORKBENCH_LEAD_HEIGHT_VAR, `${element.offsetHeight + GAP_PX}px`);
    });
    observer.observe(element);
    style.setProperty(WORKBENCH_PANE_FLOOR_VAR, PANE_FLOOR);
    return () => {
      observer.disconnect();
      style.removeProperty(WORKBENCH_LEAD_HEIGHT_VAR);
      style.removeProperty(WORKBENCH_PANE_FLOOR_VAR);
    };
  }, [claims]);
  return root;
}

/**
 * Offered and off: what the analysis does and its switch — or, when the person turned it off
 * (in the application's settings, the one door to its switches since 2026-11-25), that it is
 * off, in one line, and the switch to turn it on again.
 */
function AnalysisOff({
  lng,
  analysis,
  wasOn,
}: {
  lng: Language;
  analysis: MailAnalysisState;
  /** The person turned it on before: they know what it does. */
  wasOn: boolean;
}) {
  const { t } = useTranslation(lng);
  const turnOn = async () => {
    const outcome = await analysis.setEnabled(true);
    if (outcome.done) {
      toast.success(t(`${PREFIX}.turned_on`));
      return;
    }
    toast.error(refusalWords(t, outcome.error));
  };
  return (
    <div className="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-1 rounded-surface border bg-card py-1 pl-3 pr-1.5">
      <AssistStars className="size-4 shrink-0" aria-hidden="true" />
      <p className="min-w-0 flex-1 text-sm">
        {wasOn ? (
          <span className="text-muted-foreground">{t(`${PREFIX}.off_was`)}</span>
        ) : (
          <>
            <span className="font-semibold">{t(`${PREFIX}.off_title`)}</span>{' '}
            <span className="text-muted-foreground">{t(`${PREFIX}.off_body`)}</span>
          </>
        )}
      </p>
      <Button size="sm" isLoading={analysis.switching} onClick={() => void turnOn()}>
        {t(`${PREFIX}.turn_on`)}
      </Button>
    </div>
  );
}

/** The analysis is on: folded to its bar, or unfolded, as the person left it on this device. */
function AnalysisOn({
  props,
  panel,
  expanded,
  setExpanded,
}: {
  props: MailAnalysisBarProps;
  panel: MailAnalysisPanel;
  /** The whole table is shown: the page scrolls, the analysis claims no height. */
  expanded: boolean;
  setExpanded: (expanded: boolean) => void;
}) {
  const { lng, zone, analysis, actsOpen, openHref, trashMail, fileMail, gestures } = props;
  const { t } = useTranslation(lng);
  const fold = useSyncExternalStore(subscribeMailAnalysisFold, readMailAnalysisFold, folded);
  const [asking, setAsking] = useState(false);
  const [correcting, setCorrecting] = useState<MailAnalysisRow | null>(null);
  const [leaving, setLeaving] = useState<MailAnalysisRow | null>(null);
  const id = useId();
  const bar = useRef<HTMLButtonElement>(null);
  const foldButton = useRef<HTMLButtonElement>(null);
  // Set by the person's own click only: a fold read from the device moves no focus.
  const focusNext = useRef<MailAnalysisFold | null>(null);

  useEffect(() => {
    if (focusNext.current !== fold) return;
    focusNext.current = null;
    (fold === 'open' ? foldButton : bar).current?.focus();
  }, [fold]);

  const setFold = (next: MailAnalysisFold) => {
    focusNext.current = next;
    if (next === 'folded') setExpanded(false);
    writeMailAnalysisFold(next);
  };
  const refused = (error: unknown) => toast.error(refusalWords(t, error));

  return (
    <>
      {fold === 'folded' ? (
        <AnalysisFoldedBar
          ref={bar}
          lng={lng}
          zone={zone}
          panel={panel}
          onUnfold={() => setFold('open')}
        />
      ) : (
        <AnalysisPanel
          ref={foldButton}
          lng={lng}
          zone={zone}
          analysis={analysis}
          panel={panel}
          id={id}
          actsOpen={actsOpen}
          expanded={expanded}
          onExpand={() => setExpanded(!expanded)}
          onFold={() => setFold('folded')}
          onWholeInbox={() => setAsking(true)}
          openHref={openHref}
          trashMail={trashMail}
          fileMail={fileMail}
          onRefused={refused}
          gestures={gestures}
          onCorrect={setCorrecting}
          onUnsubscribe={setLeaving}
        />
      )}
      {leaving && gestures && (
        <AnalysisUnsubscribeDialog
          lng={lng}
          row={leaving}
          compose={gestures.compose}
          onClose={() => setLeaving(null)}
        />
      )}
      {correcting && (
        <AnalysisCorrectionDialog
          lng={lng}
          row={correcting}
          analysis={analysis}
          onClose={() => setCorrecting(null)}
        />
      )}
      {asking && (
        <WholeInboxDialog
          lng={lng}
          onAsk={analysis.askWholeInbox}
          onClose={() => setAsking(false)}
          onAsked={again =>
            toast.success(t(again ? `${PREFIX}.whole_again_asked` : `${PREFIX}.whole_asked`))
          }
        />
      )}
    </>
  );
}

/** The first read failed: said, with a way to read again. */
function AnalysisUnread({ lng, analysis }: { lng: Language; analysis: MailAnalysisState }) {
  const { t } = useTranslation(lng);
  return (
    <div
      role="alert"
      className="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-1 rounded-surface border bg-card py-1 pl-3 pr-1.5"
    >
      <p className="min-w-0 flex-1 text-sm text-muted-foreground">{t(`${PREFIX}.load_failed`)}</p>
      <RetryButton
        size="sm"
        busy={analysis.reading}
        onRetry={() => void analysis.refresh({ unasked: true })}
      >
        {t('common.retry')}
      </RetryButton>
    </div>
  );
}

/** Whether the bar shows anything: what it shows is decided in {@link MailAnalysisBar}. */
function showsAnything(props: MailAnalysisBarProps): boolean {
  const { analysis, mounted, actsOpen } = props;
  const panel = analysis.panel;
  if (!mounted) return false;
  if (analysis.firstLoad) return true;
  if (!panel) return analysis.error !== null;
  return panel.enabled || actsOpen;
}

export function MailAnalysisBar(props: MailAnalysisBarProps) {
  const { lng, analysis, actsOpen } = props;
  const { t } = useTranslation(lng);
  const [expanded, setExpanded] = useState(false);
  // Whatever it shows stands above the mailbox and claims its height — but the whole table,
  // which gives the page its scroll back, and only while the analysis is on to show one.
  const visible = showsAnything(props);
  const panel = analysis.panel;
  const root = useLeadHeight(visible && !(expanded && panel?.enabled));
  if (!visible) return null;
  let shown: ReactNode = null;
  if (analysis.firstLoad) {
    shown = <Skeleton className="h-10 w-full rounded-surface" label={t(`${PREFIX}.loading`)} />;
  } else if (!panel) {
    shown = analysis.error ? <AnalysisUnread lng={lng} analysis={analysis} /> : null;
  } else if (!panel.enabled) {
    shown = actsOpen ? (
      <AnalysisOff lng={lng} analysis={analysis} wasOn={panel.since_on !== null} />
    ) : null;
  } else {
    shown = (
      <AnalysisOn props={props} panel={panel} expanded={expanded} setExpanded={setExpanded} />
    );
  }
  // Its own gap above the mailbox (the gap the claimed height counts).
  return (
    <div ref={root} className="mb-2">
      {shown}
    </div>
  );
}
