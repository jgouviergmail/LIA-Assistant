import { useRef, useState } from 'react';
import type { TFunction } from 'i18next';
import { useApplicationAccountToast } from './useApplicationAccountToast';
import { useMCPToolState } from './useMCPServerBehavior';

/**
 * Switching ONE tool of a server off or back on, from the person's own page.
 *
 * Written at once — a switched-off tool asks no question that could be lost — then the
 * caller re-reads what depends on it (`onApplied`: the synthesis, the server's card). A
 * switch flipped while another is being saved is ignored, and `busyTool` names the one
 * being saved, so its switch keeps the focus. A refusal is said, never swallowed.
 */
export function useMCPToolStateFlow(
  serverId: string,
  ownerId: string | undefined,
  onApplied: () => void,
  t: TFunction
) {
  const toast = useApplicationAccountToast(ownerId);
  const { setToolState } = useMCPToolState();
  const [busyTool, setBusyTool] = useState<string | null>(null);
  // Two change events in one render both read `busyTool` null: the ref closes that gap.
  const inFlight = useRef(false);
  const toggle = async (tool: string, enabled: boolean) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusyTool(tool);
    try {
      await setToolState(serverId, tool, enabled);
      onApplied();
    } catch {
      toast.error(t('settings.mcp.behavior.tool_state.failed'));
    } finally {
      inFlight.current = false;
      setBusyTool(null);
    }
  };
  return { toggle, busyTool };
}
