'use client';

/**
 * The person's feed settings (ADR-422): how often it updates, how far back it goes, which kinds
 * it shows, and the cards they removed — to put back.
 *
 * Each choice saves itself (no « Save » button): what the screen shows after a change is the
 * server's answer, and only the control that saves is busy; a second press while one change is
 * on its way sends nothing. A card put back leaves the list of removed cards once the server
 * said so. The feed kept for the next visit (`lib/feed/kept.ts`) follows: a saved choice drops it,
 * since the feed it shapes is no longer the one kept; a card put back is put back there too.
 */
import { useCallback, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { forgetKeptFeed, keepCardRemoved } from '@/lib/feed/kept';
import {
  feedDismissedSchema,
  feedPreferencesSchema,
  type FeedCard,
  type FeedDismissed,
  type FeedEntryRef,
  type FeedKind,
  type FeedPreferences,
} from '@/lib/feed/schemas';
import { feedCardKey } from '@/lib/feed/view';
import { readAnswer } from '@/lib/server-answer';

const PREFERENCES = '/feed/preferences';
const DISMISSED = '/feed/dismissed';
const NAME = 'useFeedPreferences';

/** What one change asks for: a field or several. */
export type FeedPreferencesChange = Partial<
  Pick<FeedPreferences, 'refresh_minutes' | 'depth_days' | 'hidden_kinds' | 'grounds'>
>;

/** The control a change came from: the interval, the depth, a kind's switch or its ground. */
export type FeedControl = 'refresh' | 'depth' | FeedKind | `ground:${FeedKind}`;

export function useFeedPreferences() {
  const preferences = useApplicationAccountQuery<FeedPreferences>(
    PREFERENCES,
    NAME,
    true,
    undefined,
    { decode: feedPreferencesSchema }
  );
  const dismissed = useApplicationAccountQuery<FeedDismissed>(DISMISSED, NAME, true, undefined, {
    decode: feedDismissedSchema,
  });
  const { mutate: put } = useApiMutation<FeedPreferencesChange, unknown>({
    method: 'PUT',
    componentName: NAME,
  });
  const { mutate: post } = useApiMutation<FeedEntryRef, unknown>({
    method: 'POST',
    componentName: NAME,
  });
  const [saving, setSaving] = useState<FeedControl | null>(null);
  const [restoring, setRestoring] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  // The guards against a second press: a state is read through the render that set it, a ref at
  // once.
  const savingNow = useRef(false);
  const restoringNow = useRef(false);

  const { isCurrent, acceptData, ownerId } = preferences;
  const save = useCallback(
    async (change: FeedPreferencesChange, control: FeedControl): Promise<void> => {
      if (savingNow.current) return;
      savingNow.current = true;
      setSaving(control);
      setFailed(false);
      try {
        const answer = readAnswer(feedPreferencesSchema, await put(PREFERENCES, change), {
          method: 'PUT',
          endpoint: PREFERENCES,
        });
        // Saved: a kind hidden, a depth or a ground changed — the kept feed no longer answers.
        if (ownerId) forgetKeptFeed(ownerId);
        if (isCurrent()) acceptData(answer);
      } catch {
        if (isCurrent()) setFailed(true);
      } finally {
        savingNow.current = false;
        setSaving(null);
      }
    },
    [put, isCurrent, acceptData, ownerId]
  );

  const { acceptUpdate, isCurrent: dismissedIsCurrent } = dismissed;
  const restore = useCallback(
    async (card: FeedCard): Promise<void> => {
      if (restoringNow.current) return;
      restoringNow.current = true;
      const key = feedCardKey(card);
      setRestoring(key);
      setFailed(false);
      try {
        await post('/feed/entries/restore', { kind: card.kind, item_key: card.item_key });
        if (ownerId) keepCardRemoved(ownerId, card, false);
        if (dismissedIsCurrent()) {
          acceptUpdate(current =>
            current ? { cards: current.cards.filter(item => feedCardKey(item) !== key) } : current
          );
        }
      } catch {
        if (dismissedIsCurrent()) setFailed(true);
      } finally {
        restoringNow.current = false;
        setRestoring(null);
      }
    },
    [post, acceptUpdate, dismissedIsCurrent, ownerId]
  );

  return { preferences, dismissed, saving, restoring, failed, save, restore };
}
