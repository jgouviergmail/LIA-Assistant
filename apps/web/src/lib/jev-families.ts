/**
 * How the administration screen orders JEV's usages (ADR-325): by the place each one
 * holds in LIA, and by the state its switches and its configuration leave it in.
 *
 * Presentation only. What a usage does, its gates and its statistics are the server's;
 * the screen adds nothing but this reading order.
 */
import type { JevUsage, JevUsageStatus } from '@/types/jev';

/** The families, in the order the screen lists them. */
export const JEV_FAMILIES = [
  'turn',
  'confirmation',
  'labelling',
  'memory',
  'content',
  'observation',
] as const;
export type JevFamily = (typeof JEV_FAMILIES)[number];
/** `other` holds a usage a newer server lists and this page does not know yet. */
export type JevFamilyKey = JevFamily | 'other';

/**
 * One family per usage of the contract: a usage added to `JevUsage` without a family
 * does not compile.
 */
const FAMILY_OF: Record<JevUsage, JevFamily> = {
  execution_mode: 'turn',
  consultation_path: 'turn',
  consultation_bounded: 'turn',
  memory_reference_presence: 'turn',
  parameter_kind: 'turn',
  hitl_exclusion: 'confirmation',
  hitl_rejection: 'confirmation',
  email_classification: 'labelling',
  event_classification: 'labelling',
  news_categories: 'labelling',
  memory_pin: 'memory',
  meeting_template: 'content',
  radio_verification: 'content',
  observe_memory: 'observation',
  observe_interests: 'observation',
  observe_journal: 'observation',
  observe_open_loops: 'observation',
  story_repeat: 'observation',
  psyche_appraisal: 'observation',
};

export interface JevFamilyGroup {
  family: JevFamilyKey;
  usages: JevUsageStatus[];
}

/**
 * The usages the server lists, under their families: the screen's order between
 * families, the server's inside one. A family holding nothing is left out, and a usage
 * this page does not know is never dropped: it is listed last.
 */
export function groupByFamily(usages: readonly JevUsageStatus[]): JevFamilyGroup[] {
  const keys: JevFamilyKey[] = [...JEV_FAMILIES, 'other'];
  return keys
    .map(family => ({
      family,
      usages: usages.filter(
        item => (Object.hasOwn(FAMILY_OF, item.usage) ? FAMILY_OF[item.usage] : 'other') === family
      ),
    }))
    .filter(group => group.usages.length > 0);
}

/**
 * What a usage is doing: `active` runs, `standby` waits for the main switch,
 * `unready` is switched on without a usable configuration, `off` is switched off.
 */
export type JevUsageState = 'active' | 'standby' | 'unready' | 'off';

/** Read from the usage's own switch first: a switched-off usage owes no configuration. */
export function usageState(
  item: Pick<JevUsageStatus, 'enabled' | 'effective' | 'readiness'>
): JevUsageState {
  if (!item.enabled) return 'off';
  if (item.readiness !== 'ready') return 'unready';
  return item.effective ? 'active' : 'standby';
}
