'use client';

/**
 * LIA's own mailbox in the connectors section (spec 2026-12-23): the Gmail account a
 * person creates for LIA. They write to it and LIA answers by e-mail; LIA writes to
 * them from it, and to nobody else; everything else that arrives there goes to its
 * trash. ONE accordion item, in the state its connector's row says — as every card of
 * the section — plus what only the mailbox's connection knows (`useLiaMailbox`).
 *
 * Rendered only where the instance mounts the capability. Under the operator's switch
 * a connected mailbox stays, with its removal: it is the person's record. Connecting
 * (and reconnecting) is the ACT the switch closes, so nothing offers it there (ADR-280).
 */

import { useId } from 'react';
import { toast } from 'sonner';

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { useLiaMailbox, type LiaMailbox } from '@/hooks/useLiaMailbox';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { capabilityAvailable, capabilityMounted } from '@/lib/capability-availability';
import { formatNumber } from '@/lib/format';
import { AlertTriangle, Info, MailCheck, RefreshCw, Unplug } from '@/lib/icons';
import { settleExistingMailConfirmation, useLiaMailboxStore } from '@/stores/liaMailboxStore';
import { LIA_MAILBOX_CONNECTOR_TYPE, type LiaMailboxCounts } from '@/types/lia-mailbox';

import { AvailableConnectorCard } from './AvailableConnectorCard';
import { ConnectorGroupTrigger, type ConnectorGroupState } from './ConnectorGroupTrigger';
import { ConnectorIcon } from './ConnectorIcon';
import { isConnectorActive, isConnectorError, type Connector } from './types';

const K = 'settings.connectors.lia_mailbox';

/** Where a connector's disconnection stands, as the section tells its cards. */
interface DisconnectState {
  /** This connector's disconnection is on its way: its button says so. */
  deleteLoading: boolean;
  /** Another connector's disconnection is on its way: the button refuses, focusable. */
  disconnectRefused: boolean;
}

export interface LiaMailboxConnectorGroupProps {
  connectors: Connector[];
  t: TextTranslator;
  /** The app's language: a figure is written in it, never in the browser's. */
  lng: Language;
  /** Open the in-app disconnect confirmation for this connector id. */
  onDisconnect: (connectorId: string) => void;
  disconnectState?: (connectorId: string) => DisconnectState;
}

const IDLE: DisconnectState = { deleteLoading: false, disconnectRefused: false };

/** The mailbox's row, when it is one the person can use or reconnect. */
function mailboxRow(connectors: Connector[]): Connector | undefined {
  return connectors.find(
    row =>
      row.connector_type.toLowerCase() === LIA_MAILBOX_CONNECTOR_TYPE &&
      (isConnectorActive(row) || isConnectorError(row))
  );
}

/** What the group's chip says, from the connector's own row. */
function groupStateOf(row: Connector | undefined): ConnectorGroupState {
  if (!row) return 'available';
  return isConnectorError(row) ? 'error' : 'connected';
}

/** The rules of the mailbox, folded: read once, before choosing an account at Google. */
function MailboxRules({ t, owner }: { t: TextTranslator; owner: string }) {
  return (
    <Disclosure icon={Info} title={t(`${K}.how_it_works`)} surface="nested">
      <ul className="list-disc space-y-1.5 pl-5 text-sm text-muted-foreground">
        <li>{t(`${K}.rule_account`)}</li>
        <li>{t(`${K}.rule_sender`, { address: owner })}</li>
        <li>{t(`${K}.rule_others`)}</li>
        <li>{t(`${K}.rule_recipient`, { address: owner })}</li>
        <li>{t(`${K}.rule_alias`)}</li>
        <li>{t(`${K}.rule_files`)}</li>
      </ul>
    </Disclosure>
  );
}

interface MailboxStatusProps {
  t: TextTranslator;
  state: ConnectorGroupState;
  /** Whether connecting is offered: the operator's switch closes it. */
  offered: boolean;
  owner: string;
  /** The person's own Gmail could not be read when the mailbox was connected. */
  identityUnknown: boolean;
  reconnecting: boolean;
  onReconnect: () => void;
}

/** What the card says under its header: how to write, what is wrong, what is off. */
function MailboxStatus({
  t,
  state,
  offered,
  owner,
  identityUnknown,
  reconnecting,
  onReconnect,
}: MailboxStatusProps) {
  return (
    <>
      {state === 'connected' && offered && (
        <p className="mt-3 text-sm text-muted-foreground">
          {t(`${K}.connected_hint`, { address: owner })}
        </p>
      )}
      {state === 'error' && (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <p className="flex items-center gap-1.5 text-sm text-destructive">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            {t('settings.connectors.health.error_status')}
          </p>
          {offered && (
            <Button
              variant="default"
              size="sm"
              onClick={onReconnect}
              isLoading={reconnecting}
              className="gap-2"
            >
              <RefreshCw className="h-4 w-4" />
              {t('settings.connectors.health.reconnect')}
            </Button>
          )}
        </div>
      )}
      {!offered && <p className="mt-3 text-sm text-muted-foreground">{t(`${K}.switched_off`)}</p>}
      {/* Nothing is known to be wrong, only unchecked: a note, never an alert —
          whoever connected no Gmail of their own would read it for ever. */}
      {identityUnknown && (
        <p className="mt-3 flex items-start gap-1.5 text-sm text-muted-foreground">
          <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{t(`${K}.identity_unknown`)}</span>
        </p>
      )}
    </>
  );
}

interface MailboxCountsProps {
  t: TextTranslator;
  lng: Language;
  counts: LiaMailboxCounts;
  owner: string;
}

/**
 * What arrived in the mailbox since it was connected, counted by the server from its
 * own record. The e-mails that named the person's address without proving it are said
 * apart, and only when there are some: they are what explains an e-mail left unanswered.
 */
function MailboxCounts({ t, lng, counts, owner }: MailboxCountsProps) {
  const captionId = useId();
  const figures = [
    ['received', counts.received],
    ['answered', counts.answered],
    ['set_aside', counts.set_aside],
  ] as const;
  return (
    // A group named by its caption: a description list takes no name of its own.
    <div role="group" aria-labelledby={captionId} className="mt-3 space-y-1.5">
      <p id={captionId} className="text-xs text-muted-foreground">
        {t(`${K}.counts.since`)}
      </p>
      {/* A line that wraps entry by entry: three figures hold on a phone in any language. */}
      <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
        {figures.map(([key, value]) => (
          <div key={key} className="flex items-baseline gap-1.5">
            <dt className="text-muted-foreground">{t(`${K}.counts.${key}`)}</dt>
            <dd className="font-semibold tabular-nums">{formatNumber(value, lng)}</dd>
          </div>
        ))}
      </dl>
      {counts.unproven > 0 && (
        <p className="flex items-start gap-1.5 pt-1.5 text-sm text-muted-foreground">
          <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            {t(`${K}.counts.unproven`, {
              count: counts.unproven,
              formatted: formatNumber(counts.unproven, lng),
              address: owner,
            })}
          </span>
        </p>
      )}
    </div>
  );
}

interface MailboxCardProps extends MailboxStatusProps {
  row: Connector;
  lng: Language;
  /** What arrived in the mailbox; none until its own read answered. */
  counts: LiaMailboxCounts | null;
  onDisconnect: (connectorId: string) => void;
  disconnect: DisconnectState;
}

/** The connected mailbox: its address, its removal, what `MailboxStatus` says, its counts. */
function MailboxCard({ row, lng, counts, onDisconnect, disconnect, ...status }: MailboxCardProps) {
  const { t } = status;
  return (
    <div className="rounded-surface border bg-card p-4 [--lia-field-background:var(--color-background)]">
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-3">
          <span className="shrink-0">
            <ConnectorIcon connectorType={LIA_MAILBOX_CONNECTOR_TYPE} />
          </span>
          <div className="min-w-0">
            <div className="font-medium break-words">{t(`${K}.label`)}</div>
            <div className="text-sm text-muted-foreground break-all">
              {row.metadata?.oauth_account_email ?? ''}
            </div>
          </div>
        </div>
        {/* Busy, never disabled, while a disconnection runs; keyed, so the list's keeper
            hands the focus on when the card leaves (as `ConnectedConnectorCard`). */}
        <Button
          variant="ghost"
          size="icon"
          onClick={() => {
            if (!disconnect.disconnectRefused) onDisconnect(row.id);
          }}
          isLoading={disconnect.deleteLoading}
          aria-disabled={disconnect.disconnectRefused || undefined}
          {...focusKeyProps('disconnect', row.id)}
          className="shrink-0 text-destructive hover:text-destructive hover:bg-destructive/10"
          title={t('settings.connectors.google.disconnect')}
        >
          <Unplug className="h-4 w-4" />
        </Button>
      </div>
      <MailboxStatus {...status} />
      {counts && <MailboxCounts t={t} lng={lng} counts={counts} owner={status.owner} />}
    </div>
  );
}

interface ExistingMailConfirmProps {
  open: boolean;
  t: TextTranslator;
  onConfirm: () => void;
}

/**
 * Google returned an account whose mailbox already holds e-mails: it does not look like
 * one made for LIA, so connecting it is confirmed — or dropped.
 */
function ExistingMailConfirm({ open, t, onConfirm }: ExistingMailConfirmProps) {
  return (
    <AlertDialog
      open={open}
      onOpenChange={next => {
        if (!next) settleExistingMailConfirmation();
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t(`${K}.existing_mail.title`)}</AlertDialogTitle>
          <AlertDialogDescription>{t(`${K}.existing_mail.description`)}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction onClick={onConfirm}>
            {t(`${K}.existing_mail.confirm`)}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/** What the group shows, from the instance's verdicts and the connector's own row. */
function useMailboxPresence(connectors: Connector[]) {
  const { config } = useAppConfig();
  const mounted = capabilityMounted(config, 'lia_mailbox');
  const offered = capabilityAvailable(config, 'lia_mailbox');
  const row = mounted ? mailboxRow(connectors) : undefined;
  // A connected mailbox is the person's record, shown whatever the switch says; with
  // none, there is something to show only where connecting is offered.
  return { offered, row, shown: mounted && (row !== undefined || offered) };
}

interface MailboxContentProps {
  row: Connector | undefined;
  t: TextTranslator;
  lng: Language;
  offered: boolean;
  owner: string;
  /** The account's own address is not verified: LIA would have nowhere to write. */
  ownerUnverified: boolean;
  mailbox: LiaMailbox;
  onDisconnect: (connectorId: string) => void;
  disconnectState?: (connectorId: string) => DisconnectState;
}

/** The connected mailbox, or the offer to connect one. */
function MailboxContent({
  row,
  t,
  lng,
  offered,
  owner,
  ownerUnverified,
  mailbox,
  onDisconnect,
  disconnectState,
}: MailboxContentProps) {
  if (!row) {
    return (
      <AvailableConnectorCard
        connectorType={LIA_MAILBOX_CONNECTOR_TYPE}
        label={t(`${K}.label`)}
        description={t(`${K}.description`)}
        connectTitle={t(`${K}.connect`)}
        onConnect={() => void mailbox.connect(false)}
        // LIA writes to a VERIFIED address only: said before leaving for Google,
        // which would only say it on the way back.
        isBlocked={ownerUnverified}
        blockedMessage={t('settings.connectors.oauth_errors.owner_address_unverified')}
      />
    );
  }
  return (
    <MailboxCard
      row={row}
      t={t}
      lng={lng}
      state={groupStateOf(row)}
      offered={offered}
      owner={owner}
      counts={mailbox.view?.counts ?? null}
      identityUnknown={mailbox.view?.identity_check === 'unknown'}
      reconnecting={mailbox.connecting}
      onReconnect={() => void mailbox.connect(false)}
      onDisconnect={onDisconnect}
      disconnect={disconnectState?.(row.id) ?? IDLE}
    />
  );
}

export function LiaMailboxConnectorGroup({
  connectors,
  t,
  lng,
  onDisconnect,
  disconnectState,
}: LiaMailboxConnectorGroupProps) {
  const { offered, row, shown } = useMailboxPresence(connectors);
  const { user } = useAuth();
  const asked = useLiaMailboxStore(state => state.awaitingExistingMailConfirmation);
  const mailbox = useLiaMailbox({
    rowKey: row ? `${row.id}:${row.status}` : null,
    onConnectError: () => toast.error(t(`${K}.connect_error`)),
  });

  if (!shown) return null;

  const owner = user?.email ?? '';

  return (
    <>
      <AccordionItem
        value="lia-mailbox"
        className="border rounded-lg bg-background [--lia-field-background:var(--color-card)] px-3"
      >
        <AccordionTrigger className="text-sm font-medium gap-2 hover:no-underline py-3">
          <ConnectorGroupTrigger
            state={groupStateOf(row)}
            label={t(`${K}.group`)}
            count={1}
            icon={MailCheck}
            t={t}
          />
        </AccordionTrigger>
        <AccordionContent>
          <div className="space-y-3">
            <MailboxContent
              row={row}
              t={t}
              lng={lng}
              offered={offered}
              owner={owner}
              ownerUnverified={user?.is_verified === false}
              mailbox={mailbox}
              onDisconnect={onDisconnect}
              disconnectState={disconnectState}
            />
            <MailboxRules t={t} owner={owner} />
          </div>
        </AccordionContent>
      </AccordionItem>
      <ExistingMailConfirm
        open={asked && offered && !row}
        t={t}
        onConfirm={() => void mailbox.connect(true)}
      />
    </>
  );
}
