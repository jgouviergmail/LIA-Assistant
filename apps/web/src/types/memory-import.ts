/**
 * The API's answer to a memory import (`POST /memories/import`), kept apart from the
 * sentence that states it (`lib/memories/import-summary.ts`): a contract type imports
 * nothing, so a reader of the shape never pulls the translator in.
 */

/**
 * What became of every entry of an imported export. The counts are exact and add up
 * to `total`: nothing of the file is silently dropped.
 */
export interface MemoryImportReport {
  /** Every entry the file held. */
  total: number;
  /** Memories created. */
  imported: number;
  /** Entries whose content the account already held. */
  already_present: number;
  /** Entries whose content the file itself already held. */
  duplicates: number;
  /** Entries the write bounds refuse (too long, unknown category…). */
  invalid: number;
}
