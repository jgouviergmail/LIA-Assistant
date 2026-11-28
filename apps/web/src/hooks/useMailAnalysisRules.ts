'use client';

/**
 * The senders the person gave a category to, read and forgotten — for the analysis' settings,
 * behind both of their doors (the panel's dialog and the settings' section, L10c).
 *
 * Their routes are never closed by the operator's switch (a rule is the person's record and
 * forgetting it starts nothing, ADR-280), so the module calls nothing else: a door that mounts
 * the form reaches no route the switch closes. A forgotten rule's mails keep their category.
 */
import { useCallback } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import type { MailAnalysisAct, MailAnalysisRule } from '@/types/mail-analysis';

const RULES = '/mail-analysis/rules';
const COMPONENT = 'MailAnalysisRules';
const DONE: MailAnalysisAct = { done: true };

export interface MailAnalysisRules {
  rules: MailAnalysisRule[];
  /** The first read has not answered yet. */
  loading: boolean;
  error: Error | null;
  /** Forgets a rule; the mails it gave a category keep it. */
  remove: (ruleId: string) => Promise<MailAnalysisAct>;
}

/** The categories the person gave senders, read while the settings are open. */
export function useMailAnalysisRules(open: boolean): MailAnalysisRules {
  const query = useApiQuery<MailAnalysisRule[]>(RULES, {
    componentName: COMPONENT,
    enabled: open,
    deps: [open],
  });
  const { refetch } = query;
  const { mutate: del } = useApiMutation<undefined, void>({
    method: 'DELETE',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const remove = useCallback(
    async (ruleId: string): Promise<MailAnalysisAct> => {
      try {
        await del(`${RULES}/${ruleId}`);
      } catch (error) {
        return { done: false, error };
      }
      // A re-read that fails keeps the list shown; the query says the failure.
      await refetch().catch(() => undefined);
      return DONE;
    },
    [del, refetch]
  );
  return {
    rules: query.data ?? [],
    loading: open && query.data === undefined && !query.error,
    error: query.error,
    remove,
  };
}
