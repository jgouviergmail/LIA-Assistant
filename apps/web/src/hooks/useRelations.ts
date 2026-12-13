'use client';

/**
 * useRelations — the personal CRM (N-09 + favorites).
 *
 * Two read hooks over the `/relations` API (overview + one relationship's
 * 360° detail) and the ONE write verb of the CRM: the favorites star.
 * `toggleFavorite` is optimistic — the star flips locally at once, the
 * PUT/DELETE runs behind, and a failure flips it back (the peers-hook
 * doctrine: verbs return `{ ok }`, never leave state to a post-await read).
 */

import { useCallback, useContext, useEffect, useRef, useState } from 'react';

import { apiClient } from '@/lib/api-client';
import { AuthContext } from '@/lib/auth';
import { relationReadEndpoint, relationQuerySeparator } from '@/lib/relations-routing';
import { tryReadAnswer } from '@/lib/server-answer';
import { z } from '@/lib/zod';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useApplicationAccountState } from '@/hooks/useApplicationAccountState';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import type { LLMUsage } from '@/types/llm-usage';
import type { SmsLine } from '@/types/sms';

/** How the relationship key was matched — honesty over false precision. */
export type IdentityConfidence = 'exact' | 'normalized';

export interface RelationOpenLoop {
  id: string;
  subject: string;
  direction: string;
  due_hint: string | null;
  days_open: number;
  /** When the commitment was recorded (ISO 8601 UTC) — the card titles it with it. */
  opened_at: string;
}

export interface RelationCall {
  id: string;
  objective: string;
  outcome: string | null;
  summary: string | null;
  created_at: string;
}

export interface RelationMemory {
  id: string;
  content: string;
  /** When the memory was kept (ISO 8601 UTC) — the card titles it with it. */
  created_at: string;
}

/** Direction of a relayed message, relative to the CRM's owner. */
export type PeerMessageDirection = 'received' | 'sent';

export interface RelationPeerMessage {
  id: string;
  direction: PeerMessageDirection;
  /**
   * Delivered text — null whenever it is not ours to show: a message we SENT
   * left no copy on our side (the relay scrubs it on delivery), and a received
   * one loses its text if the conversation was reset. The exchange itself is
   * never lost, so a count never promises text that cannot be displayed.
   */
  content: string | null;
  occurred_at: string;
}

export interface RelationSummary {
  display_name: string;
  identity_confidence: IdentityConfidence;
  open_loops_count: number;
  calls_count: number;
  /** Messages relayed both ways with this person (peers bridge). */
  peer_messages_count: number;
  sms_count?: number;
  last_interaction_at: string | null;
  /** Starred by the user — persisted server-side, survives signal expiry. */
  is_favorite: boolean;
  /** Also a connected LIA user (peers program bridge, read-only). */
  is_peer: boolean;
}

export interface RelationShare {
  /** calendar | task — raw, resolved against the shared label table. */
  domain: string;
  /** availability | details | titles. */
  level: string;
}

/**
 * The LIA connection behind a relationship (peers bridge, read-only).
 *
 * Both directions are stated on purpose: a one-sided view of a two-sided
 * arrangement is misleading. Sharing is granted and revoked in the
 * Connections settings — this panel never writes.
 */
export interface RelationPeerLink {
  connected_since: string | null;
  shared_by_me: RelationShare[];
  shared_with_me: RelationShare[];
}

export interface RelationsOverview {
  sms_available?: boolean;
  relations: RelationSummary[];
  /** Exact number found before the page cap — the list states what it left out. */
  relations_total: number;
  /**
   * Whether this account wants the daily relationship debrief.
   *
   * OPTIONAL on purpose, like `merged_from`: the front can ship before the API
   * that returns it, and absent must read as ON — which is the default the
   * column carries.
   */
  debrief_enabled?: boolean;
}

export interface RelationDetail {
  display_name: string;
  identity_confidence: IdentityConfidence;
  /**
   * Every section ships a PAGE plus its exact TOTAL. The page is capped
   * server-side; the total never is, so the panel can state what it is not
   * showing instead of truncating in silence.
   */
  open_loops: RelationOpenLoop[];
  open_loops_total: number;
  recent_calls: RelationCall[];
  recent_calls_total: number;
  memories: RelationMemory[];
  memories_total: number;
  peer_messages: RelationPeerMessage[];
  peer_messages_total: number;
  sms?: SmsLine[];
  sms_total?: number;
  sms_available?: boolean;
  /** Present only while an ACCEPTED connection exists. */
  peer_link: RelationPeerLink | null;
  is_favorite: boolean;
  is_peer: boolean;
  /** Relationships merged INTO this one, as they were displayed before.
   * Shown so a merge is visible and undoable — one nobody can see is one
   * nobody can correct.
   *
   * OPTIONAL on purpose: the front can ship before the API that returns it,
   * and a panel that crashes on a missing key would take the whole card down
   * with it. Absent reads as "no merge", which is what an older API means. */
  merged_from?: string[];
}

export function useRelationsOverview() {
  // No `initialData`: `data === undefined` is what distinguishes the FIRST
  // load from a refetch, and starring refetches. Seeded with an empty bundle,
  // the two were indistinguishable and the page swapped the whole list for a
  // spinner on every star — wiping the toolbar the user was typing in.
  const { data, loading, refreshing, error, refetch, ownerId, isCurrent } =
    useApplicationAccountQuery<RelationsOverview>('/relations', 'RelationsOverview');
  // Optimistic star state: name -> flipped value, cleared on refetch/failure.
  const [overrides, setOverrides] = useApplicationAccountState<Record<string, boolean>>(
    ownerId,
    {}
  );
  const refreshGeneration = useRef(0);
  const put = useApiMutation({ method: 'PUT', componentName: 'RelationsFavorite' });
  const del = useApiMutation({ method: 'DELETE', componentName: 'RelationsFavorite' });

  const toggleFavorite = useCallback(
    async (name: string, nextValue: boolean): Promise<{ ok: boolean }> => {
      if (!isCurrent()) return { ok: false };
      const generation = refreshGeneration.current;
      setOverrides(previous => ({ ...previous, [name]: nextValue }));
      try {
        const endpoint = `/relations/favorites/${encodeURIComponent(name)}`;
        if (nextValue) {
          await put.mutate(endpoint);
        } else {
          await del.mutate(endpoint);
        }
        // Reconcile: once the fresh overview lands it carries the server
        // truth — dropping the override then lets any LATER server-side
        // change (another tab, another device) show through again.
        void refetch()
          .then(() => {
            if (isCurrent() && generation === refreshGeneration.current) {
              setOverrides(previous => {
                const next = { ...previous };
                delete next[name];
                return next;
              });
            }
          })
          .catch(() => {});
        return { ok: true };
      } catch {
        // Roll the optimistic flip back — the server said no.
        if (isCurrent() && generation === refreshGeneration.current) {
          setOverrides(previous => {
            const next = { ...previous };
            delete next[name];
            return next;
          });
        }
        return { ok: false };
      }
    },
    [put, del, refetch, isCurrent, setOverrides]
  );

  // Optimistic switch state, same doctrine as the star: it flips locally at
  // once and rolls back when the server says no.
  const [debriefOverride, setDebriefOverride] = useApplicationAccountState<boolean | null>(
    ownerId,
    null
  );
  const releaseOverrides = useCallback(() => {
    refreshGeneration.current += 1;
    setOverrides({});
    setDebriefOverride(null);
  }, [setOverrides, setDebriefOverride]);
  useApplicationResourceSync(ownerId, 'relations', refetch, releaseOverrides);
  useApplicationResourceSync(ownerId, 'sms', refetch, releaseOverrides);
  const patchSettings = useApiMutation<{ debrief_enabled: boolean }, { debrief_enabled: boolean }>({
    method: 'PATCH',
    componentName: 'RelationSettings',
  });

  const setDebriefEnabled = useCallback(
    async (nextValue: boolean): Promise<{ ok: boolean }> => {
      if (!isCurrent()) return { ok: false };
      const generation = refreshGeneration.current;
      setDebriefOverride(nextValue);
      try {
        const stored = await patchSettings.mutate('/relations/settings', {
          debrief_enabled: nextValue,
        });
        // Adopt what the server STORED, not what was sent: a value it refused
        // must show through rather than be painted over locally.
        if (stored && isCurrent() && generation === refreshGeneration.current)
          setDebriefOverride(stored.debrief_enabled);
        return { ok: true };
      } catch {
        if (isCurrent() && generation === refreshGeneration.current) setDebriefOverride(null);
        return { ok: false };
      }
    },
    [patchSettings, isCurrent, setDebriefOverride]
  );

  const relations = (data?.relations ?? []).map(relation =>
    relation.display_name in overrides
      ? { ...relation, is_favorite: overrides[relation.display_name] }
      : relation
  );

  return {
    relations,
    // Zero until the first answer — never a claim we cannot back.
    relationsTotal: data?.relations_total ?? 0,
    smsAvailable: data?.sms_available,
    // Any read in flight, a re-read of the shown list included (`aria-busy`).
    loading: loading || refreshing,
    // Monotone: `useApiQuery` only ever sets `data`, so this flips to false at
    // the first answer and stays there. Refreshes are announced, not staged.
    initialLoading: data === undefined && loading,
    error: !!error,
    // Absent reads as ON — the column's own default, and what an older API means.
    debriefEnabled: debriefOverride ?? data?.debrief_enabled ?? true,
    setDebriefEnabled,
    toggleFavorite,
    // Exposed so a merge can bring the list back in sync: two cards become
    // one, and the page holds the only copy of that list.
    refetch,
  };
}

/**
 * Per-section outcome of the provider-backed half of the 360° view.
 *
 * `not_requested` is a THIRD answer beside "found nothing" and "could not
 * look": the caller excluded the section, so it was never fetched and is
 * neither a result nor a gap. This page always asks for all three, so it never
 * arrives here — the member exists because the debrief DOES narrow, and a
 * status the type cannot represent is a lie the compiler stops checking.
 */
export type ContextStatus =
  | 'ok'
  | 'empty'
  | 'not_configured'
  | 'error'
  | 'no_address'
  | 'not_requested';

export interface ContactValue {
  value: string;
  label: string | null;
}

/**
 * The address-book entry, in full.
 *
 * Everything the provider stored — a CRM card showing two fields out of ten is
 * a card the reader stops trusting. Parity is uneven and the payload says so by
 * omission: names, emails, phones, postal addresses, birthday, biography and
 * organization come from all three providers; `relations`, `links`,
 * `important_dates` and `messaging` exist only on Google, and come back empty
 * elsewhere. The photo is not carried here: it travels by the face's door
 * (`GET /relations/face`, `useRelationFace`), owner decision 2026-12-05.
 */
export interface ContactCard {
  display_name: string;
  nickname: string | null;
  organization: string | null;
  occupation: string | null;
  /** `YYYY-MM-DD`, `--MM-DD` when no year was stored, or the provider's text. */
  birthday: string | null;
  biography: string | null;
  emails: ContactValue[];
  phones: ContactValue[];
  addresses: ContactValue[];
  relations: ContactValue[];
  links: ContactValue[];
  /** Same date notation as `birthday`. */
  important_dates: ContactValue[];
  messaging: ContactValue[];
}

export interface ExchangedEmail {
  classification?: import('@/lib/content-classification').ContentClassification | null;
  /** Where the message stands in its conversation, when the mailbox could tell (ADR-379). */
  reply_state?: import('@/lib/mail-reply-state').ReplyState | null;
  id: string;
  direction: PeerMessageDirection;
  subject: string;
  occurred_at: string | null;
  /** First words of the message — the preview the provider returns with the
   * search, capped server-side. Null when it returned none: render nothing
   * rather than an empty line, which would read as "this message was blank". */
  excerpt: string | null;
}

export interface SharedEvent {
  classification?: import('@/lib/content-classification').ContentClassification | null;
  id: string;
  summary: string;
  starts_at: string | null;
  /** Null rather than guessed — a meeting with an invented duration is a claim. */
  ends_at: string | null;
  is_past: boolean;
  /** The person's part in this meeting. */
  role: 'organizer' | 'attendee';
  /** False when the provider exposes no organizer at all (Apple): the split
   * must then read UNKNOWN rather than "organized nothing". */
  organizer_known: boolean;
}

export interface ContextSection {
  status: ContextStatus;
  from_cache: boolean;
  generated_at: string;
  contact: ContactCard | null;
  emails: ExchangedEmail[];
  events: SharedEvent[];
  /**
   * Meetings only: the window held more events than one read takes, so what is
   * shown was found in part of it (ADR-185). Absent in a cache written before it.
   */
  truncated?: boolean;
}

export interface RelationContext {
  contact: ContextSection;
  emails: ContextSection;
  events: ContextSection;
  /** How many addresses of the card the mail/event lookups actually used. */
  addresses_used: number;
  /** Half-window in days scanned for shared events — stated, never a total. */
  window_days: number;
  /** How far back mail was searched — wider than the event window. */
  email_window_days: number;
}

/**
 * The provider-backed sections of one relationship (Bloc C).
 *
 * A SEPARATE query from the 360° detail on purpose: it reaches the connectors,
 * so it is slower and fails differently. The detail must render immediately
 * and these sections fill in behind it — never the reverse.
 */
export function useRelationContext(name: string | null) {
  const endpoint = name ? relationReadEndpoint(name, 'context') : '';
  const {
    data,
    loading,
    refreshing: rereading,
    error,
    setData,
    refetch,
    ownerId,
    isCurrent,
  } = useApplicationAccountQuery<RelationContext>(endpoint, 'RelationContext', !!name);
  const { lifetime: targetLifetime, isCurrent: isTargetCurrent } = useApplicationAccountLifetime(
    ownerId && endpoint ? `${ownerId}:${endpoint}` : undefined
  );
  // WHICH sections are being re-read, not merely "something is". Three
  // spinners turning because the reader pressed one of them claims work that
  // is not happening.
  const [refreshing, setRefreshing] = useApplicationAccountState<string[]>(
    targetLifetime.ownerId,
    []
  );
  const refreshGeneration = useRef(0);
  const rereadCached = useCallback(async () => {
    refreshGeneration.current += 1;
    await refetch();
  }, [refetch]);
  const release = useCallback(() => {}, []);
  useApplicationResourceSync(ownerId, 'relations', rereadCached, release);

  /**
   * Ask the server to look again, for the given sections.
   *
   * A ONE-SHOT imperative read, deliberately not part of the query key: with
   * `?refresh=` baked into the endpoint, every later refetch of that mounted
   * panel would keep bypassing the cache — a control meant to be pressed once
   * would silently become "never use the cache again", and each press would
   * spend provider quota for good.
   */
  const refreshSections = useCallback(
    async (sections: string[]) => {
      if (!endpoint || sections.length === 0 || !isCurrent() || !isTargetCurrent()) return;
      const generation = refreshGeneration.current;
      setRefreshing(sections);
      try {
        const fresh = await apiClient.get<RelationContext>(
          `${endpoint}${relationQuerySeparator(endpoint)}refresh=${sections.join(',')}`
        );
        if (isCurrent() && isTargetCurrent() && generation === refreshGeneration.current)
          setData(fresh);
      } catch {
        // A failed refresh leaves the current answer standing: replacing it
        // with nothing would turn "could not look again" into "found nothing".
      } finally {
        setRefreshing([]);
      }
    },
    [endpoint, isCurrent, isTargetCurrent, setData, setRefreshing]
  );

  return {
    context: name ? (data ?? null) : null,
    // Any read in flight: a first load, a re-read of the shown context, a
    // section asked again (the debrief's build waits for all three).
    loading: loading || rereading || refreshing.length > 0,
    /** The sections currently being re-read — never "something, somewhere". */
    refreshing,
    error: !!error,
    refreshSections,
  };
}

export function useRelationDetail(name: string | null) {
  const { data, loading, error, refetch, ownerId } = useApplicationAccountQuery<RelationDetail>(
    name ? relationReadEndpoint(name) : '',
    'RelationDetail',
    !!name
  );
  const release = useCallback(() => {}, []);
  useApplicationResourceSync(ownerId, 'relations', refetch, release);
  useApplicationResourceSync(ownerId, 'sms', refetch, release);
  // No `initialLoading` here, deliberately: this query is KEYED ON A PERSON,
  // and `useApiQuery` keeps the previous `data` while the next one loads. A
  // monotone first-load flag would therefore render the PREVIOUS person's
  // commitments under the new name. Staging on `loading` is the correct
  // behaviour for this panel (see RelationDetailPanel): it is true for a NEW
  // person's read from its very first render, and never for a re-read of the
  // same person, which keeps the panel, its open editors and the focus.
  return { detail: data ?? null, loading, error: !!error, refetch };
}

/**
 * Declare that two relationships are the same person — and undo it.
 *
 * Manual by design: folding already groups what is literally the same
 * spelling, and only the user can know that a raw phone number and a name are
 * one person. Nothing is rewritten in the sources, so a merge is one row and
 * undoing it is deleting that row.
 *
 * Both verbs return `{ ok }` rather than leaving the caller to read state
 * after an await — the peers-hook doctrine, so a failed merge cannot look
 * like a successful one.
 */
export function useRelationMerge() {
  const post = useApiMutation<{ source: string; target: string }, void>({
    method: 'POST',
    componentName: 'RelationMerge',
  });
  const del = useApiMutation({ method: 'DELETE', componentName: 'RelationMerge' });

  const merge = useCallback(
    async (source: string, target: string): Promise<{ ok: boolean }> => {
      try {
        await post.mutate('/relations/merges', { source, target });
        return { ok: true };
      } catch {
        return { ok: false };
      }
    },
    [post]
  );

  const split = useCallback(
    async (name: string): Promise<{ ok: boolean }> => {
      try {
        await del.mutate(`/relations/merges/${encodeURIComponent(name)}`);
        return { ok: true };
      } catch {
        return { ok: false };
      }
    },
    [del]
  );

  return { merge, split, busy: post.loading || del.loading };
}

// =============================================================================
// The 360° scope — what a "point 360°" is allowed to read
// =============================================================================

/** A source the 360° may draw from — mirrors the backend enum exactly. */
export const OVERVIEW_SECTIONS = [
  'contact',
  'open_loops',
  'calls',
  'memories',
  'peer_messages',
  'sms',
  'emails',
  'events',
] as const;
export type OverviewSection = (typeof OVERVIEW_SECTIONS)[number];

export const OVERVIEW_DIRECTIONS = ['received', 'sent'] as const;
export type OverviewDirection = (typeof OVERVIEW_DIRECTIONS)[number];

export const OVERVIEW_ROLES = ['attendee', 'organizer'] as const;
export type OverviewRole = (typeof OVERVIEW_ROLES)[number];

/**
 * The scope one 360° point applies.
 *
 * Every field is a set of INCLUSIONS: an empty list means "not part of my
 * 360°", never "everything". Silence must not be generous here — a scope that
 * grew when the reader cleared it would spend provider quota they just asked
 * to save.
 */
export interface RelationOverviewScope {
  sections: OverviewSection[];
  directions: OverviewDirection[];
  roles: OverviewRole[];
  max_items: number;
}

/**
 * Read the stored scope, and write it back before opening the chat.
 *
 * The 360° request leaves the browser as a chat `?intent=`, which carries text
 * and nothing else. Letting the planner infer the scope from that prose would
 * make the reader's selection a HINT; saving it server-side FIRST is what makes
 * it a guarantee. `save` therefore resolves before the caller navigates — a
 * fire-and-forget write would race the tool that reads it.
 */
export function useOverviewScope() {
  const { data, loading, setData, ownerId, isCurrent, refetch } =
    useApplicationAccountQuery<RelationOverviewScope>(
      '/relations/overview-scope',
      'RelationOverviewScope'
    );
  const refreshGeneration = useRef(0);
  const release = useCallback(() => {
    refreshGeneration.current += 1;
  }, []);
  useApplicationResourceSync(ownerId, 'relations', refetch, release);
  const { mutate, loading: saving } = useApiMutation<RelationOverviewScope, RelationOverviewScope>({
    method: 'PUT',
    componentName: 'RelationOverviewScope',
  });

  const save = useCallback(
    async (scope: RelationOverviewScope): Promise<boolean> => {
      if (!isCurrent()) return false;
      const generation = refreshGeneration.current;
      const saved = await mutate('/relations/overview-scope', scope);
      if (!saved || !isCurrent() || generation !== refreshGeneration.current) return false;
      // The server echoes what it stored; adopting THAT rather than what was
      // sent means a value it clamped is what the panel shows next time.
      setData(saved);
      return true;
    },
    [mutate, setData, isCurrent]
  );

  return { scope: data ?? null, loading, saving, save };
}

// =============================================================================
// The daily relationship debrief
// =============================================================================

/** What the API says about one relationship's debrief. */
export type DebriefStatus =
  | 'absent'
  | 'building'
  | 'ready'
  | 'stale'
  | 'failed'
  | 'empty'
  | 'disabled';

/** The synthesis itself, written by the model in the reader's language. */
export interface DebriefBody {
  headline: string;
  where_we_stand: string;
  open_points: string[];
  suggested_next_step: string | null;
  notable_facts: string[];
}

/**
 * One relationship's debrief, with everything that makes it honest.
 *
 * `body` survives a FAILED status on purpose: a refresh that failed must leave
 * the previous synthesis standing, because "I could not refresh this" and
 * "there is nothing" are different answers and only the first is true.
 */
export interface RelationDebrief {
  status: DebriefStatus;
  person: string;
  body: DebriefBody | null;
  /** When the WORDS were written — never when they were read. */
  generated_at: string | null;
  /** The reader's local date this debrief belongs to. */
  generated_for: string | null;
  sections_used: string[];
  /** Sources asked for that could not be read — stated, never implied away. */
  unavailable: string[];
  /**
   * What the call that wrote this body cost.
   *
   * `null` — never zeros — when the row cannot say: a cost of 0 is a claim,
   * and a debrief written before this was recorded made none. Optional so the
   * front can ship before the API that returns it.
   */
  usage?: LLMUsage | null;
  /** Whether asking again would do anything right now. */
  can_rebuild: boolean;
}

/**
 * Read a relationship's debrief, and build it when nothing stands yet.
 *
 * The GET never builds, so it is safe on every mount. The POST is issued ONCE,
 * and only after `providerReady` — the provider-backed sections of the card
 * resolve first, so the debrief reads their warm caches instead of racing them
 * and paying the external quota twice.
 *
 * An automatic build happens only from `absent`. A FAILED debrief is NOT
 * retried on sight: that would turn a cooldown into a loop, and the reader has
 * an explicit control for it.
 */
export function useRelationDebrief(
  name: string | null,
  { enabled, providerReady }: { enabled: boolean; providerReady: boolean }
) {
  const endpoint = name ? relationReadEndpoint(name, 'debrief') : '';
  const { data, loading, refreshing, setData, refetch, ownerId, isCurrent, lifetime } =
    useApplicationAccountQuery<RelationDebrief>(endpoint, 'RelationDebrief', !!name && enabled);
  const { lifetime: targetLifetime, isCurrent: isTargetCurrent } = useApplicationAccountLifetime(
    ownerId && endpoint ? `${ownerId}:${endpoint}` : undefined
  );
  const [building, setBuilding] = useApplicationAccountState(targetLifetime.ownerId, false);
  // One automatic attempt per person, ever: a re-render, a refetch or a failed
  // build must not each buy another LLM call.
  const attempted = useRef<string | null>(null);
  const refreshGeneration = useRef(0);

  const run = useCallback(
    async (force: boolean) => {
      if (!endpoint || !enabled || !isCurrent() || !isTargetCurrent()) return;
      const generation = refreshGeneration.current;
      setBuilding(true);
      try {
        const fresh = await apiClient.post<RelationDebrief>(
          force ? `${endpoint}${relationQuerySeparator(endpoint)}force=true` : endpoint
        );
        if (isCurrent() && isTargetCurrent() && generation === refreshGeneration.current)
          setData(fresh);
      } catch {
        // A failed build leaves the current answer standing: replacing it with
        // nothing would turn "could not build" into "there is nothing".
      } finally {
        setBuilding(false);
      }
    },
    [endpoint, enabled, isCurrent, isTargetCurrent, setData, setBuilding]
  );

  // Whether a read for THIS name has been seen to run at all.
  //
  // A build decided on somebody else's status fires before the provider
  // sections have refilled their caches — the exact double spend
  // `providerReady` exists to prevent. `useApiQuery` raises `loading` from the
  // render that changes the request, yet a re-read of a known name (the panel
  // enabled again) is a refresh that raises only `refreshing`, inside its own
  // effect. Observing the read CYCLE covers both: the flag is cleared when the
  // name changes, raised by any read, and the build waits for it and for the
  // read to land.
  const reading = loading || refreshing;
  const sawLoad = useRef(false);

  // Declared FIRST so it runs before the build effect in the same flush.
  useEffect(() => {
    sawLoad.current = false;
    attempted.current = null;
  }, [name, lifetime]);

  const rereadStored = useCallback(async () => {
    // A native grouping/settings/build hint is a read, never a new paid attempt.
    attempted.current = name;
    refreshGeneration.current += 1;
    await refetch();
  }, [name, refetch]);
  const release = useCallback(() => {}, []);
  useApplicationResourceSync(ownerId, 'relations', rereadStored, release);
  useApplicationResourceSync(ownerId, 'sms', rereadStored, release);

  useEffect(() => {
    if (reading) sawLoad.current = true;
  }, [reading]);

  useEffect(() => {
    if (!name || !enabled || !providerReady || reading || !data) return;
    if (!sawLoad.current) return;
    if (data.status !== 'absent') return;
    if (attempted.current === name) return;
    attempted.current = name;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) void run(false);
    });
    return () => {
      cancelled = true;
    };
  }, [name, enabled, providerReady, reading, data, run]);

  return {
    debrief: data ?? null,
    /** True while the first read has not landed — never during a rebuild. */
    loading: loading && data === undefined,
    /** True while THIS tab is building; the panel announces, never unmounts. */
    building: building || data?.status === 'building',
    rebuild: useCallback(() => run(true), [run]),
  };
}

/**
 * What a relationship's card shows of its contact (owner requests 2026-12-05, 2026-12-11).
 *
 * Read from the person's own address book, through the card's own verified match: the job
 * line (`contactJobLine`) and the photo. Every field null is an answer — no contacts
 * connector, nobody by that name, nothing stored — and the card then keeps its initials.
 */
export interface RelationFace {
  organization: string | null;
  occupation: string | null;
  /** The photo as a `data:` URL, null when the address book holds none. */
  photo: string | null;
}

/** The face as the API sends it: the photo's bytes in base64 with the type they say. */
const relationFaceSchema = z.object({
  organization: z.string().nullable(),
  occupation: z.string().nullable(),
  photo: z.object({ mime_type: z.string(), data: z.string() }).nullable(),
});

const RELATION_FACE_ENDPOINT = '/relations/face';

/** Only a picture is a face: anything else is no photo. */
function photoSource(photo: z.infer<typeof relationFaceSchema>['photo']): string | null {
  if (!photo || !photo.mime_type.startsWith('image/') || !photo.data) return null;
  return `data:${photo.mime_type};base64,${photo.data}`;
}

/**
 * The faces asked during this page's life, by account and name: each asked once and kept in
 * memory alone (the API answers `no-store`). A failed read leaves the entry, so the next card
 * to show that person asks again; an answer the page refused is said once and kept.
 */
const relationFaces = new Map<string, Promise<RelationFace | null>>();

function readRelationFace(key: string, name: string): Promise<RelationFace | null> {
  const known = relationFaces.get(key);
  if (known) return known;
  const read = apiClient.get<unknown>(RELATION_FACE_ENDPOINT, { params: { name } }).then(
    answer => {
      const face = tryReadAnswer(relationFaceSchema, answer, {
        method: 'GET',
        endpoint: RELATION_FACE_ENDPOINT,
      });
      if (!face) return null;
      return {
        organization: face.organization,
        occupation: face.occupation,
        photo: photoSource(face.photo),
      };
    },
    () => {
      relationFaces.delete(key);
      return null;
    }
  );
  relationFaces.set(key, read);
  return read;
}

/**
 * The face of one relationship (owner requests 2026-12-05, 2026-12-11), or null while it is
 * unknown: the initials stay and no job line is written.
 *
 * Asked once its card is on screen (`visible`), through the API — no provider address reaches
 * the page — and kept for the page's life: a list scrolled back and forth asks each face once,
 * a card and its detail share it. The job line rides the photo's read: it costs no provider
 * call of its own.
 *
 * @param name - The relationship as the CRM displays it.
 * @param visible - Its card is on screen.
 */
export function useRelationFace(name: string, visible: boolean): RelationFace | null {
  // Read without demanding a session: a card drawn outside one (a preview) keeps its initials.
  const owner = useContext(AuthContext)?.user?.id;
  const key = owner ? JSON.stringify([owner, name]) : null;
  const [shown, setShown] = useState<{ key: string; face: RelationFace | null } | null>(null);
  useEffect(() => {
    if (!key || !visible) return;
    let live = true;
    void readRelationFace(key, name).then(face => {
      if (live) setShown({ key, face });
    });
    return () => {
      live = false;
    };
  }, [key, name, visible]);
  return shown?.key === key ? shown.face : null;
}
