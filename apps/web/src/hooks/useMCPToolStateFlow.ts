import { useRef, useState } from 'react';
import type { TFunction } from 'i18next';
import { useApplicationAccountToast } from './useApplicationAccountToast';
import { useMCPToolState } from './useMCPServerBehavior';

/**
 * Switching ONE tool of a server off or back on — or every tool at once (« use all /
 * use none », owner request 2026-12-18) — from the person's own page.
 *
 * Written at once — a switched-off tool asks no question that could be lost — then the
 * caller re-reads what depends on it (`onApplied`: the synthesis, the server's card).
 * Every tool at once is ONE request, whole or not at all. A switch flipped while another
 * change is being saved is ignored; `busyTool` names the one being saved, so its switch
 * keeps the focus, and `busyAll` says every tool's state is. A refusal is said, never
 * swallowed.
 */
export function useMCPToolStateFlow(
  serverId: string,
  ownerId: string | undefined,
  onApplied: () => void,
  t: TFunction
) {
  const toast = useApplicationAccountToast(ownerId);
  const { setToolState, setToolStates } = useMCPToolState();
  const [busyTool, setBusyTool] = useState<string | null>(null);
  const [busyAll, setBusyAll] = useState(false);
  // Two change events in one render both read the busy state empty: the ref closes that gap.
  const inFlight = useRef(false);

  const run = async (save: () => Promise<unknown>, done: () => void) => {
    try {
      await save();
      onApplied();
    } catch {
      toast.error(t('settings.mcp.behavior.tool_state.failed'));
    } finally {
      inFlight.current = false;
      done();
    }
  };

  const toggle = async (tool: string, enabled: boolean) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusyTool(tool);
    await run(
      () => setToolState(serverId, tool, enabled),
      () => setBusyTool(null)
    );
  };

  /** Every tool named switched on or off together. */
  const setAll = async (tools: readonly string[], enabled: boolean) => {
    if (inFlight.current || tools.length === 0) return;
    inFlight.current = true;
    setBusyAll(true);
    await run(
      () => setToolStates(serverId, Object.fromEntries(tools.map(tool => [tool, enabled]))),
      () => setBusyAll(false)
    );
  };

  return { toggle, setAll, busyTool, busyAll };
}
