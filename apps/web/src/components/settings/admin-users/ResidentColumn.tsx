'use client';

/**
 * The « autonomous account » column of the administrators' user table (spec 2026-12-22): which
 * accounts a model lives in, and the switch that hands an account over or takes it back.
 *
 * Handed back as pieces, like `useConfirm`: the table's render function places them and carries
 * none of their conditions. Where the deployment has no such accounts every piece is empty and
 * nothing is asked. While the list is unread no account is said to be the person's own.
 */

import { useMemo, type ReactNode } from 'react';
import { toast } from 'sonner';

import { RESIDENTS_KEYS } from '@/components/settings/residents/reading';
import { Badge } from '@/components/ui/badge';
import { InfoBox } from '@/components/ui/info-box';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { useConfirm } from '@/components/ui/use-confirm';
import { useAdminResidents } from '@/hooks/useAdminResidents';
import type { TextTranslator } from '@/i18n/types';
import { Bot } from '@/lib/icons';

const KEYS = `${RESIDENTS_KEYS}.switch`;

/** What the column reads of an account of the table. */
interface TableAccount {
  id: string;
  email: string;
  is_active: boolean;
  is_superuser: boolean;
  is_deleted: boolean;
  /** Over the account's whole life. */
  total_messages: number;
}

export interface ResidentColumn {
  header: ReactNode;
  /** Above the table: the list of these accounts could not be read. */
  notice: ReactNode;
  /** The switch's question, for the caller to render. */
  dialog: ReactNode;
  /** Beside the account's status. */
  badgeOf: (account: TableAccount) => ReactNode;
  cellOf: (account: TableAccount) => ReactNode;
}

const NOTHING = () => null;

/** No switch here: a dash for the eye, the reason for a screen reader. */
function NoSwitch({ reason }: { reason: string }) {
  return (
    <>
      <span className="text-muted-foreground" aria-hidden="true">
        —
      </span>
      <span className="sr-only">{reason}</span>
    </>
  );
}

export function useResidentColumn(t: TextTranslator): ResidentColumn {
  const { mounted, offered, residents, failed, refreshing, refetch, acting, setLivedIn } =
    useAdminResidents();
  const { confirm, confirmDialog } = useConfirm();
  const livedIn = useMemo(
    () => new Set(residents?.filter(row => row.enabled).map(row => row.user_id)),
    [residents]
  );

  if (!mounted) {
    return { header: null, notice: null, dialog: null, badgeOf: NOTHING, cellOf: NOTHING };
  }

  /** Whether a session starts once the account is handed over, or why none does. */
  const whatFollows = ({ id, is_active }: TableAccount): string => {
    if (!offered) return t(`${KEYS}.on_closed`);
    if (!is_active) return t(`${KEYS}.on_inactive`);
    // A pause outlives the switch: an account taken back while paused finds it again.
    const paused = residents?.some(row => row.user_id === id && row.paused_at !== null);
    return t(`${KEYS}.${paused ? 'on_paused' : 'on_first'}`);
  };

  /** What handing an account over means: one already used holds somebody's own things. */
  const whatItMeans = (account: TableAccount): string =>
    [
      t(`${KEYS}.on_meaning`),
      ...(account.total_messages > 0 ? [t(`${KEYS}.on_used`)] : []),
      whatFollows(account),
    ].join('\n\n');

  const change = async (account: TableAccount, on: boolean) => {
    if (acting !== null) return;
    const { id, email } = account;
    const act = on ? 'on' : 'off';
    const confirmed = await confirm({
      title: t(`${KEYS}.${act}_title`, { email }),
      description: on ? whatItMeans(account) : t(`${KEYS}.off_meaning`),
      confirmLabel: t(`${KEYS}.${act}_confirm`),
      destructive: false,
    });
    if (!confirmed) return;
    const outcome = await setLivedIn(id, on);
    if (outcome === 'done') toast.success(t(`${KEYS}.${act}_done`, { email }));
    if (outcome === 'unconfirmed') toast.error(t(`${RESIDENTS_KEYS}.failed`));
  };

  const switchOf = (account: TableAccount): ReactNode => {
    if (residents === undefined) {
      return failed ? (
        <NoSwitch reason={t(`${KEYS}.unread`)} />
      ) : (
        <Skeleton className="mx-auto h-5 w-9 rounded-full" />
      );
    }
    const on = livedIn.has(account.id);
    // One already lived in keeps its switch whatever it became: it can always be taken back.
    if (!on && (account.is_superuser || account.is_deleted)) {
      return <NoSwitch reason={t(`${KEYS}.not_offered`)} />;
    }
    return (
      <Switch
        checked={on}
        busy={acting?.userId === account.id}
        aria-disabled={acting !== null || undefined}
        aria-label={t(`${KEYS}.label`, { email: account.email })}
        onCheckedChange={next => void change(account, next)}
      />
    );
  };

  return {
    header: (
      <th
        scope="col"
        className="px-4 py-3 text-center text-xs font-medium uppercase tracking-wider text-muted-foreground"
      >
        {t(`${KEYS}.column`)}
      </th>
    ),
    notice: failed && (
      <InfoBox
        variant="error"
        role="alert"
        className="mb-4 flex flex-wrap items-center justify-between gap-3 text-sm"
      >
        <p className="min-w-0 flex-1 basis-60">{t(`${RESIDENTS_KEYS}.load_error`)}</p>
        <RetryButton size="sm" busy={refreshing} onRetry={() => void refetch()}>
          {t('common.retry')}
        </RetryButton>
      </InfoBox>
    ),
    dialog: confirmDialog,
    badgeOf: account =>
      livedIn.has(account.id) && (
        <Badge size="sm" className="ml-1" icon={<Bot className="h-3 w-3" aria-hidden="true" />}>
          {t(`${KEYS}.badge`)}
        </Badge>
      ),
    cellOf: account => (
      <td className="whitespace-nowrap px-4 py-3 text-center">{switchOf(account)}</td>
    ),
  };
}
