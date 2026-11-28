import type { AppConfig } from '@/hooks/useAppConfig';
import { capabilityEnabled } from '@/lib/capability-state';
import type { WritingSnapshot } from '@/types/writing';

interface WritingConfig {
  features?: { writing_enabled?: boolean };
  capabilities?: AppConfig['capabilities'];
}

export function writingAvailable(config: WritingConfig | null | undefined): boolean {
  return capabilityEnabled(config?.capabilities, 'writing', config?.features?.writing_enabled);
}

/** A Word snapshot must prove its original review status before looking final. */
export function needsWordReview(snapshot: WritingSnapshot): boolean {
  return snapshot.document.format === 'docx' && snapshot.has_native_revisions !== false;
}
