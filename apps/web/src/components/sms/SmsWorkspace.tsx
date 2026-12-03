'use client';

/**
 * SmsWorkspace — the « SMS » page (owner request 2026-10-31): the three views a
 * person uses on the SMS their phone forwards — consult them, block a sender,
 * erase — behind the header's « SMS », drawn like the other destinations, with
 * no settings panel behind them. How SMS reach LIA (the ingestion tokens, the
 * push, the assistant's access, the statistics) stays in Settings › SMS.
 *
 * Offered where the instance offers SMS now (`smsAvailable`, the operator's
 * switch included); elsewhere the page says so and reads nothing. Changes use
 * the existing command writer: one message is deleted by its explicit click,
 * other scopes are reviewed in `SmsConfirmation`. Views re-read in place
 * when a change lands (the source-owned `sms` resource).
 */
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useState, type ReactNode } from 'react';
import { MessageSquarePlus, MessageSquareText, Settings } from '@/lib/icons';

import { SmsArchiveErasure } from '@/components/sms/SmsArchiveErasure';
import { SmsArchiveSection } from '@/components/sms/SmsArchiveSection';
import { SmsArchiveActions } from '@/components/sms/SmsArchiveActions';
import { SmsBlockedSenders } from '@/components/sms/SmsBlockedSenders';
import { SmsComposeDialog } from '@/components/sms/SmsComposeDialog';
import { SmsConfirmation } from '@/components/sms/SmsConfirmation';
import { SmsErasureProvider } from '@/components/sms/SmsErasure';
import { SmsSendingProvider } from '@/components/sms/SmsSendingContext';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { SectionHeader } from '@/components/ui/section-header';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { useSmsBlockedSenders } from '@/hooks/useSmsBlockedSenders';
import { useSmsManagement } from '@/hooks/useSmsManagement';
import { useSmsSending } from '@/hooks/useSmsSending';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { publishApplicationResources } from '@/lib/application-resources';
import { settingsSectionHref } from '@/lib/settings-sections';
import { smsAvailable, smsSendingAvailable } from '@/lib/sms/availability';
import { accountTimezone } from '@/lib/account-timezone';
import type { SmsSendingStatus } from '@/types/sms';

/** A link's `?to=`: one number in E.164, prefilled in « New SMS » — never sent by itself. */
const LINK_LINE = /^\+[1-9]\d{6,14}$/;

/** What the page's heading is drawn from, for a frame that draws its own. */
export interface SmsHeading {
  title: string;
  /** « New SMS » (or the way to set sending up), when the page offers it. */
  primary: ReactNode;
  /** The re-read of the list, when the page offers it. */
  refresh: ReactNode;
}

export function SmsWorkspace({
  lng,
  heading,
}: {
  lng: Language;
  /**
   * Draws the heading where the page stands inside another frame (« Tools », whose row
   * carries a page's actions); left out, the page draws its own title and actions.
   */
  heading?: (parts: SmsHeading) => ReactNode;
}) {
  const { t } = useTranslation(lng, 'translation');
  const { config } = useAppConfig();
  const { user } = useAuth();
  const offered = smsAvailable(config);
  const owner = user?.id;
  // Sending switched off reads no status: nothing of it is offered on the page.
  const sending = useSmsSending(smsSendingAvailable(config) && !!owner);
  const status = sending.status.data;
  const to = useLinkedLine();
  const [composing, setComposing] = useState(to !== null);
  // The page's acts need the section offered and an account to act for.
  const account = offered ? owner : undefined;
  const primary = account ? (
    <NewSmsAction lng={lng} status={status} onOpen={() => setComposing(true)} />
  ) : null;
  const refresh = account ? (
    <SmsArchiveActions onRefresh={() => publishApplicationResources(account, new Set(['sms']))} />
  ) : null;
  return (
    <SmsSendingProvider value={status}>
      <div className="min-w-0 space-y-6">
        <SmsHead lng={lng} heading={heading} primary={primary} refresh={refresh} />
        {offered ? (
          <SmsViews key={owner ?? 'signed-out'} lng={lng} />
        ) : (
          config && <EmptyState icon={MessageSquareText} description={t('sms.not_offered')} />
        )}
        {status?.enabled && (
          <SmsComposeDialog
            lng={lng}
            open={composing}
            onOpenChange={setComposing}
            status={status}
            initialRecipients={to ? [{ line: to, name: to }] : undefined}
          />
        )}
      </div>
    </SmsSendingProvider>
  );
}

/** The number a link names (`?to=`), when it is one line in E.164. */
function useLinkedLine(): string | null {
  const linked = useSearchParams().get('to');
  return linked && LINK_LINE.test(linked) ? linked : null;
}

/**
 * The page's heading: the frame's own where the page stands inside one (« Tools »), the
 * page's title and its actions otherwise. The actions exist only for an account that may act.
 */
function SmsHead({
  lng,
  heading,
  primary,
  refresh,
}: {
  lng: Language;
  heading: ((parts: SmsHeading) => ReactNode) | undefined;
  primary: ReactNode;
  refresh: ReactNode;
}) {
  const { t } = useTranslation(lng, 'translation');
  if (heading) return <>{heading({ title: t('sms.title'), primary, refresh })}</>;
  return (
    <SectionHeader
      level={1}
      icon={MessageSquareText}
      title={t('sms.title')}
      description={t('sms.description')}
      actions={
        refresh ? (
          <div className="flex flex-wrap items-center gap-2">
            {primary}
            {refresh}
          </div>
        ) : null
      }
    />
  );
}

/** « New SMS » while sending is set up; until then, the way to set it up. */
function NewSmsAction({
  lng,
  status,
  onOpen,
}: {
  lng: Language;
  status: SmsSendingStatus | undefined;
  onOpen: () => void;
}) {
  const { t } = useTranslation(lng, 'translation');
  if (!status?.offered) return null;
  if (!status.enabled)
    return (
      // The section-level CTA in this state (ADR-207): solid, like « New SMS » once set up.
      <Button asChild>
        <Link href={settingsSectionHref(lng, 'sms')}>
          <Settings className="h-4 w-4" aria-hidden="true" />
          {t('sms.send.setup_action')}
        </Link>
      </Button>
    );
  return (
    <Button type="button" onClick={onOpen}>
      <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
      {t('sms.send.new_action')}
    </Button>
  );
}

function SmsViews({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng, 'translation');
  const { user } = useAuth();
  const blocked = useSmsBlockedSenders();
  const actions = useSmsManagement();
  return (
    <div className="min-w-0 space-y-4" aria-busy={actions.busy || undefined}>
      {(blocked.blocks.error || actions.error) && (
        <p role="alert" className="text-sm text-destructive">
          {t('sms.unavailable')}
        </p>
      )}
      {actions.uncertain && (
        <p role="alert" className="text-sm text-destructive">
          {t('sms.unknown_result')}
        </p>
      )}
      <SmsErasureProvider
        value={{
          busy: actions.busy,
          request: scope => {
            if ('message_ids' in scope) void actions.eraseMessage(scope.message_ids[0]);
            else void actions.propose('sms_messages.delete', scope);
          },
        }}
      >
        <SmsArchiveSection lng={lng} />
      </SmsErasureProvider>
      <SmsBlockedSenders blocked={blocked} actions={actions} />
      <SmsArchiveErasure actions={actions} timezone={accountTimezone(user)} />
      <SmsConfirmation actions={actions} />
    </div>
  );
}
