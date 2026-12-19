import { useRef, useState } from 'react';
import type { TFunction } from 'i18next';

import { useApplicationAccountToast } from './useApplicationAccountToast';
import { useMCPBehaviorPreview, useMCPToolChoice } from './useMCPServerBehavior';
import type { MCPQuestionLoss, MCPToolChoice } from '@/lib/mcp-behavior';

interface PendingChoice {
  /** The choices waiting for the person's confirmation, by tool name. */
  choices: Record<string, MCPToolChoice | null>;
  losses: MCPQuestionLoss[];
}

/**
 * Choosing when LIA asks before one tool, or before every tool at once (spec 2026-10-30
 * D6, § 6; « always / never / by default » for all, owner request 2026-12-18).
 *
 * The choice is previewed first, like every level: one that makes LIA ask less waits
 * in `pending` — the API's own list of what LIA would no longer ask about — until the
 * person confirms; one that asks more is written at once. A choice for every tool is
 * previewed, listed and written together: ONE request, whole or not at all. After a
 * write the caller re-reads the synthesis (`onApplied`). A choice made while another is
 * being checked is ignored, and `busy` says so.
 */
export function useMCPToolChoiceFlow(
  serverId: string,
  ownerId: string | undefined,
  onApplied: () => void,
  t: TFunction
) {
  const toast = useApplicationAccountToast(ownerId);
  const { previewServer } = useMCPBehaviorPreview();
  const { setToolChoice, setToolChoices } = useMCPToolChoice();
  const [pending, setPending] = useState<PendingChoice | null>(null);
  const [busy, setBusy] = useState(false);
  // Two change events in one render both read `busy` false: the ref closes that gap.
  const inFlight = useRef(false);

  const hold = (value: boolean) => {
    inFlight.current = value;
    setBusy(value);
  };

  /** One tool's choice keeps its own route; several leave in one request. */
  const send = (choices: Record<string, MCPToolChoice | null>) => {
    const entries = Object.entries(choices);
    if (entries.length === 1) {
      const [[tool, choice]] = entries;
      return setToolChoice(serverId, tool, choice);
    }
    return setToolChoices(serverId, choices);
  };

  const write = async (choices: Record<string, MCPToolChoice | null>) => {
    try {
      await send(choices);
      onApplied();
    } catch {
      toast.error(t('common.error'));
    }
  };

  const decide = async (choices: Record<string, MCPToolChoice | null>) => {
    if (inFlight.current || Object.keys(choices).length === 0) return;
    hold(true);
    try {
      const preview = await previewServer(serverId, { tool_choices: choices });
      if (preview && preview.questions_lost.length > 0)
        return setPending({ choices, losses: preview.questions_lost });
      await write(choices);
    } catch {
      toast.error(t('common.error'));
    } finally {
      hold(false);
    }
  };

  const choose = (tool: string, choice: MCPToolChoice | null) => decide({ [tool]: choice });

  /** One choice for every tool named, judged and written together. */
  const chooseAll = (tools: readonly string[], choice: MCPToolChoice | null) =>
    decide(Object.fromEntries(tools.map(tool => [tool, choice])));

  const confirm = async () => {
    if (!pending || inFlight.current) return;
    setPending(null);
    hold(true);
    try {
      await write(pending.choices);
    } finally {
      hold(false);
    }
  };

  return { choose, chooseAll, confirm, cancel: () => setPending(null), pending, busy };
}
