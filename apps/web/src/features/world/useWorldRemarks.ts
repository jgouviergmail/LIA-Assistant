import { useMemo, useRef } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useAppConfig } from '@/hooks/useAppConfig';
import { ApiError } from '@/lib/api-client';
import { worldAvailable } from './availability';
import type { RemarkScene } from './lia-remarks';

/** Writes LIA's remarks for its next stops; resolves to nothing when none could be written. */
export interface WorldRemarkSource {
  lotSize: number;
  write(places: string[], scene: RemarkScene): Promise<Readonly<Record<string, string>>>;
}
interface RemarkPayload {
  places: string[];
  scene: RemarkScene;
}
interface RemarkLot {
  lines: Record<string, string>;
}

/** How long nothing is asked after a refusal, by what refused. */
const QUIET_MS = {
  /** A ceiling of the account or of the instance: it will not lift within the minute. */
  limit: 60 * 60 * 1000,
  /** The model gave no usable answer, or the network failed. */
  failure: 5 * 60 * 1000,
} as const;
function quietAfter(error: unknown): number {
  const status = error instanceof ApiError ? error.status : 0;
  // Switched off, or a lot the instance does not accept: asking again changes nothing.
  if (status === 400 || status === 403 || status === 404 || status === 422) return Infinity;
  return status === 429 ? QUIET_MS.limit : QUIET_MS.failure;
}

/**
 * The model-written remarks of the companion, for a connected account on an instance
 * that offers them. Local exploration spends nothing and is never offered a source;
 * the authored lines speak wherever this returns nothing.
 */
export function useWorldRemarks(connected: boolean): WorldRemarkSource | undefined {
  const { config } = useAppConfig();
  // The route sits behind the World's switch: where the operator closed it, nothing is asked.
  const offered =
    connected && worldAvailable(config) && config?.features.world_remarks_enabled === true;
  const lotSize = offered ? (config?.features.world_remarks_lot_size ?? 0) : 0;
  const { mutate } = useApiMutation<RemarkPayload, RemarkLot>({
    method: 'POST',
    componentName: 'WorldRemarks',
    retainResponse: false,
  });
  const quietUntil = useRef(0);
  return useMemo(() => {
    if (lotSize < 1) return undefined;
    return {
      lotSize,
      async write(places, scene) {
        if (performance.now() < quietUntil.current) return {};
        try {
          return (await mutate('/world/companion/remarks', { places, scene }))?.lines ?? {};
        } catch (error) {
          quietUntil.current = performance.now() + quietAfter(error);
          return {};
        }
      },
    };
  }, [lotSize, mutate]);
}
