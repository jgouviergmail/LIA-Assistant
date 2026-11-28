/**
 * The weather alerts settings: one overview read, the history, and the acts.
 *
 * Every act answers with the server's state and the overview adopts it in place
 * (`acceptUpdate`) — no reload, no visible refetch: what is on screen stays until the
 * answer lands (refresh-in-place rule). An act that fails answers `undefined`
 * (the mutation hook logged it) and changes nothing on screen.
 */
import { useCallback, useRef } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useApplicationAccountState } from '@/hooks/useApplicationAccountState';
import type { ApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { ApiError } from '@/lib/api-client';
import type {
  WeatherAlertFiringPage,
  WeatherAlertPreferences,
  WeatherAlertPreview,
  WeatherAlertRule,
  WeatherAlertRuleInput,
  WeatherAlertsOverview,
} from '@/types/weather-alerts';

const OVERVIEW = '/weather-alerts';
const COMPONENT = 'WeatherAlertsSettings';

export function useWeatherAlerts(enabled = true) {
  const overview = useApplicationAccountQuery<WeatherAlertsOverview>(OVERVIEW, COMPONENT, enabled);
  const { acceptUpdate, isCurrent, lifetime, ownerId } = overview;
  const [saving, setSaving] = useApplicationAccountState(ownerId, false);
  const inFlight = useRef<ApplicationAccountLifetime | null>(null);
  const perform = useCallback(
    async <T>(action: () => Promise<T>): Promise<T | undefined> => {
      if (!isCurrent() || inFlight.current === lifetime) return undefined;
      inFlight.current = lifetime;
      setSaving(true);
      try {
        const saved = await action();
        return isCurrent() ? saved : undefined;
      } catch {
        return undefined;
      } finally {
        if (inFlight.current === lifetime) inFlight.current = null;
        setSaving(false);
      }
    },
    [isCurrent, lifetime, setSaving]
  );
  const { mutate: patchPreferences } = useApiMutation<
    Partial<WeatherAlertPreferences>,
    WeatherAlertPreferences
  >({ method: 'PATCH', componentName: COMPONENT });
  const { mutate: createRule } = useApiMutation<WeatherAlertRuleInput, WeatherAlertRule>({
    method: 'POST',
    componentName: COMPONENT,
  });
  const { mutate: patchRule } = useApiMutation<Partial<WeatherAlertRuleInput>, WeatherAlertRule>({
    method: 'PATCH',
    componentName: COMPONENT,
  });
  const { mutate: deleteRule } = useApiMutation<undefined, void>({
    method: 'DELETE',
    componentName: COMPONENT,
  });

  const savePreferences = useCallback(
    (change: Partial<WeatherAlertPreferences>) =>
      perform(async () => {
        const saved = await patchPreferences(`${OVERVIEW}/preferences`, change);
        if (saved)
          acceptUpdate(current => (current ? { ...current, preferences: saved } : current));
        return saved;
      }),
    [patchPreferences, acceptUpdate, perform]
  );

  const addRule = useCallback(
    (rule: WeatherAlertRuleInput) =>
      perform(async () => {
        const created = await createRule(`${OVERVIEW}/rules`, rule);
        if (created)
          acceptUpdate(current =>
            current
              ? {
                  ...current,
                  rules: [...current.rules.filter(rule => rule.id !== created.id), created],
                }
              : current
          );
        return created;
      }),
    [createRule, acceptUpdate, perform]
  );

  const changeRule = useCallback(
    (id: string, change: Partial<WeatherAlertRuleInput>) =>
      perform(async () => {
        const changed = await patchRule(`${OVERVIEW}/rules/${id}`, change);
        if (changed)
          acceptUpdate(current =>
            current
              ? { ...current, rules: current.rules.map(rule => (rule.id === id ? changed : rule)) }
              : current
          );
        return changed;
      }),
    [patchRule, acceptUpdate, perform]
  );

  const removeRule = useCallback(
    (id: string) =>
      perform(async () => {
        await deleteRule(`${OVERVIEW}/rules/${id}`);
        acceptUpdate(current =>
          current ? { ...current, rules: current.rules.filter(rule => rule.id !== id) } : current
        );
        return true;
      }),
    [deleteRule, acceptUpdate, perform]
  );

  return {
    ...overview,
    savePreferences,
    addRule,
    changeRule,
    removeRule,
    saving,
  };
}

export type WeatherAlertsState = ReturnType<typeof useWeatherAlerts>;

export function useWeatherAlertHistory(enabled = true) {
  return useApplicationAccountQuery<WeatherAlertFiringPage>(
    `${OVERVIEW}/history`,
    COMPONENT,
    enabled
  );
}

/** Why a preview read nothing (the API's 422 reason), or a generic failure. */
export type PreviewOutcome =
  | { kind: 'read'; preview: WeatherAlertPreview }
  | { kind: 'refused'; reason: string };

const PREVIEW_REFUSALS = new Set(['nothing_watched', 'no_place', 'weather_withheld', 'inactive']);

export function useWeatherAlertPreview() {
  const { mutate, loading } = useApiMutation<undefined, WeatherAlertPreview>({
    method: 'POST',
    componentName: COMPONENT,
  });
  const run = useCallback(async (): Promise<PreviewOutcome> => {
    try {
      const preview = await mutate(`${OVERVIEW}/preview`);
      return preview ? { kind: 'read', preview } : { kind: 'refused', reason: 'unavailable' };
    } catch (error) {
      const reason =
        error instanceof ApiError && error.status === 422 && PREVIEW_REFUSALS.has(error.message)
          ? error.message
          : 'unavailable';
      return { kind: 'refused', reason };
    }
  }, [mutate]);
  return { run, loading };
}
