'use client';

/**
 * useAdminResidents — the accounts a model lives in, as an administrator reads and sets them
 * (spec 2026-12-22).
 *
 * One reading: every declared account, with its state, its rhythm and what it cost. Four
 * acts — declare an account or take it back, pause it, end its pause, wake it now — one at a
 * time and none optimistic: each answers the account's own row, which takes its place in the
 * list, and one the server did not confirm has the list read again, so that the screen shows
 * what the server holds, never what was asked of it.
 *
 * The list is a RECORD, read wherever the deployment has such accounts; waking one is the
 * ACT the operator's switch closes (ADR-280). The configuration is the layout's own read:
 * nothing is asked for it here.
 */

import { useCallback, useContext, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery, type UseApiQueryResult } from '@/hooks/useApiQuery';
import { AppConfigSeedContext } from '@/hooks/useAppConfig';
import { capabilityAvailable, capabilityMounted } from '@/lib/capability-availability';
import { readAnswer } from '@/lib/server-answer';
import {
  residentAdminListSchema,
  residentAdminRowSchema,
  residentSessionPageSchema,
  type ResidentAdminList,
  type ResidentAdminRow,
  type ResidentSessionPage,
} from '@/types/residents';

const COMPONENT = 'useAdminResidents';
const RESIDENTS_PATH = '/residents/admin';

/** A page of an account's journal: enough to read at a glance on a phone. */
const SESSIONS_PAGE_SIZE = 10;

/** `switch` declares the account or takes it back; the others are named as their routes. */
export type ResidentAct = 'switch' | 'pause' | 'resume' | 'wake';

/**
 * What an act came to: the server answered the account's new row; it confirmed nothing, and
 * the list is read again; or another act was on its way, and this one never left.
 */
export type ResidentActOutcome = 'done' | 'unconfirmed' | 'busy';

export interface UseAdminResidentsReturn {
  /** The deployment has such accounts; without them nothing is read. */
  mounted: boolean;
  /** The operator lets sessions start; without it none does, and no wake may be asked. */
  offered: boolean;
  /** Every declared account, in the order declared; undefined until a read lands. */
  residents: ResidentAdminRow[] | undefined;
  /** The last read failed: what is on screen, if anything, stays. */
  failed: boolean;
  refreshing: boolean;
  refetch: () => Promise<void>;
  /** The act on its way, if any, and the account it is for. */
  acting: { userId: string; act: ResidentAct } | null;
  setLivedIn: (userId: string, livedIn: boolean) => Promise<ResidentActOutcome>;
  pause: (userId: string, note: string) => Promise<ResidentActOutcome>;
  resume: (userId: string) => Promise<ResidentActOutcome>;
  wake: (userId: string) => Promise<ResidentActOutcome>;
}

/** What an act carries: the switch, or why the account is paused. */
type ActBody = { enabled: boolean } | { note: string | null };

/** The list with one account's row in its place, or at the end when it was just declared. */
function withRow(list: ResidentAdminList, row: ResidentAdminRow): ResidentAdminList {
  if (list.items.some(item => item.user_id === row.user_id)) {
    return { ...list, items: list.items.map(item => (item.user_id === row.user_id ? row : item)) };
  }
  return { items: [...list.items, row], total: list.total + 1 };
}

export function useAdminResidents(): UseAdminResidentsReturn {
  const config = useContext(AppConfigSeedContext);
  const mounted = capabilityMounted(config, 'resident');
  const { data, error, refreshing, refetch, acceptUpdate } = useApiQuery<ResidentAdminList>(
    RESIDENTS_PATH,
    { componentName: COMPONENT, decode: residentAdminListSchema, enabled: mounted }
  );
  const { mutate: put } = useApiMutation<ActBody>({ method: 'PUT', componentName: COMPONENT });
  const { mutate: post } = useApiMutation<ActBody>({ method: 'POST', componentName: COMPONENT });
  const [acting, setActing] = useState<UseAdminResidentsReturn['acting']>(null);
  // A ref beside the state: two presses of one render would both read « nothing on its way ».
  const inFlight = useRef(false);

  const send = useCallback(
    async (userId: string, act: ResidentAct, body?: ActBody): Promise<ResidentActOutcome> => {
      if (inFlight.current) return 'busy';
      inFlight.current = true;
      setActing({ userId, act });
      const account = `${RESIDENTS_PATH}/${userId}`;
      const [method, endpoint] =
        act === 'switch' ? (['PUT', account] as const) : (['POST', `${account}/${act}`] as const);
      try {
        const answer = await (method === 'PUT' ? put : post)(endpoint, body);
        const row = readAnswer(residentAdminRowSchema, answer, { method, endpoint });
        acceptUpdate(list => list && withRow(list, row));
        return 'done';
      } catch {
        // Logged, or reported to the server, where it failed: only the list can say what holds.
        void refetch();
        return 'unconfirmed';
      } finally {
        inFlight.current = false;
        setActing(null);
      }
    },
    [put, post, acceptUpdate, refetch]
  );

  return {
    mounted,
    offered: capabilityAvailable(config, 'resident'),
    residents: data?.items,
    failed: error !== null,
    refreshing,
    refetch,
    acting,
    setLivedIn: (userId, livedIn) => send(userId, 'switch', { enabled: livedIn }),
    pause: (userId, note) => send(userId, 'pause', { note: note.trim() || null }),
    resume: userId => send(userId, 'resume'),
    wake: userId => send(userId, 'wake'),
  };
}

/**
 * One page of the sessions an account ran, newest first, beside the exact total of them all.
 * Read again in place once the account's own row says that a session started or ended.
 */
export function useResidentSessions(
  resident: ResidentAdminRow,
  page: number
): UseApiQueryResult<ResidentSessionPage> {
  return useApiQuery<ResidentSessionPage>(`${RESIDENTS_PATH}/${resident.user_id}/sessions`, {
    componentName: COMPONENT,
    decode: residentSessionPageSchema,
    params: { page, page_size: SESSIONS_PAGE_SIZE },
    refreshOn: [resident.state === 'in_session', resident.last_ended_at],
  });
}
