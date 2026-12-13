'use client';

/**
 * The inbox analysis unfolded (mock-ups « Analyse dépliée », « Le tableau complet »,
 * « Téléphone, déplié »): its head — fold, title, one chip per category holding a mail, « Analyse
 * my inbox », the whole table —, what stands in its way (switched off, a ceiling reached, a read
 * refused), the mails as a table from `lg` and as cards below, and its foot: what the analysis
 * did and cost today, and when the mailbox was last read.
 *
 * From `lg` it is as tall as what it holds, never taller than the mailbox under it
 * (`WORKBENCH_LEAD_MAX_HEIGHT`, owner rule 2026-11-24): past that, its rows scroll inside it; the
 * whole table lets the page scroll instead. A refresh keeps what is shown and says so
 * (`aria-busy`); the page grows on request.
 */
import { forwardRef, useRef, type Ref } from 'react';
import { toast } from 'sonner';

import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { FilterChip } from '@/components/ui/filter-chip';
import { AssistStars } from '@/components/selection-assist/AssistStars';
import { FOCUS_KEY_ATTRIBUTE, focusKeyProps, useFocusKeeper } from '@/hooks/useFocusKeeper';
import type { MailAnalysisState } from '@/hooks/useMailAnalysis';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { ChevronDown, Inbox, Maximize2, Play, ScanSearch, Square } from '@/lib/icons';
import { formatDate, formatEuro } from '@/lib/format';
import { cn } from '@/lib/utils';
import { refusalOfCode } from '@/lib/workbench/errors';
import {
  analysisAtWork,
  analysisStopped,
  heldCategories,
  sectioned,
} from '@/lib/workbench/mail-analysis';
import { WORKBENCH_DESKTOP, WORKBENCH_LEAD_MAX_HEIGHT } from '@/lib/workbench/tools';
import type {
  MailAnalysisAct,
  MailAnalysisPanel,
  MailAnalysisRow,
  MailCategory,
  MailLabel,
} from '@/types/mail-analysis';

import { AnalysisCards } from './AnalysisCards';
import type { AnalysisGestures } from './AnalysisProposals';
import type { RowContext } from './AnalysisRowParts';
import { AnalysisTable, type SectionGroupActs } from './AnalysisTable';
import { CATEGORY_LOOK } from './category-look';

const PREFIX = 'workbench.mail.analysis';
/** The chip every filter goes back to: always on screen, the panel's last refuge for the focus. */
const ALL_CHIP = 'all';

export interface AnalysisPanelProps {
  lng: Language;
  zone: string | undefined;
  analysis: MailAnalysisState;
  panel: MailAnalysisPanel;
  id: string;
  /** The acts that start work are offered: the operator's switch is on. */
  actsOpen: boolean;
  expanded: boolean;
  onExpand: () => void;
  onFold: () => void;
  onWholeInbox: () => void;
  openHref: (messageId: string) => string;
  /** The Tools' own act: mails to the trash; the ones that went there. */
  trashMail: (messageIds: string[]) => Promise<readonly string[]>;
  /**
   * The Tools' own act: a mail filed under the label the analysis proposes (a Gmail label put
   * on it, a folder it moves into); whether it was. Absent, no label is offered.
   */
  fileMail?: (messageId: string, label: MailLabel) => Promise<boolean>;
  /** Says how an act on a row went, when it did not. */
  onRefused: (error: unknown) => void;
  /** The forms the proposals open: the mail tool's own; none, and no proposal is offered. */
  gestures?: AnalysisGestures | null;
  /** Opens the dialog where the person classes a mail themselves. */
  onCorrect: (row: MailAnalysisRow) => void;
  /** Opens the way out of the list an unneeded mail comes from. */
  onUnsubscribe: (row: MailAnalysisRow) => void;
}

function CategoryChips({
  lng,
  panel,
  active,
  onPick,
}: {
  lng: Language;
  panel: MailAnalysisPanel;
  active: MailCategory | null;
  onPick: (category: MailCategory | null) => void;
}) {
  const { t } = useTranslation(lng);
  const held = heldCategories(panel.counts).filter(
    item => item.count > 0 || item.category === active
  );
  return (
    <div
      role="group"
      aria-label={t(`${PREFIX}.filters`)}
      className="flex min-w-0 max-w-full items-center gap-1.5 overflow-x-auto"
    >
      <FilterChip
        {...focusKeyProps('chip', ALL_CHIP)}
        size="compact"
        active={active === null}
        name={t(`${PREFIX}.filter_name`, {
          category: t(`${PREFIX}.all`),
          count: panel.counts.total,
        })}
        label={t(`${PREFIX}.all`)}
        trail={<span className="tabular-nums opacity-80">{panel.counts.total}</span>}
        onToggle={() => onPick(null)}
      />
      {held.map(item => {
        const look = CATEGORY_LOOK[item.category];
        const Icon = look.icon;
        const word = t(`${PREFIX}.categories.${item.category}`);
        return (
          <FilterChip
            key={item.category}
            // A chip whose count fell to nothing leaves, even under the click that let it go.
            {...focusKeyProps('chip', item.category)}
            size="compact"
            active={active === item.category}
            name={t(`${PREFIX}.filter_name`, { category: word, count: item.count })}
            lead={<Icon className={cn('size-3.5', look.ink)} aria-hidden="true" />}
            label={<span className="hidden lg:inline">{word}</span>}
            trail={<span className="tabular-nums opacity-80">{item.count}</span>}
            onToggle={() => onPick(active === item.category ? null : item.category)}
          />
        );
      })}
    </div>
  );
}

/** What stands in the analysis' way, if anything: switched off, a ceiling, a read refused. */
function Hindrances({
  lng,
  panel,
  actsOpen,
}: {
  lng: Language;
  panel: MailAnalysisPanel;
  actsOpen: boolean;
}) {
  const { t } = useTranslation(lng);
  const refused = panel.read.error_code ? refusalOfCode(panel.read.error_code) : null;
  return (
    <>
      {!actsOpen && (
        <Alert variant="info" className="m-2">
          <Alert.Description>{t(`${PREFIX}.unavailable`)}</Alert.Description>
        </Alert>
      )}
      {actsOpen && panel.paused && (
        <Alert variant="warning" className="m-2">
          <Alert.Description>{t(`${PREFIX}.paused`)}</Alert.Description>
        </Alert>
      )}
      {actsOpen && refused && (
        <Alert variant="warning" className="m-2">
          {/* An alert lays its children out in a ROW: what was refused and why go in one
              block, one under the other (seen 2026-11-25: « …être lueCet outil… »). */}
          <Alert.Content className="ml-0 space-y-1">
            <Alert.Title>{t(`${PREFIX}.read_refused`)}</Alert.Title>
            <Alert.Description className="font-normal">
              {t(refused.key, refused.values ?? {})}
            </Alert.Description>
          </Alert.Content>
        </Alert>
      )}
    </>
  );
}

/**
 * Stopping the analysis under way, or resuming it: a stop finishes the mails being analysed and
 * takes no other; resuming starts work, so it is offered only while the operator offers it.
 */
function WorkSwitch({
  lng,
  panel,
  analysis,
  actsOpen,
  onRefused,
}: {
  lng: Language;
  panel: MailAnalysisPanel;
  analysis: MailAnalysisState;
  actsOpen: boolean;
  onRefused: (error: unknown) => void;
}) {
  const { t } = useTranslation(lng);
  const said = (outcome: MailAnalysisAct, words: string) => {
    if (outcome.done) toast.success(words);
    else onRefused(outcome.error);
  };
  if (analysisStopped(panel)) {
    return (
      <span className="flex flex-wrap items-center gap-x-2">
        <span className="font-semibold text-foreground">
          {t(`${PREFIX}.stopped_foot`, { count: panel.under_way })}
        </span>
        {actsOpen && (
          <Button
            variant="outline"
            size="sm"
            isLoading={analysis.switching}
            onClick={() =>
              void analysis.resume().then(outcome => said(outcome, t(`${PREFIX}.resumed`)))
            }
          >
            <Play aria-hidden="true" />
            {t(`${PREFIX}.resume`)}
          </Button>
        )}
      </span>
    );
  }
  if (!analysisAtWork(panel)) return null;
  return (
    <Button
      variant="outline"
      size="sm"
      isLoading={analysis.switching}
      onClick={() => void analysis.stop().then(outcome => said(outcome, t(`${PREFIX}.stopping`)))}
    >
      <Square aria-hidden="true" />
      {t(`${PREFIX}.stop`)}
    </Button>
  );
}

function PanelFoot({
  lng,
  zone,
  panel,
  props,
}: {
  lng: Language;
  zone: string | undefined;
  panel: MailAnalysisPanel;
  props: AnalysisPanelProps;
}) {
  const { t } = useTranslation(lng);
  const stopped = analysisStopped(panel);
  const read = panel.read.synced_at
    ? t(`${PREFIX}.foot_read`, {
        time: formatDate(panel.read.synced_at, lng, {
          hour: '2-digit',
          minute: '2-digit',
          timeZone: zone,
        }),
      })
    : t(`${PREFIX}.foot_never`);
  return (
    // Never squeezed by the panel's ceiling: its explicit floor let the mails above take the
    // room of its padding, and the stop button was cut at its foot (owner report 2026-11-25).
    <div className="flex min-h-11 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t px-3 py-1.5 text-xs text-muted-foreground">
      <span className="flex flex-wrap gap-x-3">
        <span>
          {t(`${PREFIX}.foot_today`, {
            count: panel.today.mails,
            cost: formatEuro(panel.today.cost_eur, 4, lng),
          })}
        </span>
        {panel.under_way > 0 && !stopped && (
          <span>{t(`${PREFIX}.count_pending`, { count: panel.under_way })}</span>
        )}
      </span>
      <span className="flex flex-wrap items-center gap-x-3">
        <WorkSwitch
          lng={lng}
          panel={panel}
          analysis={props.analysis}
          actsOpen={props.actsOpen}
          onRefused={props.onRefused}
        />
        <span>{read}</span>
      </span>
    </div>
  );
}

function PanelBody({
  lng,
  props,
  panel,
}: {
  lng: Language;
  props: AnalysisPanelProps;
  panel: MailAnalysisPanel;
}) {
  const { t } = useTranslation(lng);
  const desktop = useMediaQuery(WORKBENCH_DESKTOP);
  const {
    analysis,
    zone,
    actsOpen,
    openHref,
    trashMail,
    fileMail,
    onRefused,
    onCorrect,
    onUnsubscribe,
  } = props;
  const gestures = props.gestures ?? null;
  // Read at each render: the received words follow the panel's own re-reads.
  const now = new Date();
  const contextOf = (row: MailAnalysisRow): RowContext => ({
    lng,
    zone,
    now,
    actsOpen,
    openHref,
    busy: analysis.pending.has(row.id),
    onDismiss: () => {
      void analysis.dismiss([row.id]).then(outcome => !outcome.done && onRefused(outcome.error));
    },
    onRetry: () => {
      void analysis.retry(row.id).then(outcome => !outcome.done && onRefused(outcome.error));
    },
    onCorrect: () => onCorrect(row),
    stopped: analysisStopped(panel),
    // A list's way out needs the mailbox's composer, for a list that asks for a message.
    onUnsubscribe: gestures && row.category === 'noise' ? () => onUnsubscribe(row) : null,
    onDelete: () => analysis.trash([row.id], trashMail),
    onFile: row.label && fileMail ? () => analysis.file(row.id, fileMail) : null,
    gestures,
  });
  if (panel.rows.length === 0) {
    return (
      <EmptyState
        icon={Inbox}
        reason={analysis.category ? 'no-match' : 'no-data'}
        description={analysis.category ? t(`${PREFIX}.empty_filter`) : t(`${PREFIX}.empty`)}
        className="m-3"
      />
    );
  }
  const sections = sectioned(panel.rows);
  const Shown = desktop ? AnalysisTable : AnalysisCards;
  const group: SectionGroupActs = {
    dismiss: rowIds => {
      void analysis.dismiss(rowIds).then(outcome => !outcome.done && onRefused(outcome.error));
    },
    trash: rowIds => {
      void analysis.trash(rowIds, trashMail);
    },
  };
  return (
    <>
      <Shown
        lng={lng}
        sections={sections}
        totals={panel.counts.by_category}
        contextOf={contextOf}
        group={group}
      />
      {analysis.canShowMore && (
        <div className="flex justify-center border-t p-2">
          {/* Gone once every mail is shown: the focus then stays among the mails. */}
          <Button
            {...focusKeyProps('more', 'mails')}
            variant="outline"
            size="sm"
            onClick={analysis.showMore}
          >
            {t(`${PREFIX}.show_more`, {
              shown: panel.rows.length,
              total: panel.matching,
            })}
          </Button>
        </div>
      )}
    </>
  );
}

export const AnalysisPanel = forwardRef<HTMLButtonElement, AnalysisPanelProps>(
  function AnalysisPanel(props, foldRef: Ref<HTMLButtonElement>) {
    const { lng, zone, analysis, panel, id, actsOpen, expanded, onExpand, onFold } = props;
    const { t } = useTranslation(lng);
    const titleId = `${id}-title`;
    // A correction moves a mail into another section, a dismissal or a bin takes it away, a
    // re-read drops a chip: the keyboard stays on that mail, or on the one now at its place.
    const panelRef = useRef<HTMLElement>(null);
    useFocusKeeper(panelRef, {
      fallbacks: () => {
        const root = panelRef.current;
        const mails = root?.querySelectorAll<HTMLElement>(`[${FOCUS_KEY_ATTRIBUTE}^="mail:"]`);
        return [
          mails?.[mails.length - 1],
          root?.querySelector<HTMLElement>(`[${FOCUS_KEY_ATTRIBUTE}="chip:${ALL_CHIP}"]`),
        ];
      },
    });
    return (
      <section
        ref={panelRef}
        id={id}
        aria-labelledby={titleId}
        className={cn(
          'flex flex-col overflow-hidden rounded-surface border bg-card',
          !expanded && WORKBENCH_LEAD_MAX_HEIGHT
        )}
      >
        <div className="flex min-h-12 flex-wrap items-center gap-x-2 gap-y-1 border-b py-1 pl-1 pr-2">
          <Button
            ref={foldRef}
            variant="ghost"
            size="icon"
            aria-expanded
            aria-controls={id}
            aria-label={t(`${PREFIX}.fold`)}
            onClick={onFold}
          >
            <ChevronDown aria-hidden="true" />
          </Button>
          <AssistStars className="size-4 shrink-0" aria-hidden="true" />
          <h2 id={titleId} className="mr-1 whitespace-nowrap text-[15px] font-semibold">
            {/* « LIA » on screen; what LIA does here said to whoever hears the page. */}
            <span aria-hidden="true">{t(`${PREFIX}.heading`)}</span>
            <span className="sr-only">{t(`${PREFIX}.heading_name`)}</span>
          </h2>
          <CategoryChips
            lng={lng}
            panel={panel}
            active={analysis.category}
            onPick={analysis.setCategory}
          />
          <span className="min-w-0 flex-1" />
          {actsOpen && (
            // On a phone the act takes a line of its own, the whole width, its words centred.
            <Button
              variant="outline"
              size="sm"
              className="w-full sm:w-auto"
              onClick={props.onWholeInbox}
            >
              <ScanSearch aria-hidden="true" />
              {t(`${PREFIX}.whole`)}
            </Button>
          )}
          <Button
            variant="ghost"
            size="icon"
            className="hidden lg:inline-flex"
            aria-pressed={expanded}
            aria-label={t(`${PREFIX}.expand`)}
            title={t(`${PREFIX}.expand`)}
            onClick={onExpand}
          >
            <Maximize2 aria-hidden="true" />
          </Button>
        </div>
        <Hindrances lng={lng} panel={panel} actsOpen={actsOpen} />
        <div
          className={cn('min-h-0 flex-1', !expanded && 'lg:overflow-y-auto')}
          aria-busy={analysis.refreshing || undefined}
        >
          <PanelBody lng={lng} props={props} panel={panel} />
        </div>
        <PanelFoot lng={lng} zone={zone} panel={panel} props={props} />
      </section>
    );
  }
);
