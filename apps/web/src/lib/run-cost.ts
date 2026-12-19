/**
 * What one act cost the platform, in the chat meter's own figures (owner rule, ADR-272: every
 * euro the platform pays for a person is shown): the server's `RunCost`
 * (`domains/shared/run_cost.py`). A surface showing what a billed read brought shows its price
 * beside it — a feed card the weather fed, the weather page — through `UsageLine`.
 */
import { z } from '@/lib/zod';

export const runCostSchema = z.object({
  tokens_in: z.number().int(),
  tokens_out: z.number().int(),
  tokens_cache: z.number().int(),
  google_requests: z.number().int(),
  cost_eur: z.number(),
});
export type RunCost = z.infer<typeof runCostSchema>;
